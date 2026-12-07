"""Short AI summaries kept in the DB, so the next analysis knows what it decided before."""
import time

from .. import db

KEEP = 3  # summaries given back to the AI
MAX_AGE = 24 * 3600


def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load(symbol: str, tf: str) -> list[dict]:
    now = int(time.time())
    rows = db.query(
        "SELECT ts, action, status, entry, sl, summary FROM ai_memory WHERE symbol = ? AND tf = ? AND ts > ? "
        "ORDER BY ts DESC LIMIT ?", (symbol, tf, now - MAX_AGE, KEEP))
    return [{"minutes_ago": (now - r["ts"]) // 60, "action": r["action"], "status": r["status"],
             "entry": r["entry"], "sl": r["sl"], "summary": r["summary"]} for r in rows]


def save(symbol: str, tf: str, answer: dict) -> None:
    v = answer.get("verdict") or {}
    summary = str(answer.get("memory_summary") or v.get("reason") or "").strip()[:400]
    if not summary:
        return
    now = int(time.time())
    db.execute("INSERT INTO ai_memory(symbol, tf, ts, action, status, entry, sl, summary) VALUES(?,?,?,?,?,?,?,?)",
               (symbol, tf, now, v.get("action"), v.get("status"), _num(v.get("entry")), _num(v.get("sl")), summary))
    db.execute("DELETE FROM ai_memory WHERE ts < ?", (now - 7 * 86400,))
