"""Facts per timeframe for the AI, sized to the user's target. No rules: the AI decides which timeframe matters.

The same 50 pips is a big move on 5m and a small one on Daily, so every timeframe gets its ATR in pips and
`target_x_atr` (the target as a multiple of that ATR). With that the AI picks the timeframes for trend, range /
levels and entry itself: 5m + 50 pips needs other timeframes than 5m + 500 pips.

- timeframes: entry TF and the bigger ones, each with trend, dealing range (50%), last break, nearest FVGs / swings,
  the last big leg (how far it went, how much came back, its 50%) and the size of the last 3 candles (calm or not)
- levels: named liquidity (PDH/PDL, previous week high/low, Asia, swings, equal highs/lows) with distance in pips
- path: what lies between price and the target, for a BUY and for a SELL
- recent_range: the last 3 days' range, how often its edges were tested (consolidation or not is the AI's call)
"""
from __future__ import annotations

from .smc import C, H, L, O, T, atr, fvgs, pivots, structure, trend_of

ORDER = ["M5", "M15", "M30", "H1", "H2", "H4", "D1", "W1"]
LABEL = {"M5": "5m", "M15": "15m", "M30": "30m", "H1": "1H", "H2": "2H", "H4": "4H", "D1": "Daily", "W1": "Weekly"}
CONTEXT = ("M15", "H1", "H4", "D1", "W1")  # bigger timeframes looked at above the entry timeframe
BARS = {"M15": 500, "H1": 300, "H4": 300}


def ladder(entry_tf: str) -> list[str]:
    """Entry timeframe and every bigger context timeframe."""
    i = ORDER.index(entry_tf) if entry_tf in ORDER else 1
    return [entry_tf] + [t for t in CONTEXT if ORDER.index(t) > i]


def _p(x: float, pip: float) -> float:
    return round(x / pip, 1) if pip else round(x, 2)


def _zone(z, price: float, pip: float, d: int) -> dict:
    return {"top": round(z.top, d), "bottom": round(z.bottom, d),
            "distance_pips": _p((z.bottom - price) if z.bottom > price else (z.top - price), pip)}


def last_leg(c: list, price: float, pip: float, a: float, digits: int = 5, window: int = 60) -> dict | None:
    """The biggest move of the last `window` candles (lowest low to highest high, in the order they came) and how
    much of it price has given back. A news spike against the bigger trend shows here as a leg with its 50% (eq)."""
    w = c[-window:]
    if len(w) < 10:
        return None
    hi_i = max(range(len(w)), key=lambda i: w[i][H])
    lo_i = min(range(len(w)), key=lambda i: w[i][L])
    hi, lo = w[hi_i][H], w[lo_i][L]
    size = hi - lo
    if size <= 0:
        return None
    up = lo_i < hi_i
    end_i = hi_i if up else lo_i
    eq = (hi + lo) / 2
    return {"direction": "up" if up else "down", "from": round(lo if up else hi, digits), "to": round(hi if up else lo, digits),
            "size_pips": _p(size, pip), "size_x_atr": round(size / a, 1) if a else None,
            "candles": abs(hi_i - lo_i), "ended_candles_ago": len(w) - 1 - end_i,
            "retraced_pct": round(((hi - price) if up else (price - lo)) / size * 100, 1),
            "eq": round(eq, digits), "eq_distance_pips": _p(eq - price, pip)}


def tf_facts(c: list, tf: str, price: float, pip: float, tp_dist: float, digits: int = 5) -> dict | None:
    if len(c) < 30:
        return None
    a = atr(c) or 0.0
    k = 2 if tf in ("D1", "W1") else 3
    tr = trend_of(c, k)
    out = {"tf": tf, "label": LABEL.get(tf, tf), "atr_pips": _p(a, pip),
           "target_x_atr": round(tp_dist / a, 2) if a else None,
           "trend": tr["trend"], "trend_reason": tr["reason"]}

    # dealing range: latest swing high / low, stretched to any price since (so price is always inside it)
    piv = pivots(c, k)
    hs = [p for p in piv if p.kind == "H"]
    ls = [p for p in piv if p.kind == "L"]
    if hs and ls:
        start = min(hs[-1].idx, ls[-1].idx)
        hi = max(hs[-1].price, max(b[H] for b in c[start:]))
        lo = min(ls[-1].price, min(b[L] for b in c[start:]))
        if hi > lo:
            pos = (price - lo) / (hi - lo) * 100
            out["range"] = {"high": round(hi, digits), "low": round(lo, digits), "eq": round((hi + lo) / 2, digits),
                            "size_pips": _p(hi - lo, pip), "price_position_pct": round(pos, 1),
                            "zone": "premium" if pos > 50 else "discount"}

    s = structure(c, k)
    if s.events:
        e = s.events[-1]
        body = abs(c[e.idx][C] - c[e.idx][O])
        out["last_break"] = {"kind": e.kind, "direction": "up" if e.dir == 1 else "down", "level": round(e.level, digits),
                             "candles_ago": len(c) - 1 - e.idx, "displacement": bool(a and body >= 0.8 * a)}

    gaps = [z for z in fvgs(c, start=max(2, len(c) - 80), min_size=0.2 * a) if not z.mitigated]
    up = [z for z in gaps if z.bottom > price]
    dn = [z for z in gaps if z.top < price]
    if up:
        z = min(up, key=lambda z: z.bottom)
        out["fvg_above"] = {"type": "bullish" if z.dir == 1 else "bearish", **_zone(z, price, pip, digits)}
    if dn:
        z = max(dn, key=lambda z: z.top)
        out["fvg_below"] = {"type": "bullish" if z.dir == 1 else "bearish", **_zone(z, price, pip, digits)}
    leg = last_leg(c, price, pip, a, digits)
    if leg:
        out["last_leg"] = leg
    if a:
        out["last_3_candles_x_atr"] = round(sum(b[H] - b[L] for b in c[-3:]) / 3 / a, 2)

    above = [p for p in hs if p.price > price]
    below = [p for p in ls if p.price < price]
    if above:
        p = min(above, key=lambda p: p.price)
        out["swing_high_above"] = {"price": round(p.price, digits), "distance_pips": _p(p.price - price, pip)}
    if below:
        p = max(below, key=lambda p: p.price)
        out["swing_low_below"] = {"price": round(p.price, digits), "distance_pips": _p(p.price - price, pip)}
    return out


