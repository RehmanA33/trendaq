"""Analysis for the selected symbol: facts from code + the AI's final decision.

Flow (see docs/ict-research.md):
  overview()  candles -> every timeframe sized to the target (horizon.py) -> setups on the entry timeframe (smc.py)
              -> where price is today (context.py). Facts only, no side is chosen here.
  _ai_part()  overview + news + chart + previous decisions (memory.py) -> one AI call, step by step (prompt.py, ai.py)
  analysis()  the AI's verdict -> hard checks (news inside 30 min, R:R) -> trade plan -> today's signal (signals.py)

An AI answer is reused only while the market is unchanged (same entry candle, no news released, price within
0.3 ATR); otherwise a click runs a fresh analysis.

Everything is judged from the selected symbol's point of view: the same headline can be
positive for gold and negative for BTC.
"""
import asyncio
import logging
import time

import orjson

from .. import cache, db
from ..cache import age, cached, peek
from ..config import SERVER_UTC_OFFSET
from ..exness.manager import manager
from . import ai, horizon, memory, news, signals
from .chart import render
from .context import location
from .prompt import system_prompt
from .smc import C, atr, detect, htf_context, session_opens
from .yesterday import summary

log = logging.getLogger("trendaq.engine")
AI_TTL = 15 * 60  # upper bound; inside it an answer is reused only while the market is unchanged (_stale)
STALE_MOVE_ATR = 0.3
NEWS_BLOCK_MIN = 30  # hard: no new trade with a high-impact event this close
MIN_RR = 1.0  # hard: below this the plan is not a trade
TIMEFRAMES = ("M5", "M15", "M30", "H1", "H2", "H4", "D1", "W1")
TF_LABEL = {"M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H2": "2h", "H4": "4h", "D1": "1D", "W1": "1W"}
RATE_TTL = {"M1": 5, "M5": 10, "M15": 20, "M30": 30, "H1": 60, "H2": 90, "H4": 120, "D1": 300, "W1": 600}
LOT = 0.01
PILLAR_WEIGHT = {"technical": 1.5, "fundamental": 1.2, "symbol_news": 1.0, "market_news": 0.8, "geopolitics": 0.8}
STATUSES = ("TRADE", "PENDING", "TRAP_WATCH", "WAIT")


async def rates(aid: int, symbol: str, tf: str, count: int) -> list:
    return await cached(f"rates:{aid}:{symbol}:{tf}:{count}", RATE_TTL.get(tf, 30),
                        lambda: manager.call(aid, "h_rates", symbol, tf, count))


async def symbol_info(aid: int, symbol: str) -> dict:
    async def fetch():
        info = await manager.call(aid, "h_symbol_info", symbol)
        if not info:
            from fastapi import HTTPException

            raise HTTPException(404, f"Symbol {symbol} not found")
        return info

    return await cached(f"syminfo:{aid}:{symbol}", 300, fetch)


# ------------------------------------------------------------------ config & money

def pip_size(symbol: str, info: dict) -> float:
    """Trader's pip: gold 0.10, silver/oil 0.01, FX 0.0001 (JPY 0.01), crypto/indices 1.0."""
    p = news.profile(symbol, info.get("description", ""))
    kind, s = p["asset_class"], symbol.upper()
    if s.startswith("XAU"):
        return 0.1
    if s.startswith(("XAG", "XPT", "XPD")) or "energy" in kind:
        return 0.01
    if kind == "forex pair":
        return 0.01 if "JPY" in s[:6] else 0.0001
    if "crypto" in kind or "index" in kind:
        return 1.0
    return (info.get("point") or 0.01) * 10


def config(aid: int, symbol: str, info: dict, user_id: int | None = None, tf_override: str | None = None) -> dict:
    """The user's Analysis settings (timeframe + $ target) turned into numbers for this symbol."""
    s = db.get_settings(user_id)
    tf = tf_override if tf_override in TIMEFRAMES else (s.get("analysis_tf") if s.get("analysis_tf") in TIMEFRAMES else "M5")
    usd = float(s.get("target_usd") or 5)
    pip = pip_size(symbol, info)
    pip_value = (info.get("ppu_lot") or 0) * pip * LOT  # account currency per pip at 0.01 lot
    # The user picks the target in money ($5, $10 ...); the strategy works in pips of this symbol.
    pips = round(usd / pip_value, 1) if pip_value else 15.0
    acc = manager.accounts.get(aid)
    acc_info = (acc and acc.info) or {}
    bal = acc_info.get("balance") or 0
    money = pip_value * pips
    return {
        "tf": tf, "target_usd": usd, "target_pips": pips, "pip_size": pip, "tp_dist": pips * pip,
        "lot": LOT,  # money is always shown for 0.01 lot; the lot itself is chosen per trade in the order form
        "pip_value": round(pip_value, 4), "target_money": round(money, 2),
        "balance_pct": round(money / bal * 100, 3) if bal else None,
        "currency": acc_info.get("currency", "USD"),
        # every user runs on their own key and model: their own AI answer, never one made by someone else's
        "ai": f"{s.get('ai_model') or 'auto'}:{user_id}",
    }


