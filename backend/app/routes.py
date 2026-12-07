import asyncio
import re
import time
from typing import Annotated

import orjson
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import cache, db
from .analysis import ai, engine
from .analysis.worker import worker
from .config import ALLOW_REGISTRATION, COOKIE_SECURE, SERVER_UTC_OFFSET, SESSION_DAYS
from .exness.manager import manager
from .security import (
    COOKIE,
    check_rate_limit,
    client_ip,
    decrypt_or_plain,
    drop_session,
    encrypt,
    hash_password,
    new_session,
    record_login_failure,
    record_login_success,
    require_auth,
    verify_password,
    ws_authed,
)

public = APIRouter(prefix="/api")
api = APIRouter(prefix="/api")

UserDep = Annotated[dict, Depends(require_auth)]


# ------------------------------------------------------------------ auth (multi-user)
class AuthIn(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=200)


@public.post("/auth/register")
async def register(body: AuthIn, response: Response):
    if not ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is closed on this server")
    uname = body.username.strip()
    if not re.match(r"^[a-zA-Z0-9_]{3,30}$", uname):
        raise HTTPException(400, "Username must be 3-30 characters (letters, numbers, underscore)")
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")

    existing = db.get_user_by_username(uname)
    if existing:
        raise HTTPException(409, f"Username '{uname}' is taken. Sign in or choose another name.")

    h = hash_password(body.password)
    uid = db.create_user(uname, h)

    # 1-Year Session Token
    token = new_session(uid, days=SESSION_DAYS)
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
    )
    return {"ok": True, "user": {"id": uid, "username": uname}}


@public.post("/auth/login")
async def login(body: AuthIn, request: Request, response: Response):
    ip = client_ip(request)
    check_rate_limit(ip)

    uname = body.username.strip()
    user = db.get_user_by_username(uname)
    if not user or not verify_password(body.password, user["password_hash"]):
        record_login_failure(ip)
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Wrong username or password")

    record_login_success(ip)

    # 1-Year Session Token
    token = new_session(user["id"], days=SESSION_DAYS)
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
    )
    return {"ok": True, "user": {"id": user["id"], "username": user["username"]}}


@public.post("/auth/logout")
async def logout(request: Request, response: Response):
    drop_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@api.get("/auth/me")
async def me(user: UserDep):
    return {"ok": True, "user": user}


# ------------------------------------------------------------------ accounts (multi-tenant)
class AccountIn(BaseModel):
    """Exness Trader API credentials (Personal Area > API management)."""
    account_id: int = Field(gt=0)
    api_key: str = Field(min_length=10, max_length=200)
    secret_key: str = Field(min_length=64, max_length=300)
    gateway: str = Field(default="api.exness.com", max_length=200, pattern=r"^[A-Za-z0-9.\-:/]+$")
    label: str = ""


@api.get("/accounts")
async def accounts(user: UserDep):
    return {"accounts": manager.get_user_accounts(user["id"])}


@api.post("/accounts/test")
async def test_account(body: AccountIn, user: UserDep):
    r = await manager.test(body.account_id, body.api_key, body.secret_key, body.gateway)
    acc = r["account"]
    return {
        "ok": True,
        "account": acc,
        "mode": "live" if acc.get("trade_mode") == 2 else "demo",
        "algo_trading": r["algo_trading"],
        "investor": r.get("investor", False),
    }


@api.post("/accounts")
async def add_account(body: AccountIn, user: UserDep):
    try:
        acc = await manager.add(user["id"], body.account_id, body.api_key, body.secret_key, body.gateway, body.label.strip())
        return acc.public()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Account add error: {str(e)}")


@api.delete("/accounts/{aid}")
async def remove_account(aid: int, user: UserDep):
    await manager.remove_for_user(user["id"], aid)
    return {"ok": True}


@api.post("/accounts/{aid}/reconnect")
async def reconnect(aid: int, user: UserDep):
    acc = manager.get_for_user(user["id"], aid)
    await manager.connect(acc)
    return acc.public()


# ------------------------------------------------------------------ settings (scoped to user)
class SettingsIn(BaseModel):
    watchlist: list[str] | None = None
    analysis_tf: str | None = Field(default=None, pattern="^(M5|M15|M30|H1|H2|H4|D1|W1)$")
    target_usd: float | None = Field(default=None, gt=0, le=100000)
    ai_key: str | None = Field(default=None, max_length=300)  # write-only; "" = remove the key (no AI)
    ai_mode: str | None = Field(default=None, pattern="^(free|paid)$")
    ai_model: str | None = Field(default=None, max_length=150, pattern=r"^[A-Za-z0-9._:/\-]*$")
    ai_fallback: bool | None = None


def _public_settings(user: dict) -> dict:
    s = db.get_settings(user["id"])
    own = s.pop("ai_key", "")
    s["ai_key_own"] = bool(own)
    s["ai_key_last4"] = decrypt_or_plain(own)[-4:] if own else None
    s["ai_key_set"] = ai.configured(user["id"])
    return s


