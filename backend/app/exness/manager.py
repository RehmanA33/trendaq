"""Trading accounts, one Exness Trader API client per account (no MT5 terminal).

Each user attaches accounts with their own Exness Account ID + API key + secret key. The secret is
stored encrypted; every request is signed with that account's key, so users are fully isolated.
DB columns: `login` = Exness account id, `server` = gateway host,
`password_enc` = encrypted JSON {api_key, secret}, `slot` = "exness-api".
"""
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import orjson
from fastapi import HTTPException, WebSocket

from .. import db
from .client import DEFAULT_GATEWAY, ExnessError, ExnessTerminal
from ..security import decrypt, encrypt

log = logging.getLogger("trendaq.manager")
TICK_INTERVAL = 0.25
SLOT = "exness-api"


@dataclass
class Account:
    id: int
    user_id: int
    login: int
    server: str
    label: str
    slot: str = SLOT
    status: str = "connecting"  # connecting | connected | error
    error: str | None = None
    info: dict | None = None
    algo_trading: bool = True
    term: ExnessTerminal | None = None
    subs: dict[WebSocket, set[str]] = field(default_factory=dict)
    stream: asyncio.Task | None = None

    def public(self) -> dict[str, Any]:
        mode = (self.info or {}).get("trade_mode")
        return {
            "id": self.id,
            "user_id": self.user_id,
            "login": self.login,
            "server": (self.info or {}).get("server") or self.server,
            "label": self.label,
            "status": self.status,
            "error": self.error,
            "mode": "live" if mode == 2 else "demo",
            "algo_trading": self.algo_trading,
            "info": self.info,
        }


CREDS_ERROR = "The saved key for this account cannot be decrypted (was APP_SECRET changed?). Remove the account and add it again."


def _creds(row) -> dict:
    """Decrypted {api_key, secret}; fails when APP_SECRET changed since the account was saved."""
    try:
        c = orjson.loads(decrypt(row["password_enc"]))
    except Exception as e:  # noqa: BLE001
        raise ExnessError(CREDS_ERROR) from e
    if not isinstance(c, dict) or not c.get("api_key") or not c.get("secret"):
        raise ExnessError(CREDS_ERROR)
    return c