# ------------------------------------------------------------------ technical overview (no AI)

async def overview(aid: int, symbol: str, user_id: int | None = None, tf_override: str | None = None) -> dict:
    info = await symbol_info(aid, symbol)
    cfg = config(aid, symbol, info, user_id=user_id, tf_override=tf_override)

    async def build():
        tf = cfg["tf"]
        entry = await rates(aid, symbol, tf, 500)
        d1 = await rates(aid, symbol, "D1", 200)
        m15 = entry if tf == "M15" else await rates(aid, symbol, "M15", 500)
        price = entry[-1][C] if entry else None

        # 1. Setups on the entry timeframe, read from that timeframe only (no side forced from a bigger one)
        res = detect(
            entry, entry, d1[-2] if len(d1) >= 2 else None, SERVER_UTC_OFFSET,
            lookback=48 if tf == "M5" else 36, htf_ctx=htf_context(entry),
            tp_dist=cfg["tp_dist"], pip_size=cfg["pip_size"], tf_label=TF_LABEL[tf],
            # only setups whose stop fits the target: a wider one would be blocked by the R:R limit anyway
            max_risk_mult=1 / MIN_RR,
        )

        # 2. Every timeframe from the entry one up, sized to the target: the AI picks which ones matter
        bars = {tf: entry, "D1": d1, "W1": _weeks(d1), "M15": m15}
        for t in horizon.ladder(tf):
            if t not in bars:
                bars[t] = await rates(aid, symbol, t, horizon.BARS.get(t, 300))
        if "H1" not in bars:  # the 3-day range counts its edge tests on 1H
            bars["H1"] = await rates(aid, symbol, "H1", horizon.BARS["H1"])
        hz = horizon.build(bars, tf, price or 0, cfg["pip_size"], cfg["tp_dist"], res.get("levels") or [], info["digits"])

        # 3. Where price is today (facts only)
        intraday = entry if tf == "M5" else m15
        ctx = location(entry, d1, intraday, SERVER_UTC_OFFSET, info["digits"], res.get("levels") or [])

        trends = [{"tf": f["tf"], "label": f["label"], "role": "entry" if f["tf"] == tf else "context",
                   "trend": f["trend"], "reason": f["trend_reason"]} for f in hz["timeframes"]]
        return {
            "symbol": symbol,
            "price": price,
            "bar_time": entry[-1][0] if entry else None,
            "yesterday": summary(d1, m15, SERVER_UTC_OFFSET),
            "horizon": hz,
            "sessions": _sessions(entry),
            "trends": trends,
            "overall": {"trend": trends[0]["trend"] if trends else "range"},
            "strategy": {**res, "bias_tf": tf},
            "stations": res.get("stations"),
            "context": ctx,
            "atr": atr(entry),
        }

    key = f"overview:{aid}:{symbol}:{cfg['tf']}:{cfg['tp_dist']}"
    # the cached market part is shared; config (model etc.) is always this user's own
    return {**await cached(key, 20, build), "config": cfg}


def _weeks(d1: list) -> list:
    """Daily candles joined into weekly ones (Monday start), so the weekly picture needs no extra request."""
    out: dict[str, list] = {}
    for b in d1:
        k = time.strftime("%G-%V", time.gmtime(b[0]))
        if k not in out:
            out[k] = list(b[:6])
        else:
            w = out[k]
            w[2], w[3], w[4] = max(w[2], b[2]), min(w[3], b[3]), b[4]
    return list(out.values())