@api.get("/settings")
async def get_settings(user: UserDep):
    return _public_settings(user)


@api.put("/settings")
async def put_settings(body: SettingsIn, request: Request, user: UserDep):
    raw = await request.json()
    values = {k: v for k, v in body.model_dump().items() if k in raw}
    if "watchlist" in values:
        values["watchlist"] = list(dict.fromkeys(values["watchlist"]))[:12]
    if values.get("ai_key") is not None:
        key = values["ai_key"].strip()
        if key:  # a new own key: check it with OpenRouter before saving it (encrypted)
            info = await ai.key_info(key)
            if not info["ok"]:
                raise HTTPException(400, info["error"])
            values["ai_key"] = encrypt(key)
        else:
            values["ai_key"] = ""
    own_key = values["ai_key"] if "ai_key" in values else db.get_settings(user["id"]).get("ai_key")
    if values.get("ai_mode") == "paid" and not own_key:
        raise HTTPException(400, "Add your OpenRouter key first to use paid models")
    if values.get("ai_mode") is not None and "ai_model" not in values:
        values["ai_model"] = ""  # switching free / paid clears a model of the other kind
    if "ai_key" in values and not values["ai_key"]:
        values.update(ai_mode="free", ai_model="", ai_auto=False)  # key removed: no AI until a new key
    if "analysis_tf" in values or "target_usd" in values:
        cache.drop("ai:")
    db.set_settings(user["id"], values)
    return _public_settings(user)