class Manager:
    def __init__(self) -> None:
        self.accounts: dict[int, Account] = {}
        self._watchdog: asyncio.Task | None = None

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        for row in db.query("SELECT * FROM accounts ORDER BY id"):
            acc = Account(id=row["id"], user_id=row["user_id"], login=row["login"], server=row["server"],
                          label=row["label"] or "")
            self.accounts[acc.id] = acc
            try:
                c = _creds(row)
                acc.term = ExnessTerminal(acc.login, c["api_key"], c["secret"], acc.server)
            except ExnessError as e:
                acc.status, acc.error = "error", str(e)
                continue
            asyncio.create_task(self.connect(acc))
        self._watchdog = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        if self._watchdog:
            self._watchdog.cancel()
        for acc in self.accounts.values():
            if acc.stream:
                acc.stream.cancel()
            if acc.term:
                await acc.term.close()

    async def _watch(self) -> None:
        """Refresh account state and retry accounts that failed (network blip, Exness outage)."""
        while True:
            await asyncio.sleep(20)
            for acc in list(self.accounts.values()):
                if acc.term is None:
                    continue
                st = await acc.term.h_status()
                if st.get("connected"):
                    acc.info, acc.status, acc.error = st["account"], "connected", None
                else:
                    acc.status, acc.error = "error", st["error"]["message"]

    async def connect(self, acc: Account) -> None:
        if acc.term is None:
            return
        acc.status = "connecting"
        res = await acc.term.h_login()
        if res.get("ok"):
            acc.status, acc.error, acc.info = "connected", None, res["account"]
            acc.algo_trading = acc.info.get("trade_allowed", True)
        else:
            acc.status, acc.error = "error", res["error"]["message"]

    # ------------------------------------------------------------ accounts
    async def test(self, account_id: int, api_key: str, secret: str, gateway: str, keep: bool = False) -> dict:
        try:
            term = ExnessTerminal(account_id, api_key, secret, gateway or DEFAULT_GATEWAY)
        except ExnessError as e:
            raise HTTPException(400, str(e)) from e
        try:
            res = await asyncio.wait_for(term.h_login(), timeout=30)
        except (TimeoutError, asyncio.TimeoutError):
            res = {"ok": False, "error": {"message": "The Exness API did not respond within 30 seconds"}}
        if not res.get("ok") or not keep:
            await term.close()
        if not res.get("ok"):
            raise HTTPException(400, f"Connect fail: {res['error']['message']}")
        acc = res["account"]
        out = {"account": acc, "algo_trading": acc.get("trade_allowed", True), "investor": not acc.get("trade_allowed", True)}
        if keep:
            out["term"] = term
        return out

    async def add(self, user_id: int, account_id: int, api_key: str, secret: str, gateway: str, label: str) -> Account:
        gateway = (gateway or DEFAULT_GATEWAY).strip()
        t = await self.test(account_id, api_key, secret, gateway, keep=True)
        enc = encrypt(orjson.dumps({"api_key": api_key.strip(), "secret": secret.strip()}).decode())
        existing = db.one("SELECT id FROM accounts WHERE user_id = ? AND login = ?", (user_id, account_id))
        if existing:
            db.execute("UPDATE accounts SET password_enc=?, label=?, server=?, slot=? WHERE id=?",
                       (enc, label, gateway, SLOT, existing["id"]))
            acc = self.accounts.get(existing["id"]) or Account(id=existing["id"], user_id=user_id, login=account_id,
                                                               server=gateway, label=label)
            acc.label, acc.server = label, gateway
            if acc.term:
                await acc.term.close()
        else:
            aid = db.execute(
                "INSERT INTO accounts(user_id, login, server, password_enc, label, slot, created) VALUES(?,?,?,?,?,?,?)",
                (user_id, account_id, gateway, enc, label, SLOT, db.now()),
            )
            acc = Account(id=aid, user_id=user_id, login=account_id, server=gateway, label=label)
        self.accounts[acc.id] = acc
        acc.term = t["term"]
        acc.status, acc.error, acc.info, acc.algo_trading = "connected", None, t["account"], t["algo_trading"]
        return acc

    def get_user_accounts(self, user_id: int) -> list[dict]:
        """Return public representation of accounts belonging strictly to user_id."""
        return [acc.public() for acc in self.accounts.values() if acc.user_id == user_id]

    def get_for_user(self, user_id: int, aid: int) -> Account:
        acc = self.accounts.get(aid)
        if acc is None or acc.user_id != user_id:
            raise HTTPException(404, "Account not found or no permission")
        return acc

    async def remove_for_user(self, user_id: int, aid: int) -> None:
        acc = self.get_for_user(user_id, aid)
        if acc.stream:
            acc.stream.cancel()
        if acc.term:
            await acc.term.close()
        db.execute("DELETE FROM accounts WHERE id = ? AND user_id = ?", (aid, user_id))
        self.accounts.pop(aid, None)

    async def _call(self, acc: Account, fn: str, *args, **kwargs) -> Any:
        if acc.term is None:
            raise HTTPException(503, acc.error or "Account not connected")
        if acc.status != "connected":
            await self.connect(acc)
            if acc.status != "connected":
                raise HTTPException(503, f"Account not connected: {acc.error}")
        try:
            return await acc.term.call(fn, *args, **kwargs)
        except ExnessError as e:
            raise HTTPException(502, str(e)) from e

    async def call_for_user(self, user_id: int, aid: int, fn: str, *args, **kwargs) -> Any:
        return await self._call(self.get_for_user(user_id, aid), fn, *args, **kwargs)

    async def call(self, aid: int, fn: str, *args, **kwargs) -> Any:
        acc = self.accounts.get(aid)
        if acc is None:
            raise HTTPException(404, "Account not found")
        return await self._call(acc, fn, *args, **kwargs)

    async def broadcast_ai(self, symbol: str, data: dict, user_id: int) -> None:
        """Push a fresh AI analysis to this user's open terminals only (it was made with their key and model)."""
        payload = orjson.dumps({"type": "ai_analysis", "symbol": symbol, "data": data}).decode()
        for acc in list(self.accounts.values()):
            if not acc.subs or acc.user_id != user_id:
                continue
            for ws in list(acc.subs):
                try:
                    await ws.send_text(payload)
                except Exception:
                    pass

    # ------------------------------------------------------------ live stream
    async def subscribe(self, user_id: int, aid: int, ws: WebSocket, symbols: list[str]) -> None:
        acc = self.get_for_user(user_id, aid)
        acc.subs[ws] = set(symbols[:40])
        if symbols:
            asyncio.create_task(self._safe(self.call_for_user(user_id, aid, "h_select", ",".join(symbols[:40]))))
        if acc.stream is None or acc.stream.done():
            acc.stream = asyncio.create_task(self._stream(acc))

    def unsubscribe(self, aid: int, ws: WebSocket) -> None:
        acc = self.accounts.get(aid)
        if acc:
            acc.subs.pop(ws, None)

    @staticmethod
    async def _safe(coro) -> None:
        try:
            await coro
        except Exception as e:  # noqa: BLE001
            log.debug("background call failed: %s", e)

    async def _stream(self, acc: Account) -> None:
        last = b""
        while acc.subs:
            try:
                if acc.term is None:
                    break
                symbols = sorted(set().union(*acc.subs.values()))
                snap = await acc.term.call("h_snapshot", ",".join(symbols))
                if snap.get("account"):
                    acc.info = snap["account"]
                payload = orjson.dumps({"type": "snapshot", **snap})
                if payload != last:
                    last = payload
                    text = payload.decode()
                    for ws in list(acc.subs):
                        try:
                            await ws.send_text(text)
                        except Exception:  # noqa: BLE001
                            acc.subs.pop(ws, None)
            except Exception as e:  # noqa: BLE001
                log.debug("stream error %s: %s", acc.login, e)
                await asyncio.sleep(2)
            await asyncio.sleep(TICK_INTERVAL)


manager = Manager()