def _sessions(entry: list) -> dict | None:
    """London / New York open (summer and winter time) and the move since the New York open, in code so the AI
    knows whether the session's volume move already came."""
    if not entry:
        return None
    now = entry[-1][0] - SERVER_UTC_OFFSET * 3600
    opens = session_opens(now)
    out = {}
    for name, t in opens.items():
        mins = (t - now) / 60
        out[f"{name}_open"] = ("in " + news._span(mins)) if mins > 0 else (news._span(-mins) + " ago")
    since = [b for b in entry if b[0] - SERVER_UTC_OFFSET * 3600 >= opens["new_york"]]
    a = atr(entry) or 0
    if since and a:
        move = since[-1][C] - since[0][1]
        hi, lo = max(b[2] for b in since), min(b[3] for b in since)
        out["since_new_york_open"] = {"move": round(move, 5), "move_atr": round(move / a, 1),
                                      "range_atr": round((hi - lo) / a, 1), "high": hi, "low": lo}
    return out


# ------------------------------------------------------------------ AI

def _compact(ov: dict) -> dict:
    """The technical picture the AI gets."""
    st, cfg, hz = ov["strategy"], ov["config"], ov.get("horizon") or {}
    return {
        "price": ov["price"],
        "entry_timeframe": TF_LABEL[cfg["tf"]],
        "target": f"{cfg['target_pips']:g} pips (= {cfg['tp_dist']:g} price, ${cfg['target_usd']:g} @ 0.01 lot)",
        "atr": ov["atr"],
        "timeframes": hz.get("timeframes"),
        "levels": (hz.get("levels") or [])[:20],
        "path": hz.get("path"),
        "recent_range": hz.get("recent_range"),
        "setups": st.get("setups"),
        "killzone_now": st.get("killzone"),
        "sessions": ov.get("sessions"),
        "location": {k: v for k, v in ov["context"].items() if k != "atr"},
        "sl_options": _sl_options(ov),
        "yesterday_candle": ov["yesterday"],
    }


def _structure_sl(ctx: dict, side: str, entry: float, a: float) -> float:
    """Behind the nearest support (buy) / resistance (sell) that is a bit away from entry, else 1.5 ATR."""
    sign = 1 if side == "buy" else -1
    levels = ctx["supports"] if side == "buy" else ctx["resistances"]
    beyond = [p for p in levels if (entry - p) * sign > 0.3 * a]
    return (beyond[0] - sign * 0.3 * a) if beyond else entry - sign * 1.5 * a


def _sl_options(ov: dict) -> dict:
    """Stop-loss candidates the code computes for each side; the AI picks from (or near) these."""
    price, a = ov["price"], ov["atr"] or ov["price"] * 0.002
    setups = ov["strategy"].get("setups") or {}
    out = {}
    for side, sign in (("buy", 1), ("sell", -1)):
        opts = {"structure": round(_structure_sl(ov["context"], side, price, a), 5),
                "atr_1_5": round(price - sign * 1.5 * a, 5)}
        if setups.get(side):
            opts["setup_sweep"] = setups[side]["sl"]
        out[side] = opts
    return out


def _ai_key(symbol: str, cfg: dict) -> str:
    return f"ai:{symbol}:{cfg['tf']}:{cfg['target_usd']:g}:{cfg.get('ai', 'auto:shared')}"


def _ids(prefix: str, items: list[dict]) -> list[dict]:
    return [{"id": f"{prefix}{i + 1}", **n} for i, n in enumerate(items)]


def _headline(n: dict) -> str:
    """'S1: title (source, 3h 10m ago)': the age comes from code so the AI can tell old news from fresh."""
    when = news.age(n.get("time", ""))
    return f"{n['id']}: {n['title']} ({n['source']}{', ' + when if when else ''})"


def _open_positions(snap: dict, symbol: str) -> list[dict]:
    keys = ("ticket", "side", "volume", "price_open", "price_current", "sl", "tp", "profit")
    return [{k: p[k] for k in keys} for p in snap.get("positions", []) if p["symbol"] == symbol]


