"""Today's signal: the latest BUY / SELL (market or pending) the analysis gave, and whether it is still valid.

- A new row is written only when the decision really changes: other side, pending -> market, or a pending
  entry that moved more than half an ATR. The same AI answer is never logged twice, a running trade of the
  same side is kept, and small wiggles keep the stored levels, so a limit price doesn't jump on every refresh.
- Each read checks the entry-timeframe candles since the signal: pending -> filled when price touches the
  entry; filled -> TP hit / SL hit. A newer different signal marks the old one "replaced".
- Only today's (UTC) signals count; the UI shows just the latest one, and nothing when there is none today.
"""
from __future__ import annotations

import time

import orjson

from .. import db
from .smc import H, L, T

ACTIVE = ("waiting", "running")
STICKY_ATR = 0.5


def key(symbol: str, cfg: dict) -> str:
    return f"{symbol}:{cfg['tf']}:{cfg['target_usd']:g}"


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _short(text: str, n: int = 160) -> str:
    """First sentence (or the first n characters) of the AI's reason."""
    t = " ".join((text or "").split())
    i = t.find(". ")
    if 0 < i < n:
        t = t[: i + 1]
    return t[:n].rstrip()


def latest(k: str) -> dict | None:
    r = db.one("SELECT * FROM signals WHERE skey = ? AND day = ? ORDER BY id DESC LIMIT 1", (k, _today()))
    if not r:
        return None
    return {**r, "levels": orjson.loads(r["levels"]), "valid": r["status"] in ACTIVE}


def validate(k: str, candles: list) -> None:
    """Move today's active signals forward using candles that opened after them."""
    rows = db.query("SELECT * FROM signals WHERE skey = ? AND day = ? AND status IN ('waiting', 'running')", (k, _today()))
    for r in rows:
        lv = orjson.loads(r["levels"])
        buy = r["side"] == "buy"
        status, filled = r["status"], r["filled_ts"]
        for b in candles:
            if b[T] < r["ts"]:  # opened before the signal: its high / low may be older than the signal
                continue
            if status == "waiting":
                if not ((b[L] <= lv["entry"]) if buy else (b[H] >= lv["entry"])):
                    continue
                status, filled = "running", b[T]
            if (b[L] <= lv["sl"]) if buy else (b[H] >= lv["sl"]):  # a candle touching both counts as the stop
                status = "sl_hit"
                break
            if (b[H] >= lv["tp"]) if buy else (b[L] <= lv["tp"]):
                status = "tp_hit"
                break
        if status != r["status"]:
            db.execute("UPDATE signals SET status = ?, filled_ts = ?, closed_ts = ? WHERE id = ?",
                       (status, filled, int(time.time()) if status not in ACTIVE else None, r["id"]))


def record(k: str, symbol: str, side: str, levels: dict, reason: str, atr: float, gen: int) -> dict:
    """Log the signal if it is new. Returns the levels to show: the stored ones for an unchanged pending idea.
    gen = generated_at of the AI answer."""
    pending = bool(levels.get("is_limit"))
    cur = latest(k)
    if cur and cur["gen"] == gen:
        return levels  # this AI answer is already logged
    if cur and cur["valid"] and cur["side"] == side:
        if cur["status"] == "running":
            return levels  # a trade of this side is already running
        if pending and abs(cur["levels"]["entry"] - levels["entry"]) <= STICKY_ATR * (atr or 0):
            return cur["levels"]  # same pending idea: keep the same numbers
    now = int(time.time())
    if cur and cur["valid"]:
        db.execute("UPDATE signals SET status = 'replaced', closed_ts = ? WHERE id = ?", (now, cur["id"]))
    db.execute(
        "INSERT INTO signals(skey, symbol, day, ts, gen, side, kind, levels, reason, status) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (k, symbol, _today(), now, gen, side, levels.get("limit_type") or "MARKET", orjson.dumps(levels).decode(),
         _short(reason), "waiting" if pending else "running"),
    )
    return levels
