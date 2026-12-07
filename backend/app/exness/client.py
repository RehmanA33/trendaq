"""Exness Trader API client (https://www.exness-api.com), one per trading account.

The manager, routes and AI engine call it through `call("h_<name>", ...)`; no MT5 terminal is needed.

- REST calls are signed with Ed25519 `EXN-*` headers (request-signing guide).
- Live prices come from one ticks WebSocket per account; positions/orders/account come from the
  REST snapshot (cached ~1s, the endpoint allows 2/s).
- Order endpoints are asynchronous (202 + operation_id); we poll the operation until it settles so
  callers get a real success or failure.
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import logging
import time
import uuid
from collections import deque
from decimal import ROUND_DOWN, Decimal
from typing import Any

import httpx
import orjson
import websockets
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .errors import ORDER_REASONS, ExnessCode, explain, retryable
from .events import RateLimiter, hmr_status, op_key

log = logging.getLogger("exness.client")

DEFAULT_GATEWAY = "api.exness.com"
TF_SEC = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H2": 7200, "H4": 14400, "D1": 86400, "W1": 604800}
SNAPSHOT_TTL = 1.0
COND_TTL = 3600
MAX_CANDLES = 1000


class ExnessError(Exception):
    pass


# Access-point discovery is rate limited: resolve once per (gateway, account) and share it.
_ACCESS_POINTS: dict[tuple[str, str], str] = {}


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(s: str | None) -> int | None:
    if not s:
        return None
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def _f(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _id(v: Any) -> Any:
    """IDs come as strings; keep them numeric for the frontend when they are."""
    s = str(v)
    return int(s) if s.isdigit() else s


class Signer:
    def __init__(self, api_key: str, secret: str):
        secret = secret.strip()
        try:
            raw = bytes.fromhex(secret)
        except ValueError as e:
            raise ExnessError("The secret key must be hex (128 characters)") from e
        if len(raw) not in (32, 64):
            raise ExnessError("Wrong secret key length (128 hex characters expected)")
        self.key = Ed25519PrivateKey.from_private_bytes(raw[:32])
        if len(raw) == 64 and self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) != raw[32:]:
            raise ExnessError("Invalid secret key (public half does not match)")
        self.api_key = api_key.strip()

    def headers(self, method: str, path: str, body: bytes = b"", idem: str = "") -> dict[str, str]:
        ts = int(time.time() * 1000)
        # timestamp / sign_version must be JSON numbers, field order as documented
        payload = {
            "api_key": self.api_key, "idempotency_key": idem, "timestamp": ts, "sign_version": 1,
            "method": method.upper(), "path": path, "body_hash": _b64url(hashlib.sha256(body).digest()),
        }
        data = orjson.dumps(payload)
        return {
            "EXN-API-KEY": self.api_key, "EXN-IDEMPOTENCY-KEY": idem, "EXN-TIMESTAMP": str(ts),
            "EXN-SIGN-VERSION": "1", "EXN-DATA": _b64url(data), "EXN-SIGN": _b64url(self.key.sign(data)),
        }


class ExnessTerminal:
    def __init__(self, account_id: int | str, api_key: str, secret: str, gateway: str = DEFAULT_GATEWAY):
        self.account_id = str(account_id).strip()
        g = (gateway or DEFAULT_GATEWAY).strip().rstrip("/")
        self.gateway = g if g.startswith("http") else "https://" + g
        self.signer = Signer(api_key, secret)
        self.http = httpx.AsyncClient(timeout=20, follow_redirects=False)
        self.access_point: str | None = None
        self.details: dict | None = None
        self.ticks: dict[str, list] = {}
        self._want: set[str] = set()
        self._sent: set[str] = set()
        self._bad: set[str] = set()  # instruments Exness rejected (e.g. US30 on some accounts)
        self._sub_ids: dict[str, str] = {}
        self._ws_task: asyncio.Task | None = None
        self._ws = None
        self._snap: tuple[float, dict] | None = None
        self._snap_lock = asyncio.Lock()
        self._cond: dict[str, tuple[float, dict]] = {}
        self._fx: dict[str, tuple[float, float]] = {}
        self.limiter = RateLimiter()
        self._limits_loaded = False
        self._ev_task: asyncio.Task | None = None
        self._ev_ws = None
        self._hmr: dict[str, list] = {}  # instrument -> HMR periods (from hmr_snapshot)
        self._hmr_sent: set[str] = set()
        self._my_ops: deque = deque(maxlen=200)  # operation ids we started (to tell our cancels from Exness')
        self.notices: deque = deque(maxlen=30)  # {id, ts, level, text} for the UI (pending cancelled / filled ...)

    # ------------------------------------------------------------ transport
    async def _ap(self) -> str:
        key = (self.gateway, self.account_id)
        if not self.access_point:
            self.access_point = _ACCESS_POINTS.get(key)
        if not self.access_point:
            path = f"/v1/trading/access-point?account_id={self.account_id}"
            for attempt in range(3):
                r = await self.http.get(self.gateway + path, headers=self.signer.headers("GET", path))
                body = self._json(r)
                if r.status_code == 429 and attempt < 2:
                    await asyncio.sleep(self._retry_after(r, body))
                    continue
                break
            if r.status_code != 200 or not body.get("access_point"):
                raise ExnessError(self._err(r, body, "Access point not found (check the Account ID / API key)"))
            self.access_point = body["access_point"].rstrip("/")
            _ACCESS_POINTS[key] = self.access_point
        return self.access_point

    @staticmethod
    def _retry_after(r: httpx.Response, body: dict) -> float:
        for v in (body.get("retry_after"), r.headers.get("retry-after")):
            try:
                return min(max(float(v), 0.5), 10.0)
            except (TypeError, ValueError):
                pass
        return 2.0

    @staticmethod
    def _json(r: httpx.Response) -> dict:
        try:
            j = r.json()
            return j if isinstance(j, dict) else {"data": j}
        except ValueError:
            return {"description": r.text[:300]}

    @staticmethod
    def _err(r: httpx.Response, body: dict, default: str) -> str:
        raw = body.get("error_message") or body.get("description") or default
        code = body.get("code")
        try:
            code = int(code) if code is not None else None
        except (TypeError, ValueError):
            code = None
        text = explain(code, raw)
        if text != raw:
            return text
        if r.status_code in (401, 403):
            return f"Exness rejected the key ({r.status_code}): {raw}"
        return f"Exness error {r.status_code}: {raw}"

    async def _req(self, method: str, path: str, body: dict | None = None, ok=(200,)) -> dict:
        data = orjson.dumps(body) if body is not None else b""
        idem = "" if method == "GET" else uuid.uuid4().hex
        await self._load_limits()
        for attempt in (1, 2, 3):
            base = await self._ap()
            await self.limiter.acquire(op_key(method, path))
            headers = self.signer.headers(method, path, data, idem)
            if body is not None:
                headers["Content-Type"] = "application/json"
            r = await self.http.request(method, base + path, headers=headers, content=data or None)
            j = self._json(r)
            if r.status_code in ok:
                return j
            if (r.status_code == 429 or retryable(j.get("code"), str(j.get("error_message", "")))) and attempt < 3:
                await asyncio.sleep(self._retry_after(r, j) * attempt)
                continue
            if r.status_code in (404, 421) and attempt == 1 and "access" in str(j).lower():
                self.access_point = None
                _ACCESS_POINTS.pop((self.gateway, self.account_id), None)
                continue
            raise ExnessError(self._err(r, j, "request fail"))
        raise ExnessError("request fail")

    async def _load_limits(self) -> None:
        if self._limits_loaded:
            return
        self._limits_loaded = True
        try:
            path = self._acct("configuration/limits")
            base = await self._ap()
            r = await self.http.get(base + path, headers=self.signer.headers("GET", path))
            if r.status_code == 200:
                self.limiter.load(r.json())
        except (httpx.HTTPError, ValueError) as e:
            log.debug("limits load failed: %s", e)

    def _acct(self, rest: str) -> str:
        return f"/v1/{rest.split('/', 1)[0]}/accounts/{self.account_id}/{rest.split('/', 1)[1]}"

    # ------------------------------------------------------------ account
    async def account_details(self, refresh: bool = False) -> dict:
        if self.details is None or refresh:
            self.details = await self._req("GET", self._acct("configuration/account"))
        return self.details

    async def snapshot_raw(self, max_age: float = SNAPSHOT_TTL) -> dict:
        async with self._snap_lock:
            if self._snap and time.monotonic() - self._snap[0] < max_age:
                return self._snap[1]
            snap = await self._req("GET", self._acct("trading/snapshot"))
            self._snap = (time.monotonic(), snap)
            return snap

    def _invalidate(self) -> None:
        self._snap = None

    async def account(self) -> dict:
        d = await self.account_details()
        st = (await self.snapshot_raw()).get("account_state") or {}
        s = d.get("settings") or {}
        bal, eq, used = _f(st.get("balance")), _f(st.get("equity")), _f(st.get("used_margin"))
        return {
            "login": _id(self.account_id),
            "name": d.get("account_name") or "Exness",
            "server": ("Demo" if d.get("is_demo") else "Real") + f" · {d.get('stream_id', '')}".rstrip(" ·"),
            "company": "Exness",
            "currency": s.get("currency", "USD"),
            "balance": bal,
            "equity": eq,
            "margin": used,
            "margin_free": round(eq - used, 2),
            "margin_level": round(eq / used * 100, 2) if used else 0.0,
            "profit": round(eq - bal, 2),
            "leverage": int(_f(st.get("leverage") or s.get("leverage"))),
            "trade_mode": 0 if d.get("is_demo") else 2,
            "trade_allowed": s.get("trade_mode", "enabled") == "enabled" and s.get("account_status", "active") == "active",
        }

    async def h_login(self, *_a, **_k) -> dict:
        try:
            await self.account_details(refresh=True)
            return {"ok": True, "account": await self.account(), "algo_trading": True}
        except (ExnessError, httpx.HTTPError) as e:
            return {"ok": False, "error": {"code": -1, "message": str(e)}}

    async def h_status(self) -> dict:
        try:
            return {"connected": True, "algo_trading": True, "account": await self.account()}
        except (ExnessError, httpx.HTTPError) as e:
            return {"connected": False, "error": {"code": -1, "message": str(e)}}

    # ------------------------------------------------------------ instruments
    async def conditions(self, symbol: str) -> dict:
        hit = self._cond.get(symbol)
        if hit and time.monotonic() - hit[0] < COND_TTL:
            return hit[1]
        c = await self._req("GET", self._acct(f"configuration/instruments/{symbol}/conditions"))
        self._cond[symbol] = (time.monotonic(), c)
        return c

    async def h_symbols_all(self) -> list:
        j = await self._req("GET", self._acct("configuration/instruments"))
        return [[n, "", ""] for n in j.get("instruments", [])]

    async def _fx_to_account(self, quote: str) -> float:
        """Multiplier converting an amount in `quote` currency to the account currency."""
        acc_ccy = ((await self.account_details()).get("settings") or {}).get("currency", "USD")
        if not quote or quote == acc_ccy:
            return 1.0
        hit = self._fx.get(quote)
        if hit and time.monotonic() - hit[0] < 300:
            return hit[1]
        rate = None
        for pair, invert in ((f"{quote}{acc_ccy}", False), (f"{acc_ccy}{quote}", True)):
            px = await self._last_price(pair)
            if px:
                rate = 1 / px if invert else px
                break
        rate = rate or 1.0
        self._fx[quote] = (time.monotonic(), rate)
        return rate

    async def _last_price(self, symbol: str) -> float | None:
        t = self.ticks.get(symbol)
        if t:
            return (t[0] + t[1]) / 2
        try:
            rows = await self.h_rates(symbol, "M1", 3)
            return rows[-1][4] if rows else None
        except ExnessError:
            return None

    async def _ppu_lot(self, symbol: str, c: dict | None = None) -> float:
        """Account-currency profit per 1.0 price move for 1 lot."""
        c = c or await self.conditions(symbol)
        return _f(c.get("contract_size")) * await self._fx_to_account(c.get("quote_currency") or "")

    async def h_symbol_info(self, symbol: str) -> dict | None:
        try:
            c = await self.conditions(symbol)
        except ExnessError:
            return None
        self._watch([symbol])
        digits = int(c.get("point_digits") or 2)
        tick = self.ticks.get(symbol) or await self._wait_tick(symbol)
        d1 = await self.h_rates(symbol, "D1", 3)
        return {
            "name": symbol,
            "description": c.get("description") or symbol,
            "path": c.get("category") or "",
            "digits": digits,
            "point": 10 ** -digits,
            "volume_min": _f(c.get("volume_min")),
            "volume_max": _f(c.get("volume_max")),
            "volume_step": _f(c.get("volume_step")),
            "contract_size": _f(c.get("contract_size")),
            "stops_level": 0,
            "currency_profit": c.get("quote_currency"),
            "bid": tick[0] if tick else None,
            "ask": tick[1] if tick else None,
            "prev_close": d1[-2][4] if len(d1) >= 2 else None,
            "ppu_lot": await self._ppu_lot(symbol, c),
        }

    # ------------------------------------------------------------ market data
    async def h_rates(self, symbol: str, tf: str, count: int) -> list:
        sec = TF_SEC.get(tf)
        if not sec:
            raise ExnessError(f"Timeframe {tf} is not supported")
        count = max(1, min(int(count), MAX_CANDLES))
        now = time.time()
        # ask for a time window (weekends have no candles), capped to what one request may return
        span = min(count * sec * 2, (MAX_CANDLES - 2) * sec)
        path = (self._acct("market-data/candles") +
                f"?instrument={symbol}&timeframe={tf}&from={_iso(now - span)}&to={_iso(now)}")
        j = await self._req("GET", path)
        out = []
        for k in j.get("candles", []):
            o = k.get("bid") or k  # price_type=bid default shape is flat
            out.append([_epoch(k["time"]), _f(o.get("open")), _f(o.get("high")), _f(o.get("low")),
                        _f(o.get("close")), int(_f(k.get("volume")))])
        return out[-count:]

    def _watch(self, symbols) -> None:
        new = {s for s in symbols if s} - self._bad
        if not new - self._want and self._ws_task and not self._ws_task.done():
            return
        self._want |= new
        if self._ev_task is None or self._ev_task.done():
            self._ev_task = asyncio.create_task(self._events_loop())
        elif self._ev_ws is not None:
            asyncio.create_task(self._hmr_subscribe())
        if self._ws_task is None or self._ws_task.done():
            self._ws_task = asyncio.create_task(self._ticks_loop())
        elif self._ws is not None:
            asyncio.create_task(self._subscribe_new())

    async def _subscribe_new(self) -> None:
        """One subscribe per instrument: a single unknown symbol rejects the whole message
        (MARKET_INSTRUMENT_NOT_FOUND), which used to silence every tick."""
        todo = sorted(self._want - self._sent - self._bad)
        if not todo or self._ws is None:
            return
        for sym in todo:
            sid = f"ticks-{sym}-{uuid.uuid4().hex[:6]}"
            self._sub_ids[sid] = sym
            self._sent.add(sym)
            await self._ws.send(orjson.dumps({"id": sid, "subscribe": {"event": "ticks", "instruments": [sym]}}).decode())
            await asyncio.sleep(0.05)  # stay well under the inbound message rate

    async def _wait_tick(self, symbol: str, timeout: float = 3.0) -> list | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if symbol in self.ticks:
                return self.ticks[symbol]
            await asyncio.sleep(0.1)
        return None

    # ------------------------------------------------------------ events: HMR + order transactions
    async def _hmr_subscribe(self) -> None:
        todo = sorted(self._want - self._hmr_sent - self._bad)
        if not todo or self._ev_ws is None:
            return
        self._hmr_sent |= set(todo)
        await self._ev_ws.send(orjson.dumps({"id": f"hmr-{uuid.uuid4().hex[:6]}", "subscribe": {"event": "hmr", "instruments": todo}}).decode())

    def _notice(self, level: str, text: str) -> None:
        self.notices.append({"id": uuid.uuid4().hex[:10], "ts": int(time.time()), "level": level, "text": text})

    def _on_transaction(self, m: dict) -> None:
        self._invalidate()  # positions / orders changed: next snapshot is fresh
        ours = str(m.get("operation_id")) in self._my_ops
        for o in (m.get("payload") or {}).get("orders") or []:
            kind, state = o.get("order_type"), o.get("state")
            if kind not in ("limit", "stop"):
                continue
            what = f"{o.get('direction', '').capitalize()} {kind} {o.get('volume')} {o.get('instrument')} @ {o.get('price')}"
            if state == "filled":
                self._notice("success", f"{what} triggered, position opened")
            elif state == "rejected" or (state == "cancelled" and not ours):
                why = ORDER_REASONS.get(o.get("reason") or "", "")
                if not why:
                    h = self.hmr(o.get("instrument") or "")["active"]
                    why = (f"usually insufficient margin (HMR active: leverage 1:{h['leverage']})" if h
                           else "usually insufficient margin")
                self._notice("error", f"{what} cancelled by Exness: {why}")

    async def _events_loop(self) -> None:
        backoff = 1.0
        while True:
            try:
                base = await self._ap()
                path = f"/v1/server-events/accounts/{self.account_id}/ws/events"
                url = base.replace("https://", "wss://").replace("http://", "ws://") + path
                async with websockets.connect(url, subprotocols=["exness-ws-protocol"], open_timeout=10,
                                              additional_headers=self.signer.headers("GET", path),
                                              compression=None, ping_interval=20) as ws:
                    self._ev_ws, self._hmr_sent = ws, set()
                    await ws.send(orjson.dumps({"id": "transactions", "subscribe": {"event": "transactions"}}).decode())
                    await self._hmr_subscribe()
                    backoff = 1.0
                    async for raw in ws:
                        m = orjson.loads(raw)
                        et = m.get("event_type")
                        if et == "hmr_snapshot":
                            per: dict[str, list] = {}
                            for p in m.get("periods") or []:
                                for ins in p.get("instruments") or []:
                                    per.setdefault(ins, []).append(p)
                            self._hmr.update(per)
                        elif et == "transaction_event":
                            self._on_transaction(m)
                        elif m.get("code") not in (None, 200, "200"):
                            log.warning("events ws %s: %s", self.account_id, m)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("events ws %s dropped: %s", self.account_id, e)
            self._ev_ws = None
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    def hmr(self, symbol: str) -> dict:
        return hmr_status(self._hmr.get(symbol) or [])

    async def margin_info(self, symbol: str) -> dict | None:
        """Margin for 1 lot at the leverage Exness applies right now (account leverage, or HMR if lower)."""
        try:
            c = await self.conditions(symbol)
            d = await self.account_details()
        except ExnessError:
            return None
        acc_lev = int(_f((d.get("settings") or {}).get("leverage")) or 1)
        h = self.hmr(symbol)
        lev = min(acc_lev, h["active"]["leverage"]) if h["active"] else acc_lev
        mode = c.get("calc_mode") or "forex"
        contract = _f(c.get("contract_size")) or 1.0
        pct = _f(c.get("margin_percent")) or 1.0
        if mode in ("forex", "forex_no_leverage"):
            per_lot = contract * pct * await self._fx_to_account(c.get("margin_currency") or "")
        else:
            t = self.ticks.get(symbol)
            per_lot = contract * pct * ((t[0] + t[1]) / 2 if t else 0) * await self._fx_to_account(c.get("quote_currency") or "")
        if mode != "forex_no_leverage":
            per_lot /= max(lev, 1)
        return {"per_lot": round(per_lot, 2), "leverage": lev, "account_leverage": acc_lev, "hmr": h}

    async def _margin_check(self, symbol: str, volume: float) -> str | None:
        mi = await self.margin_info(symbol)
        if not mi or not mi["per_lot"]:
            return None
        need = mi["per_lot"] * float(volume)
        free = (await self.account())["margin_free"]
        if need > free:
            hmr_note = f" (HMR active: leverage 1:{mi['leverage']})" if mi["hmr"]["active"] else ""
            return (f"Not enough margin: {volume} lot {symbol} needs ~${need:.2f}, free margin ${free:.2f}{hmr_note}. "
                    "Lower the lot, add balance or wait until HMR ends.")
        return None

    async def _ticks_loop(self) -> None:
        backoff = 1.0
        while True:
            try:
                base = await self._ap()
                path = f"/v1/server-events/accounts/{self.account_id}/ws/ticks"
                url = base.replace("https://", "wss://").replace("http://", "ws://") + path
                async with websockets.connect(url, subprotocols=["exness-ws-protocol"], open_timeout=10,
                                              additional_headers=self.signer.headers("GET", path),
                                              compression=None, ping_interval=20) as ws:
                    self._ws, self._sent = ws, set()
                    await self._subscribe_new()
                    backoff = 1.0
                    async for raw in ws:
                        m = orjson.loads(raw)
                        sym = m.get("instrument")
                        if sym and "bid" in m:
                            ts = m.get("timestamp")
                            ms = int(dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000) if ts else int(time.time() * 1000)
                            self.ticks[sym] = [float(m["bid"]), float(m["ask"]), ms]
                        elif m.get("code") not in (None, 200):
                            bad = self._sub_ids.pop(m.get("id"), None)
                            if bad:
                                self._bad.add(bad)
                                self._want.discard(bad)
                            log.warning("ticks ws %s: %s skipped (%s)", self.account_id, bad or "?", explain(m.get("code"), m.get("error_message")) if m.get("error_message") else m)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("ticks ws %s dropped: %s", self.account_id, e)
            self._ws = None
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    async def h_select(self, symbols) -> bool:
        self._watch(symbols.split(",") if isinstance(symbols, str) else symbols)
        return True

    # ------------------------------------------------------------ positions / orders
    def _price(self, v: float, digits: int) -> str:
        return f"{v:.{digits}f}"

    @staticmethod
    def _vol(v: float, step: float) -> str:
        q = Decimal(str(step)) if step else Decimal("0.01")
        return str((Decimal(str(v)) / q).to_integral_value(ROUND_DOWN) * q)

    async def _positions(self, snap: dict) -> list[dict]:
        sltp = {str(o.get("position_id")): o for o in snap.get("orders", []) if o.get("order_type") == "sltp"}
        out = []
        for p in snap.get("positions", []):
            if p.get("state") != "open":
                continue
            sym = p["instrument"]
            self._watch([sym])
            buy = p.get("direction") == "buy"
            o = sltp.get(str(p["position_id"])) or {}
            t = self.ticks.get(sym)
            open_px, vol = _f(p.get("open_price")), _f(p.get("volume"))
            cur = (t[0] if buy else t[1]) if t else open_px
            try:
                ppu = await self._ppu_lot(sym)
            except ExnessError:
                ppu = 0.0
            out.append({
                "ticket": _id(p["position_id"]),
                "symbol": sym,
                "side": "buy" if buy else "sell",
                "volume": vol,
                "price_open": open_px,
                "price_current": cur,
                "sl": _f(o.get("stop_loss_price")),
                "tp": _f(o.get("take_profit_price")),
                "profit": round((cur - open_px) * (1 if buy else -1) * vol * ppu, 2),
                "swap": _f(p.get("swap")),
                "commission": _f(p.get("commission")),
                "time": _epoch(p.get("create_time")),
                "comment": "",
                "sltp_order": _id(o["order_id"]) if o.get("order_id") else None,
            })
        return out

    @staticmethod
    def _pending(snap: dict) -> list[dict]:
        out = []
        for o in snap.get("orders", []):
            if o.get("order_type") not in ("limit", "stop") or o.get("state") not in ("placed", "pending_new"):
                continue
            out.append({
                "ticket": _id(o["order_id"]),
                "symbol": o.get("instrument"),
                "side": o.get("direction"),
                "kind": o.get("order_type"),
                "volume": _f(o.get("volume")),
                "price": _f(o.get("price")),
                "sl": _f(o.get("stop_loss_price")),
                "tp": _f(o.get("take_profit_price")),
                "time": _epoch(o.get("create_time")),
            })
        return out

    async def h_snapshot(self, symbols) -> dict:
        syms = [s for s in (symbols.split(",") if isinstance(symbols, str) else symbols) if s]
        self._watch(syms)
        snap = await self.snapshot_raw()
        return {
            "ticks": {s: self.ticks[s] for s in syms if s in self.ticks},
            "positions": await self._positions(snap),
            "orders": self._pending(snap),
            "account": await self.account(),
            "margins": {sym: mi for sym in syms if (mi := await self.margin_info(sym))},
            "notices": [n for n in self.notices if n["ts"] > time.time() - 60],
        }

    async def _settle(self, ack: dict, timeout: float = 12.0) -> dict:
        op = ack.get("operation_id")
        if not op:
            return {"ok": True}
        end = time.monotonic() + timeout
        st: dict = {}
        while time.monotonic() < end:
            await asyncio.sleep(0.4)
            try:
                st = await self._req("GET", self._acct(f"trading/operations/{op}"))
            except ExnessError:
                continue
            if st.get("status") == "confirmed":
                self._invalidate()
                return {"ok": True, "order": _id(op)}
            if st.get("status") in ("rejected", "failed"):
                self._invalidate()
                return {"ok": False, "error": {"code": st.get("error_code", -1), "message": explain(st.get("error_code"), st.get("error_message") or st["status"])}}
        self._invalidate()
        return {"ok": True, "order": _id(op), "pending": True}

    async def _send(self, method: str, rest: str, body: dict | None = None) -> dict:
        try:
            ack = await self._req(method, self._acct(rest), body, ok=(200, 202))
        except ExnessError as e:
            return {"ok": False, "error": {"code": -1, "message": str(e)}}
        if ack.get("operation_id"):
            self._my_ops.append(str(ack["operation_id"]))
        return await self._settle(ack)

    async def _levels(self, symbol: str, is_buy: bool, volume: float, price: float, tp_usd, sl_usd):
        c = await self.conditions(symbol)
        digits = int(c.get("point_digits") or 2)
        ppu = await self._ppu_lot(symbol, c) * float(volume)
        if not ppu:
            return None, None, digits, "Could not calculate profit"
        sign = 1 if is_buy else -1
        tp = round(price + sign * float(tp_usd) / ppu, digits) if tp_usd else None
        sl = round(price - sign * float(sl_usd) / ppu, digits) if sl_usd else None
        return tp, sl, digits, None

    async def h_order(self, symbol, side, volume, tp_usd=None, sl_usd=None, deviation=30, comment="trendaq"):
        c = await self.conditions(symbol)
        self._watch([symbol])
        t = self.ticks.get(symbol) or await self._wait_tick(symbol)
        if not t:
            return {"ok": False, "error": {"code": -1, "message": f"No price for {symbol}"}}
        is_buy = side == "buy"
        price = t[1] if is_buy else t[0]
        if (merr := await self._margin_check(symbol, volume)):
            return {"ok": False, "error": {"code": int(ExnessCode.TRADING_RULE_INSUFFICIENT_MARGIN), "message": merr}}
        tp, sl, digits, err = await self._levels(symbol, is_buy, volume, price, tp_usd, sl_usd)
        if err:
            return {"ok": False, "error": {"code": -1, "message": err}}
        # no `deviation`: Exness rejects it (REQUEST_INVALID) on market-execution accounts
        body = {"instrument": symbol, "side": side, "volume": self._vol(float(volume), _f(c.get("volume_step"))),
                "comment": comment}
        if tp is not None:
            body["take_profit_price"] = self._price(tp, digits)
        if sl is not None:
            body["stop_loss_price"] = self._price(sl, digits)
        before = {str(p["position_id"]) for p in (await self.snapshot_raw(0)).get("positions", [])}
        res = await self._send("POST", "trading/positions", body)
        if not res["ok"] or not (tp_usd or sl_usd):
            return res
        # Fill price can slip from the quote: re-anchor TP/SL to the real open price so the $ target is exact.
        snap = await self.snapshot_raw(0)
        new = [p for p in snap.get("positions", []) if str(p["position_id"]) not in before and p["instrument"] == symbol]
        if new:
            p = new[0]
            res["position"] = _id(p["position_id"])
            tp2, sl2, _, _ = await self._levels(symbol, is_buy, _f(p["volume"]), _f(p["open_price"]), tp_usd, sl_usd)
            if (tp2, sl2) != (tp, sl):
                await self._set_sltp(snap, p["position_id"], tp2, sl2, digits)
        return res

    async def _set_sltp(self, snap: dict, position_id, tp, sl, digits) -> dict:
        body = {"take_profit_price": self._price(tp, digits) if tp else None,
                "stop_loss_price": self._price(sl, digits) if sl else None}
        o = next((o for o in snap.get("orders", []) if o.get("order_type") == "sltp" and str(o.get("position_id")) == str(position_id)), None)
        if o:
            return await self._send("PATCH", f"trading/orders/{o['order_id']}", body)
        if tp is None and sl is None:
            return {"ok": True}
        return await self._send("POST", "trading/orders", {"type": "sltp", "position_id": str(position_id),
                                                           **{k: v for k, v in body.items() if v is not None}})

    async def h_pending(self, symbol, side, volume, price, tp_usd=None, sl_usd=None, comment="trendaq pending"):
        c = await self.conditions(symbol)
        self._watch([symbol])
        t = self.ticks.get(symbol) or await self._wait_tick(symbol)
        is_buy = side == "buy"
        digits = int(c.get("point_digits") or 2)
        price = round(float(price), digits)
        # Like the Exness web terminal: the side + where the price sits decides the order type.
        # buy below ask = BUY LIMIT, buy above ask = BUY STOP; sell above bid = SELL LIMIT, below = SELL STOP.
        kind = self.pending_kind(is_buy, price, t)
        if kind is None:
            return {"ok": False, "error": {"code": -1, "message": "Price is at the market: use a Market order instead of pending"}}
        tp, sl, digits, err = await self._levels(symbol, is_buy, volume, price, tp_usd, sl_usd)
        if err:
            return {"ok": False, "error": {"code": -1, "message": err}}
        body = {"instrument": symbol, "side": side, "type": kind, "price": self._price(price, digits),
                "volume": self._vol(float(volume), _f(c.get("volume_step"))), "comment": comment}
        if tp is not None:
            body["take_profit_price"] = self._price(tp, digits)
        if sl is not None:
            body["stop_loss_price"] = self._price(sl, digits)
        res = await self._send("POST", "trading/orders", body)
        if res.get("ok"):
            res["kind"] = kind
        return res

    @staticmethod
    def pending_kind(is_buy: bool, price: float, tick: list | None) -> str | None:
        if not tick:
            return "limit"
        bid, ask = tick[0], tick[1]
        if is_buy:
            return "limit" if price < ask else "stop" if price > ask else None
        return "limit" if price > bid else "stop" if price < bid else None

    async def h_cancel(self, ticket):
        return await self._send("DELETE", f"trading/orders/{ticket}")

    async def h_modify(self, ticket, tp_usd=None, sl_usd=None):
        snap = await self.snapshot_raw(0)
        p = next((p for p in snap.get("positions", []) if str(p["position_id"]) == str(ticket)), None)
        if not p:
            return {"ok": False, "error": {"code": -1, "message": "Position not found"}}
        tp, sl, digits, err = await self._levels(p["instrument"], p.get("direction") == "buy", _f(p["volume"]),
                                                 _f(p["open_price"]), tp_usd, sl_usd)
        if err:
            return {"ok": False, "error": {"code": -1, "message": err}}
        return await self._set_sltp(snap, p["position_id"], tp, sl, digits)

    async def h_close(self, ticket, volume=None, deviation=30):
        q = f"?volume={volume}" if volume else ""
        return await self._send("DELETE", f"trading/positions/{ticket}{q}")

    async def h_close_all(self, symbol=None, only=None):
        snap = await self.h_snapshot("")
        done, failed = 0, []
        for p in snap["positions"]:
            if symbol and p["symbol"] != symbol:
                continue
            if only == "profit" and p["profit"] <= 0:
                continue
            if only == "loss" and p["profit"] >= 0:
                continue
            r = await self.h_close(p["ticket"])
            if r["ok"]:
                done += 1
            else:
                failed.append({"ticket": p["ticket"], "error": r["error"]})
        return {"ok": not failed, "closed": done, "failed": failed}

    # ------------------------------------------------------------ history
    async def h_history(self, ts_from, ts_to):
        items, cursor = [], None
        now = int(time.time())
        ts_from = max(int(ts_from), now - 30 * 86400 + 120)  # Exness history window: 30 days
        frm, to = _iso(ts_from), _iso(min(int(ts_to), now))
        for _ in range(20):
            q = f"?cursor={cursor}&limit=200" if cursor else f"?from={frm}&to={to}&limit=200"
            j = await self._req("GET", self._acct("history/deals") + q)
            items += [i["deal"] for i in j.get("items", [])]
            cursor = j.get("next_cursor")
            if not j.get("has_more") or not cursor:
                break
        by_pos: dict[str, list] = {}
        for d in items:
            if d.get("type") in ("open", "close") and d.get("position_id"):
                by_pos.setdefault(str(d["position_id"]), []).append(d)
        out = []
        for pid, ds in by_pos.items():
            ins = [d for d in ds if d["type"] == "open"]
            outs = [d for d in ds if d["type"] == "close"]
            if not outs:
                continue
            first, last = (ins[0] if ins else None), outs[-1]
            is_buy = (first.get("direction") == "buy") if first else (last.get("direction") == "sell")
            profit = sum(_f((d.get("profit") or {}).get("amount")) + _f(d.get("commission")) for d in ds)
            out.append({
                "position": _id(pid),
                "symbol": last.get("instrument"),
                "side": "buy" if is_buy else "sell",
                "volume": sum(_f(d.get("volume")) for d in outs),
                "open_time": _epoch(first["create_time"]) if first else None,
                "open_price": _f(first.get("price")) if first else None,
                "close_time": _epoch(last["create_time"]),
                "close_price": _f(last.get("price")),
                "profit": round(profit, 2),
                "reason": None,
            })
        out.sort(key=lambda x: x["close_time"] or 0, reverse=True)
        return out

    # ------------------------------------------------------------ dispatch
    async def call(self, fn: str, *args, **kwargs) -> Any:
        f = getattr(self, fn, None)
        if f is None or not fn.startswith("h_"):
            raise ExnessError(f"{fn} is not supported by the Exness API")
        return await f(*args, **kwargs)

    async def close(self) -> None:
        for task in (self._ws_task, self._ev_task):
            if task:
                task.cancel()
        await self.http.aclose()