async def _ai_part(aid: int, symbol: str, ov: dict, refresh: bool, user_id: int | None = None) -> dict:
    info = await symbol_info(aid, symbol)
    prof = news.profile(symbol, info.get("description", ""))
    cfg = ov["config"]

    async def build():
        sym_news, mkt, geo, cal, macro = await asyncio.gather(
            news.google_news(prof["query"]), news.market_news(), news.geopolitics(), news.calendar(prof["currencies"]),
            news.macro(),
        )
        sym_news, mkt, geo = _ids("S", sym_news[:15]), _ids("M", mkt[:15]), _ids("G", geo[:10])
        cal = {**cal, "upcoming": _ids("E", cal["upcoming"][:10])}
        try:
            positions = _open_positions(await manager.call(aid, "h_snapshot", symbol), symbol)
        except Exception:  # noqa: BLE001
            positions = []
        images = []
        try:  # chart: entry timeframe on top, below the smallest bigger timeframe on which the target is ~1 ATR
            entry = await rates(aid, symbol, cfg["tf"], 500)
            big_tf = horizon.chart_tf(ov["horizon"], cfg["tf"]) if ov.get("horizon") else None
            big = (_weeks(await rates(aid, symbol, "D1", 200)) if big_tf == "W1"
                   else await rates(aid, symbol, big_tf, horizon.BARS.get(big_tf, 300))) if big_tf else []
            images.append(await asyncio.to_thread(
                render, symbol, entry, TF_LABEL[cfg["tf"]], big, horizon.LABEL[big_tf] if big else None,
                ov["context"], info["digits"],
            ))
        except Exception as e:  # noqa: BLE001
            log.warning("chart render failed: %s", e)
        payload = {
            "selected_symbol": prof,
            "time_utc": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
            "chart_image": "attached (entry timeframe on top, a bigger timeframe below)" if images else "not available",
            "open_positions": positions,
            "technical": _compact(ov),
            "previous_decisions": memory.load(symbol, cfg["tf"]),
            "symbol_news": [_headline(n) for n in sym_news],
            "market_news": [_headline(n) for n in mkt],
            "geopolitics_news": [_headline(n) for n in geo],
            "economic_calendar": cal,
            "macro": macro,
        }
        # low temperature: the same data should give the same decision
        out = await ai.generate(system_prompt(cfg, TF_LABEL[cfg["tf"]]), orjson.dumps(payload).decode(),
                                temperature=0.15, images=images, user_id=user_id)
        if not isinstance(out, dict) or not isinstance(out.get("verdict"), dict) or "pillars" not in out:
            raise ai.AIError("Could not read the AI answer. Refresh again")
        out["calendar"] = cal
        out["headlines"] = {n["id"]: {"title": n["title"], "source": n["source"]} for n in sym_news + mkt + geo}
        out["score"] = _score(out["pillars"])
        out["generated_at"] = int(time.time())
        # the market this answer was made for: reused only while it is unchanged (_stale)
        out["basis"] = {"bar_time": ov.get("bar_time"), "price": ov["price"], "atr": ov["atr"]}
        try:
            memory.save(symbol, cfg["tf"], out)
        except Exception as e:  # noqa: BLE001
            log.warning("ai memory save failed: %s", e)
        return out

    return await cached(_ai_key(symbol, cfg), AI_TTL, build, refresh=refresh)


def _score(pillars: dict) -> dict:
    """AI Score 1-10 from the five pillar scores, with each pillar's contribution."""
    total_w = sum(PILLAR_WEIGHT.values())
    parts, acc = [], 0.0
    for k, w in PILLAR_WEIGHT.items():
        try:
            s = max(-2.0, min(2.0, float((pillars.get(k) or {}).get("score", 0))))
        except (TypeError, ValueError):
            s = 0.0
        contrib = s / 2 * w / total_w  # share of the -1..+1 range
        acc += contrib
        parts.append({"pillar": k, "score": s, "contribution": round(contrib * 4.5, 2)})
    return {"value": max(1, min(10, round(5.5 + 4.5 * acc, 1))), "parts": parts}


# ------------------------------------------------------------------ verdict -> trade plan

def _num(x) -> float | None:
    try:
        v = float(x)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def _pending_label(side: str, entry: float, price: float) -> str:
    """Same rule the order code uses: away from price, the cheap side is a LIMIT and the other side a STOP."""
    if side == "buy":
        return "BUY LIMIT" if entry <= price else "BUY STOP"
    return "SELL LIMIT" if entry >= price else "SELL STOP"


