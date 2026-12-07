"""Helpers for the Exness events WebSocket: HMR periods, request rate limiting.

HMR (High Margin Requirement) periods come as `hmr_snapshot` events, e.g.
  {"event_type": "regular",  "leverage": "100", "start_time": "2026-11-06 12:30:00", "end_time": "2026-11-06 13:31:30"}
  {"event_type": "periodic", "leverage": "200", "start_time": "Fri, 18:55:00",       "end_time": "Sun, 23:05:00"}
Regular periods are UTC date-times; periodic ones repeat every week (UTC weekday + time).
"""
import asyncio
import datetime as dt
import time
from collections import deque

_DAYS = {d: i for i, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))}
WEEK = 7 * 86400


def _week_sec(spec: str) -> int:
    day, _, hms = spec.partition(",")
    h, m, s = (int(x) for x in hms.strip().split(":"))
    return _DAYS[day.strip()[:3]] * 86400 + h * 3600 + m * 60 + s


def _utc(spec: str) -> float:
    return dt.datetime.strptime(spec.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()


def windows(period: dict, now: float, horizon: float = WEEK) -> list[tuple[float, float]]:
    """Absolute (start, end) UTC timestamps of a period that end after `now`, within `horizon`."""
    try:
        if period.get("event_type") == "periodic":
            s, e = _week_sec(period["start_time"]), _week_sec(period["end_time"])
            if e <= s:
                e += WEEK
            d = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
            week0 = (d - dt.timedelta(days=d.weekday(), hours=d.hour, minutes=d.minute, seconds=d.second,
                                      microseconds=d.microsecond)).timestamp()
            out = []
            for k in (-1, 0, 1):
                a, b = week0 + k * WEEK + s, week0 + k * WEEK + e
                if b > now and a < now + horizon:
                    out.append((a, b))
            return out
        a, b = _utc(period["start_time"]), _utc(period["end_time"])
        return [(a, b)] if b > now and a < now + horizon else []
    except (KeyError, ValueError):
        return []


def hmr_status(periods: list[dict], now: float | None = None, ahead: float = 6 * 3600) -> dict:
    """{'active': {leverage, until} | None, 'next': {leverage, start, end} | None} for one instrument.
    Several active periods: the strictest (lowest leverage) wins."""
    now = now or time.time()
    active, nxt = None, None
    for p in periods:
        try:
            lev = int(float(p.get("leverage") or 0))
        except ValueError:
            continue
        for a, b in windows(p, now, ahead):
            if a <= now < b:
                if active is None or lev < active["leverage"]:
                    active = {"leverage": lev, "until": int(b)}
            elif a > now and (nxt is None or a < nxt["start"]):
                nxt = {"leverage": lev, "start": int(a), "end": int(b)}
    return {"active": active, "next": nxt}


# ------------------------------------------------------------------ rate limiting
# Defaults from GET /configuration/accounts/{id}/limits (refreshed at runtime when available).
DEFAULT_LIMITS = {
    "candles": 2, "snapshot": 2, "history": 2, "instruments": 2, "limits": 2,
    "conditions": 4, "account": 4, "operations": 10,
    "POST orders": 4, "PATCH orders": 4, "DELETE orders": 4, "POST positions": 4, "DELETE positions": 4,
}
GLOBAL_LIMIT = 15  # requests / second / account


def op_key(method: str, path: str) -> str:
    p = path.split("?", 1)[0].rstrip("/")
    parts = p.split("/")
    try:
        i = parts.index("accounts") + 2  # after the account id
    except ValueError:
        return "discovery"
    rest = parts[i:] or [""]
    head = rest[0]
    if head in ("orders", "positions") and parts[2] == "trading":
        return f"{method} {head}"
    if head == "instruments" and rest[-1] == "conditions":
        return "conditions"
    if parts[2] == "history":
        return "history"
    return head


class RateLimiter:
    """Sliding 1-second windows per operation and per account, so we stay under Exness' quotas
    instead of hitting REQUEST_RATE_LIMIT (which the spec says is not auto-retryable)."""

    def __init__(self) -> None:
        self.limits = dict(DEFAULT_LIMITS)
        self.global_limit = GLOBAL_LIMIT
        self._hits: dict[str, deque] = {}
        self._lock = asyncio.Lock()

    def load(self, limits_json: dict) -> None:
        rest = (limits_json.get("limits") or {}).get("rest") or {}
        g = (rest.get("global_account_rate") or {}).get("limit")
        if g:
            self.global_limit = int(g)
        for m in rest.get("methods") or []:
            rl = m.get("rate_limit") or {}
            if rl.get("limit"):
                key = op_key(m.get("http_method", "GET"), m.get("path", ""))
                self.limits[key] = int(rl["limit"]) / max(float(rl.get("window_seconds") or 1), 0.001)

    async def acquire(self, key: str) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                wait = 0.0
                for k, lim in (("*", self.global_limit), (key, self.limits.get(key, 4))):
                    q = self._hits.setdefault(k, deque())
                    while q and now - q[0] >= 1.0:
                        q.popleft()
                    if len(q) >= max(int(lim), 1):
                        wait = max(wait, 1.0 - (now - q[0]))
                if wait <= 0:
                    self._hits["*"].append(now)
                    self._hits[key].append(now)
                    return
                await asyncio.sleep(wait + 0.01)
