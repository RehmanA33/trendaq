"""Auto analysis: every user switches their own on / off in Settings, and it runs on THEIR OpenRouter key.

Every few minutes each user who switched it on gets their watchlist analysed with their own timeframe, target,
model, and the fresh answer is pushed to their open terminals, so clicking a watchlist symbol opens
instantly. A user's free daily limit or missing key only stops that user's round.
"""
import asyncio
import logging
import time

from .. import db
from ..config import AI_WORKER_MINUTES
from ..exness.manager import manager
from . import ai, engine

log = logging.getLogger("trendaq.ai.worker")

DEFAULT_WATCHLIST = ["XAUUSD", "BTCUSD", "EURUSD", "XAGUSD", "USOIL", "US30"]
INTERVAL_SECONDS = (AI_WORKER_MINUTES or 5) * 60
CLOSE_DELAY_SECONDS = 5
SYMBOL_PAUSE_SECONDS = 4.0  # polite pacing (free models allow ~20 requests/minute)
LIMIT_NOTE = "Today's free AI limit is used up; resumes after 00:00 UTC"


def next_round_in(now: float) -> float:
    """Seconds to the next candle close (a multiple of the interval) plus a short wait for the broker's new bar."""
    return INTERVAL_SECONDS - (now % INTERVAL_SECONDS) + CLOSE_DELAY_SECONDS


def watchlist(user_id: int) -> list[str]:
    wl = db.get_settings(user_id).get("watchlist") or DEFAULT_WATCHLIST
    return list(dict.fromkeys(s.strip().upper() for s in wl if isinstance(s, str) and s.strip())) if isinstance(wl, list) else []


def auto_users() -> list[int]:
    """Users who switched their auto analysis on."""
    out = []
    for u in db.query("SELECT id FROM users"):
        if db.get_settings(u["id"]).get("ai_auto"):
            out.append(u["id"])
    return out


class AIWorker:
    """One loop for everyone; the on/off choice is each user's `ai_auto` setting (kept in the DB)."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self.state: dict[int, dict] = {}  # user_id -> {last_cycle, last_done, last_note}

    def status(self, user_id: int) -> dict:
        st = self.state.get(user_id, {})
        return {"running": bool(db.get_settings(user_id).get("ai_auto")), "interval_min": INTERVAL_SECONDS / 60,
                "symbols": len(watchlist(user_id)), "last_cycle": st.get("last_cycle"),
                "last_done": st.get("last_done", 0), "last_note": st.get("last_note")}

    def enable(self, user_id: int, on: bool) -> dict:
        """This user's Start / End button."""
        db.set_settings(user_id, {"ai_auto": on})
        if on:
            self.state.pop(user_id, None)
            asyncio.create_task(self._user_round(user_id))  # first round right away, then with the loop
        return self.status(user_id)

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())

    def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    async def _run_loop(self) -> None:
        await asyncio.sleep(10)  # let accounts connect after a boot
        while True:
            # a round starts just after each candle close (:00, :05, :10 ...), so the answer is made on the newest
            # candle; a drifting timer made it one candle old ("Analysis outdated") most of the time
            await asyncio.sleep(next_round_in(time.time()))
            try:
                for uid in auto_users():
                    await self._user_round(uid)
            except asyncio.CancelledError:
                break
            except Exception as e:  # noqa: BLE001
                log.warning("AI worker cycle error: %s", e)

    async def _user_round(self, uid: int) -> None:
        st = self.state.setdefault(uid, {})
        st.update(last_cycle=int(time.time()), last_done=0, last_note=None)
        if not ai.configured(uid):
            st["last_note"] = "Add your Groq or OpenRouter key in Settings first"
            return
        if ai.daily_limit_hit(uid):
            st["last_note"] = LIMIT_NOTE
            return
        # market data through this user's own connected account (else any connected one: prices are the same)
        accs = [a for a in manager.accounts.values() if a.status == "connected" and a.term]
        acc = next((a for a in accs if a.user_id == uid), None) or (accs[0] if accs else None)
        if acc is None:
            st["last_note"] = "No Exness account connected"
            return
        for sym in watchlist(uid):
            if not db.get_settings(uid).get("ai_auto"):
                break  # switched off in the middle of a round
            if ai.daily_limit_hit(uid):
                st["last_note"] = LIMIT_NOTE
                break
            try:
                data = await engine.analysis(acc.id, sym, refresh=True, run=True, user_id=uid)
                if data and data.get("ai"):
                    await manager.broadcast_ai(sym, data, uid)
                    st["last_done"] += 1
                elif data and data.get("ai_error"):
                    st["last_note"] = data["ai_error"]
            except Exception as e:  # noqa: BLE001
                log.warning("auto analysis failed for user %s %s: %s", uid, sym, e)
            await asyncio.sleep(SYMBOL_PAUSE_SECONDS)


worker = AIWorker()