def _levels(ov: dict, v: dict, info: dict) -> dict:
    """Trade plan for the AI's BUY / SELL.
    Entry: now (TRADE) or the AI's zone price (PENDING).
    TP: the AI's liquidity target when it is on the right side and sane, otherwise the user's $ target.
    SL: the AI's choice when it is on the right side and sane, otherwise the strategy's structural stop."""
    side = v["action"].lower()
    sign = 1 if side == "buy" else -1
    cfg, ctx = ov["config"], ov["context"]
    setup = (ov["strategy"].get("setups") or {}).get(side)  # this side's own setup, not the overall best
    price, d = ov["price"], info["digits"]
    a = ov["atr"] or price * 0.002
    pending = v["status"] == "PENDING"

    entry = price
    if pending:
        ai_entry = _num(v.get("entry"))
        if ai_entry is not None and abs(ai_entry - price) <= 10 * max(cfg["tp_dist"], a):
            entry = ai_entry
        elif setup:
            entry = setup["entry"]
        else:
            entry = ctx[side]["zone"][1 if side == "buy" else 0]
    tp, tp_source, tp_note = entry + sign * cfg["tp_dist"], "target", None
    ai_tp = _num(v.get("tp"))
    if ai_tp is not None:
        if 0.5 * a <= (ai_tp - entry) * sign <= 10 * max(cfg["tp_dist"], a):
            tp, tp_source = ai_tp, "ai"
            if abs(tp - entry) < cfg["tp_dist"]:
                tp_note = "The AI's TP is smaller than your target: the next liquidity is closer"
        else:
            tp_note = "The AI's TP was on the wrong side, too close or too far; your target was used"

    sl = setup["sl"] if setup and (entry - setup["sl"]) * sign >= 0.5 * a else _structure_sl(ctx, side, entry, a)
    if abs(entry - sl) > 3 * cfg["tp_dist"]:  # keep the fallback stop sane for the target
        sl = entry - sign * 1.5 * a
    sl_source, sl_note = "strategy", None
    ai_sl = _num(v.get("sl"))
    if ai_sl is not None:
        if 0.5 * a <= (entry - ai_sl) * sign <= 5 * max(cfg["tp_dist"], a):
            sl, sl_source = ai_sl, "ai"
        else:
            sl_note = "The AI's SL was on the wrong side, too close or too far; the strategy SL was used"

    per_price = (info.get("ppu_lot") or 0) * cfg["lot"]
    pip = cfg["pip_size"]
    return {
        "is_limit": pending,
        "limit_type": _pending_label(side, entry, price) if pending else None,
        "entry": round(entry, d),
        "sl": round(sl, d),
        "tp": round(tp, d),
        "tp_pips": round(abs(tp - entry) / pip, 1),
        "sl_pips": round(abs(entry - sl) / pip, 1),
        "rr": round(abs(tp - entry) / abs(entry - sl), 2) if entry != sl else None,
        "tp_usd": round(abs(tp - entry) * per_price, 2) if per_price else None,
        "sl_usd": round(abs(entry - sl) * per_price, 2) if per_price else None,
        "lot": cfg["lot"],
        "sl_source": sl_source,
        "sl_note": sl_note,
        "tp_source": tp_source,
        "tp_note": tp_note,
        "sl_bigger_than_tp": abs(entry - sl) > abs(tp - entry),
    }


def _news_soon(res: dict, now: float) -> dict | None:
    """The nearest high-impact event that is still to come within NEWS_BLOCK_MIN minutes."""
    soon = [e for e in (res.get("calendar") or {}).get("upcoming", [])
            if e.get("impact") == "High" and 0 <= (e.get("time") or 0) - now <= NEWS_BLOCK_MIN * 60]
    return min(soon, key=lambda e: e["time"]) if soon else None


LIMIT_MIN_RR = 1.5  # the separate limit box only shows strong levels


def _majority(res: dict) -> int:
    """+1 / -1 when the weighted pillar scores lean bullish / bearish, 0 when mixed."""
    total = 0.0
    for k, w in PILLAR_WEIGHT.items():
        try:
            total += w * float(((res.get("pillars") or {}).get(k) or {}).get("score") or 0)
        except (TypeError, ValueError):
            pass
    return 1 if total > 0.5 else -1 if total < -0.5 else 0