def levels(named: list[dict], weeks: list, price: float, pip: float, tp_dist: float, digits: int = 5) -> list[dict]:
    """Named liquidity with distance and whether it sits inside the target for a BUY / SELL."""
    items = list(named)
    if len(weeks) >= 2:
        items += [{"name": "Previous week high", "price": weeks[-2][H]}, {"name": "Previous week low", "price": weeks[-2][L]}]
    out, seen = [], set()
    for lv in items:
        key = (lv["name"], round(lv["price"], digits))
        if key in seen:
            continue
        seen.add(key)
        d = lv["price"] - price
        out.append({"name": lv["name"], "price": round(lv["price"], digits), "distance_pips": _p(d, pip),
                    "in_buy_target": 0 < d <= tp_dist, "in_sell_target": -tp_dist <= d < 0})
    return sorted(out, key=lambda x: abs(x["distance_pips"]))


def path(tfs: list[dict], lvls: list[dict], tp_dist: float, pip: float) -> dict:
    """Everything between price and the target: for a BUY above price, for a SELL below."""
    lim = _p(tp_dist, pip)
    buy, sell = [], []
    for lv in lvls:
        if lv["in_buy_target"]:
            buy.append(f"{lv['name']} {lv['price']} (+{lv['distance_pips']:g} pips)")
        if lv["in_sell_target"]:
            sell.append(f"{lv['name']} {lv['price']} ({lv['distance_pips']:g} pips)")
    for f in tfs:
        for key, side, name in (("fvg_above", buy, "FVG"), ("swing_high_above", buy, "swing high"),
                                ("fvg_below", sell, "FVG"), ("swing_low_below", sell, "swing low")):
            z = f.get(key)
            if z and abs(z["distance_pips"]) <= lim:
                where = f"{z['bottom']}-{z['top']}" if "top" in z else z["price"]
                side.append(f"{f['label']} {name} {where} ({z['distance_pips']:+g} pips)")
    # a named level and a timeframe's swing are often the same price: list it once
    return {"buy": _once(buy), "sell": _once(sell)}


def _once(items: list[str]) -> list[str]:
    seen, out = set(), []
    for x in items:
        if x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def recent_range(d1: list, h1: list, price: float, pip: float, days: int = 3) -> dict | None:
    """The last `days` days + today: size against the average day, where price is, how often each edge was tested."""
    if len(d1) < days + 3:
        return None
    win = d1[-(days + 1):]
    hi, lo = max(b[H] for b in win), min(b[L] for b in win)
    rng = hi - lo
    if rng <= 0:
        return None
    done = d1[-15:-1]
    adr = sum(b[H] - b[L] for b in done) / len(done)
    since = win[0][T]
    hb = [b for b in h1 if b[T] >= since]
    piv = pivots(hb, 2) if len(hb) >= 10 else []
    edge = 0.15 * rng
    return {"days": days, "high": hi, "low": lo, "size_pips": _p(rng, pip), "size_x_avg_day": round(rng / adr, 2) if adr else None,
            "price_position_pct": round((price - lo) / rng * 100, 1),
            "high_tests": sum(1 for p in piv if p.kind == "H" and p.price >= hi - edge),
            "low_tests": sum(1 for p in piv if p.kind == "L" and p.price <= lo + edge)}


def build(bars: dict, entry_tf: str, price: float, pip: float, tp_dist: float, named: list[dict], digits: int = 5) -> dict:
    """bars: {tf: candles} for ladder(entry_tf), plus "D1" and "W1"."""
    tfs = [f for t in ladder(entry_tf) if (f := tf_facts(bars.get(t) or [], t, price, pip, tp_dist, digits))]
    lv = levels(named, bars.get("W1") or [], price, pip, tp_dist, digits)
    return {"timeframes": tfs, "levels": lv, "path": path(tfs, lv, tp_dist, pip),
            "recent_range": recent_range(bars.get("D1") or [], bars.get("H1") or [], price, pip)}


def chart_tf(hz: dict, entry_tf: str) -> str | None:
    """Second chart panel: the smallest bigger timeframe on which the target is at most one ATR."""
    ctx = [f for f in hz["timeframes"] if f["tf"] != entry_tf]
    pick = next((f for f in ctx if f["target_x_atr"] is not None and f["target_x_atr"] <= 1), None)
    return (pick or (ctx[-1] if ctx else {})).get("tf")