@api.get("/ai/model")
async def ai_model(user: UserDep):
    """The model this user's next analysis uses, and their key's state (free quota left, credit)."""
    try:
        key = ai._key(user["id"])
        info = await ai.key_info(key) if key else {"ok": False, "error": "No key set"}
        return {"ok": info["ok"], "model": await ai.model_name(user["id"]), "key": info,
                "usage": await ai.usage(user["id"]), "error": info.get("error")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


@api.get("/ai/models")
async def ai_models(user: UserDep, mode: str = Query("free", pattern="^(free|paid)$")):
    """Models for the Settings dropdown: they read the chart and answer in JSON, with the price of one analysis."""
    try:
        return {"models": await ai.choices(mode), "recommended": ai.RECOMMENDED[mode]}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Could not load the OpenRouter model list: {e}") from e


# ------------------------------------------------------------------ auto analysis (each user's own, on their key)
class WorkerIn(BaseModel):
    on: bool


@api.get("/ai/worker")
async def ai_worker_status(user: UserDep):
    return {**worker.status(user["id"]), "usage": await ai.usage(user["id"])}


@api.post("/ai/worker")
async def ai_worker_toggle(body: WorkerIn, user: UserDep):
    if body.on and not ai.configured(user["id"]):
        raise HTTPException(400, "Add your Groq or OpenRouter key in Settings first")
    return {**worker.enable(user["id"], body.on), "usage": await ai.usage(user["id"])}


# ------------------------------------------------------------------ market
def resolve(names: list[tuple[str, str, str]], wanted: str) -> str | None:
    w = wanted.upper()
    exact = next((n for n, _, _ in names if n.upper() == w), None)
    if exact:
        return exact
    cands = [n for n, _, _ in names if n.upper().startswith(w) and len(n) - len(w) <= 3]
    return min(cands, key=len) if cands else None


async def all_symbols(user_id: int, aid: int) -> list:
    return await cache.cached(f"symbols:{aid}", 3600, lambda: manager.call_for_user(user_id, aid, "h_symbols_all"))


@api.get("/{aid}/symbols/search")
async def search(aid: int, user: UserDep, q: str = Query(min_length=1, max_length=30)):
    names = await all_symbols(user["id"], aid)
    ql = q.lower()
    scored = []
    for n, desc, path in names:
        nl = n.lower()
        if nl.startswith(ql):
            score = 0
        elif ql in nl:
            score = 1
        elif ql in (desc or "").lower():
            score = 2
        else:
            continue
        scored.append((score, len(n), n, desc, path))
    scored.sort()
    return {"results": [{"name": n, "description": d, "path": p} for _, _, n, d, p in scored[:20]]}


@api.get("/{aid}/watchlist")
async def watchlist(aid: int, user: UserDep):
    names = await all_symbols(user["id"], aid)
    user_settings = db.get_settings(user["id"])
    out = []
    for w in user_settings["watchlist"]:
        r = resolve(names, w)
        if r and r not in out:
            out.append(r)
    return {"symbols": out}


@api.get("/{aid}/symbol/{symbol}")
async def symbol(aid: int, symbol: str, user: UserDep):
    manager.get_for_user(user["id"], aid)
    return await engine.symbol_info(aid, symbol)


@api.get("/{aid}/candles")
async def candles(aid: int, symbol: str, user: UserDep, tf: str = "M15", count: int = Query(500, le=3000)):
    manager.get_for_user(user["id"], aid)
    if tf not in ("M1", "M5", "M15", "M30", "H1", "H2", "H4", "D1", "W1"):
        raise HTTPException(400, "Invalid timeframe")
    return {"symbol": symbol, "tf": tf, "candles": await engine.rates(aid, symbol, tf, count)}


# ------------------------------------------------------------------ trading
class OrderIn(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    volume: float = Field(gt=0)
    tp_usd: float | None = Field(default=None, ge=0)
    sl_usd: float | None = Field(default=None, ge=0)
    type: str = Field(default="market", pattern="^(market|limit)$")
    price: float | None = Field(default=None, gt=0)  # required for limit orders


class ModifyIn(BaseModel):
    tp_usd: float | None = Field(default=None, ge=0)
    sl_usd: float | None = Field(default=None, ge=0)


class CloseAllIn(BaseModel):
    symbol: str | None = None
    only: str | None = Field(default=None, pattern="^(profit|loss)$")


def _check(res: dict) -> dict:
    if not res.get("ok"):
        err = res.get("error") or {}
        raise HTTPException(400, err.get("message") or "Order fail")
    return res


@api.post("/{aid}/order")
async def order(aid: int, body: OrderIn, user: UserDep):
    if body.type == "limit":
        if not body.price:
            raise HTTPException(400, "A price is required for a limit order")
        return _check(
            await manager.call_for_user(
                user["id"], aid, "h_pending",
                body.symbol, body.side, body.volume, body.price, body.tp_usd or None, body.sl_usd or None,
            )
        )
    return _check(
        await manager.call_for_user(
            user["id"],
            aid,
            "h_order",
            body.symbol,
            body.side,
            body.volume,
            body.tp_usd or None,
            body.sl_usd or None,
        )
    )


@api.post("/{aid}/positions/{ticket}/modify")
async def modify(aid: int, ticket: int, body: ModifyIn, user: UserDep):
    return _check(await manager.call_for_user(user["id"], aid, "h_modify", ticket, body.tp_usd or None, body.sl_usd or None))


@api.post("/{aid}/positions/{ticket}/close")
async def close(aid: int, ticket: int, user: UserDep):
    return _check(await manager.call_for_user(user["id"], aid, "h_close", ticket))


@api.post("/{aid}/orders/{ticket}/cancel")
async def cancel_order(aid: int, ticket: int, user: UserDep):
    return _check(await manager.call_for_user(user["id"], aid, "h_cancel", ticket))


@api.post("/{aid}/positions/close-all")
async def close_all(aid: int, body: CloseAllIn, user: UserDep):
    return await manager.call_for_user(user["id"], aid, "h_close_all", body.symbol, body.only)


@api.get("/{aid}/history")
async def history(aid: int, user: UserDep, days: int = Query(1, ge=1, le=365)):
    now = int(time.time())
    if days == 1:
        start = now - (now + int(SERVER_UTC_OFFSET * 3600)) % 86400
    else:
        start = now - days * 86400
    rows = await manager.call_for_user(user["id"], aid, "h_history", start, now + 3600)
    profit = round(sum(r["profit"] for r in rows), 2)
    wins = sum(1 for r in rows if r["profit"] > 0)
    return {
        "trades": rows,
        "summary": {
            "count": len(rows),
            "profit": profit,
            "wins": wins,
            "losses": len(rows) - wins,
            "win_rate": round(wins / len(rows) * 100, 1) if rows else 0,
        },
    }


# ------------------------------------------------------------------ analysis
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


@api.get("/{aid}/analysis/{symbol}")
async def analysis(aid: int, symbol: str, user: UserDep, refresh: bool = False, run: bool = True):
    manager.get_for_user(user["id"], aid)
    return await engine.analysis(aid, symbol, refresh=refresh, run=run, user_id=user["id"])


@api.get("/{aid}/overview/{symbol}")
async def overview(aid: int, symbol: str, user: UserDep):
    manager.get_for_user(user["id"], aid)
    return await engine.overview(aid, symbol, user_id=user["id"])


@api.post("/{aid}/analysis/{symbol}/ask")
async def ask(aid: int, symbol: str, body: AskIn, user: UserDep):
    manager.get_for_user(user["id"], aid)
    try:
        return {"answer": await engine.ask(aid, symbol, body.question, user_id=user["id"])}
    except ai.AIError as e:
        raise HTTPException(400, str(e)) from e


# ------------------------------------------------------------------ live websocket
@public.websocket("/ws/{aid}")
async def ws(websocket: WebSocket, aid: int):
    user = ws_authed(websocket)
    if not user:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    try:
        manager.get_for_user(user["id"], aid)
    except HTTPException:
        await websocket.close(code=4404)
        return
    await manager.subscribe(user["id"], aid, websocket, [])
    try:
        while True:
            msg = orjson.loads(await websocket.receive_text())
            if msg.get("type") == "subscribe":
                await manager.subscribe(user["id"], aid, websocket, [str(s) for s in msg.get("symbols", [])])
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.unsubscribe(aid, websocket)