def _limit_plan(ov: dict, res: dict, info: dict) -> dict | None:
    """The AI's separate limit order at a strong level, kept only when it is on the majority side (never against
    most points), on the right side of price, with SL / TP the right way round and R:R >= LIMIT_MIN_RR."""
    lp = res.get("limit_plan")
    if not isinstance(lp, dict):
        return None
    side = str(lp.get("side") or "").upper()
    sign = {"BUY": 1, "SELL": -1}.get(side, 0)
    if not sign or sign != _majority(res):
        return None
    entry, sl, tp = _num(lp.get("entry")), _num(lp.get("sl")), _num(lp.get("tp"))
    price, cfg = ov["price"], ov["config"]
    a = ov["atr"] or price * 0.002
    if None in (entry, sl, tp) or (price - entry) * sign <= 0 or abs(entry - price) > 10 * max(cfg["tp_dist"], a):
        return None  # a BUY limit sits below price, a SELL limit above it, and not miles away
    risk, reward = (entry - sl) * sign, (tp - entry) * sign
    if risk < 0.5 * a or reward <= 0 or reward / risk < LIMIT_MIN_RR:
        return None
    per_price = (info.get("ppu_lot") or 0) * cfg["lot"]
    d = info["digits"]
    return {"side": side, "limit_type": f"{side} LIMIT", "entry": round(entry, d), "sl": round(sl, d), "tp": round(tp, d),
            "rr": round(reward / risk, 2), "lot": cfg["lot"],
            "tp_usd": round(reward * per_price, 2) if per_price else None,
            "sl_usd": round(risk * per_price, 2) if per_price else None,
            "reason": str(lp.get("reason") or "")[:300]}


def _block(v: dict, kind: str, note: str) -> None:
    """A hard limit turns the AI's trade into WAIT; what the AI wanted stays visible."""
    v["blocked"] = {"kind": kind, "note": note, "action": v["action"], "status": v["status"]}
    v.update(action="WAIT", status="WAIT", levels=None,
             wait_for=note + (f" · {v['wait_for']}" if v.get("wait_for") else ""))


def _decide(ov: dict, res: dict, info: dict, now: float | None = None) -> dict:
    """The AI's verdict, normalised, then the hard limits (the only rules the code enforces):
    no new trade with high-impact news inside NEWS_BLOCK_MIN minutes, a pending order only on a real setup of
    that side (IDM taken), SL / TP on the right side, R:R >= MIN_RR.
    After the news the AI is free again: trading the reaction is its call."""
    now = now or time.time()
    v = dict(res["verdict"])
    action = str(v.get("action") or "").upper()
    status = str(v.get("status") or "").upper()
    if action not in ("BUY", "SELL") or status in ("TRAP_WATCH", "WAIT"):
        action = "WAIT"
    if status not in STATUSES or (action == "WAIT") != (status in ("TRAP_WATCH", "WAIT")):
        status = "WAIT" if action == "WAIT" else "TRADE"
    v.update(action=action, status=status, trigger=_num(v.get("trigger")), blocked=None)
    if action != "WAIT" and v.get("entry_quality") not in ("good", "wait", "bad"):
        v["entry_quality"] = "wait"
    v["levels"] = _levels(ov, v, info) if action != "WAIT" else None
    if action == "WAIT":
        return v
    ev = _news_soon(res, now)
    setup = (ov["strategy"].get("setups") or {}).get(action.lower())
    if ev:
        mins = max(0, int((ev["time"] - now) / 60))
        _block(v, "news", f"High-impact news in {mins}m ({ev['currency']} {ev['title']}): no new entry before the release, "
                          "trade the reaction after it")
    elif status == "PENDING" and (not setup or setup.get("state") == "trap_watch"):
        # a limit / stop order only on a real setup of that side (sweep -> CHoCH/BOS -> displacement -> FVG/OB)
        _block(v, "setup", "No valid setup (sweep, CHoCH, displacement, FVG/OB) for a limit order")
    elif (v["levels"]["rr"] or 0) < MIN_RR:
        _block(v, "rr", f"R:R 1:{v['levels']['rr']}: risk bigger than reward, wait for a better entry")
    return v


def _stale(res: dict | None, ov: dict, now: float | None = None) -> str | None:
    """Why a saved AI answer no longer fits the market (None = still the same market)."""
    if not res:
        return None
    b = res.get("basis")
    if not b:
        return "Old analysis"
    now = now or time.time()
    gen = res.get("generated_at") or 0
    released = [e for e in (res.get("calendar") or {}).get("upcoming", []) if gen < (e.get("time") or 0) <= now]
    if released:
        return f"News released: {released[0]['title']}"
    if ov.get("bar_time") and b.get("bar_time") != ov["bar_time"]:
        return f"New {TF_LABEL[ov['config']['tf']]} candle closed"
    a = b.get("atr") or ov.get("atr") or 0
    if a and ov.get("price") is not None and abs(ov["price"] - b["price"]) > STALE_MOVE_ATR * a:
        return "Price moved"
    return None


# Keyed by the full AI cache key (symbol + timeframe + target), never by symbol alone:
# a 5m answer must not be shown to someone whose settings say 15m.
_last_good_ai: dict[str, dict] = {}


async def _fallback_good(key: str) -> dict | None:
    if key in _last_good_ai:
        return _last_good_ai[key]
    return await cache.get_last_good(key)


async def analysis(
    aid: int,
    symbol: str,
    refresh: bool = False,
    run: bool = True,
    user_id: int | None = None,
    tf_override: str | None = None,
) -> dict:
    ov = await overview(aid, symbol, user_id=user_id, tf_override=tf_override)
    info = await symbol_info(aid, symbol)
    cfg = ov["config"]
    skey = signals.key(symbol, cfg)
    try:  # today's signal: move it forward with the candles that closed since it was given
        signals.validate(skey, await rates(aid, symbol, cfg["tf"], 500))
    except Exception as e:  # noqa: BLE001
        log.warning("signal validate failed for %s: %s", symbol, e)
    out = {**ov, "ai": None, "ai_error": None, "ai_configured": ai.configured(user_id), "today_signal": signals.latest(skey)}
    if not out["ai_configured"]:
        out["ai_error"] = "No AI key: add your Groq or OpenRouter key in Settings."
        return out
    key = _ai_key(symbol, cfg)
    hit = peek(key)
    if refresh and hit is not None and _stale(hit, ov) is None:
        refresh = False  # nothing changed since the last answer (same candle, no news, price still there)
    if not run and not refresh and hit is None:
        res = await _fallback_good(key)
        if not res:
            return out
    else:
        try:
            res = await _ai_part(aid, symbol, ov, refresh, user_id)
            _last_good_ai[key] = res
        except Exception as e:  # noqa: BLE001
            # free-tier limit or a busy model: keep showing the previous good answer
            res = await _fallback_good(key)
            if not res:
                out["ai_error"] = str(e)
                return out
            log.warning("AI analysis failed (%s), keeping the previous answer for %s", e, symbol)

    verdict = _decide(ov, res, info)
    res = {**res, "limit_plan": _limit_plan(ov, res, info)}
    if verdict["levels"]:
        try:  # log it as today's signal; an unchanged pending idea keeps its stored levels (no jumping limit price)
            verdict["levels"] = signals.record(
                skey, symbol, verdict["action"].lower(), verdict["levels"],
                res.get("memory_summary") or verdict.get("reason") or "", ov["atr"], res.get("generated_at") or 0)
            out["today_signal"] = signals.latest(skey)
        except Exception as e:  # noqa: BLE001
            log.warning("signal record failed for %s: %s", symbol, e)
    # an answer shown without a click (panel open, fallback) may be older than the market: say so
    out["ai"] = {**res, "verdict": verdict, "age": int(age(key, AI_TTL) or (time.time() - (res.get("generated_at") or time.time()))),
                 "stale": _stale(res, ov), "usage": res.get("_usage")}
    return out


async def ask(aid: int, symbol: str, question: str, user_id: int | None = None) -> str:
    # Same data the user sees in the panel: run=False only reads the saved analysis (cache or
    # last-good fallback) for this user's timeframe + target, it never starts a new AI analysis.
    full = await analysis(aid, symbol, run=False, user_id=user_id)
    ctx: dict = {"technical": _compact(full)}
    hit = full.get("ai")
    if hit:
        ctx["analysis"] = {
            k: hit[k]
            for k in ("verdict", "score", "chart_read", "pillars", "headlines", "outlook", "calendar",
                      "yesterday", "strategy_review", "positions_advice")
            if k in hit
        }
    try:
        ctx["open_positions"] = _open_positions(await manager.call(aid, "h_snapshot", symbol), symbol)
    except Exception:  # noqa: BLE001
        pass
    system = (
        f"You are a trading analyst. Selected symbol: {symbol}. Answer only from this symbol's point of view. "
        "Use only the given data and reply in English, short and clear (max 6 sentences). "
        "Never promise guaranteed profit."
    )
    return await ai.generate(system, f"Data: {orjson.dumps(ctx).decode()}\n\nQuestion: {question}", json_out=False, temperature=0.4,
                             user_id=user_id)
