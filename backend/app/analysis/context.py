"""Where is price right now? Facts only (no AI): today's range, ADR used, momentum, support / resistance.

Shown in the UI and given to the AI. Which side to trade from here depends on the market state (trend or
range), so that is the AI's call, not this file's.
"""
from .smc import C, H, L, O, T, atr, day_key, pivots

V = 5  # volume index


def _round(x: float | None, d: int) -> float | None:
    return None if x is None else round(x, d)


def location(entry: list, d1: list, intraday: list, offset_h: float, digits: int, extra_levels: list[dict]) -> dict:
    """entry: user's timeframe bars; intraday: M15-or-finer bars to measure today's range."""
    a = atr(entry) or 1e-9
    price = entry[-1][C]

    # --- today so far
    key = day_key(entry[-1][T], offset_h)
    today = [b for b in intraday if day_key(b[T], offset_h) == key] or entry[-1:]
    t_hi, t_lo = max(b[H] for b in today), min(b[L] for b in today)
    t_rng = t_hi - t_lo
    day_pos = (price - t_lo) / t_rng * 100 if t_rng else 50.0
    done = d1[-15:-1] if len(d1) > 2 else []
    adr = sum(b[H] - b[L] for b in done) / len(done) if done else None
    adr_used = t_rng / adr * 100 if adr else None

    # --- recent range on the user's timeframe
    win = entry[-60:]
    w_hi, w_lo = max(b[H] for b in win), min(b[L] for b in win)
    win_pos = (price - w_lo) / (w_hi - w_lo) * 100 if w_hi > w_lo else 50.0

    # --- support / resistance: major swings only (k=5), today's extremes, named liquidity;
    # levels closer than half an ATR are merged so noise doesn't count as a "level"
    cands = sorted([p.price for p in pivots(entry[-200:], 5)] + [t_hi, t_lo] + [lv["price"] for lv in extra_levels])
    merged: list[float] = []
    for p in cands:
        if merged and p - merged[-1] < 0.5 * a:
            continue
        merged.append(p)
    supports = sorted((round(p, digits) for p in merged if p < price - 0.1 * a), reverse=True)[:3]
    resistances = sorted(round(p, digits) for p in merged if p > price + 0.1 * a)[:3]

    # --- momentum of the last candles
    last = entry[-8:]
    net_atr = (last[-1][C] - last[0][O]) / a
    ups = sum(1 for b in last if b[C] > b[O])
    streak, direction = 0, 0
    for b in reversed(last):
        d = 1 if b[C] > b[O] else -1 if b[C] < b[O] else 0
        if streak == 0:
            direction = d
        if d != direction or d == 0:
            break
        streak += 1
    vols = [b[V] for b in entry[-25:]]
    vol_ratio = (sum(vols[-5:]) / 5) / (sum(vols[:-5]) / max(1, len(vols) - 5)) if len(vols) > 5 and sum(vols[:-5]) else None
    if net_atr >= 2 and ups >= 5:
        momentum = "strong_up"
    elif net_atr <= -2 and ups <= 3:
        momentum = "strong_down"
    elif net_atr > 0.6:
        momentum = "up"
    elif net_atr < -0.6:
        momentum = "down"
    else:
        momentum = "flat"

    lb = entry[-1]
    body = abs(lb[C] - lb[O]) or 1e-9
    lower_wick = min(lb[O], lb[C]) - lb[L]
    upper_wick = lb[H] - max(lb[O], lb[C])
    bull_reject = lb[C] > lb[O] or lower_wick > 1.2 * body
    bear_reject = lb[C] < lb[O] or upper_wick > 1.2 * body

    # Position in today's range decides first; a nearby level only helps on its own half of the range.
    pos_low = day_pos <= 35 or win_pos <= 25
    pos_high = day_pos >= 65 or win_pos >= 75
    sup_close = bool(supports) and price - supports[0] <= 0.6 * a
    res_close = bool(resistances) and resistances[0] - price <= 0.6 * a
    near_low = pos_low or (sup_close and day_pos < 50)
    near_high = pos_high or (res_close and day_pos >= 50)
    if near_low and near_high:  # never both: the half of today's range wins
        near_low, near_high = day_pos < 50, day_pos >= 50
    extended = bool(adr_used and adr_used >= 85)

    # No buy/sell "quality" here: "low = buy, high = sell" is only true in a range. In a trend the low of the
    # day is where sells continue, so the side is the AI's call (market state first), not this block's.
    buy_zone = (supports[0] if supports else t_lo)
    sell_zone = (resistances[0] if resistances else t_hi)
    return {
        "price": price,
        "today": {"high": t_hi, "low": t_lo, "range": _round(t_rng, digits), "position_pct": round(day_pos, 1)},
        "adr": _round(adr, digits),
        "adr_used_pct": None if adr_used is None else round(adr_used, 1),
        "extended": extended,
        "window_position_pct": round(win_pos, 1),
        "where": "near_low" if near_low else "near_high" if near_high else "middle",
        "supports": supports,
        "resistances": resistances,
        "momentum": {
            "state": momentum, "net_atr": round(net_atr, 2), "up_candles": ups, "of": len(last),
            "streak": streak, "streak_dir": "up" if direction > 0 else "down" if direction < 0 else "flat",
            "volume_ratio": None if vol_ratio is None else round(vol_ratio, 2),
        },
        "last_candle": {"bull_rejection": bull_reject, "bear_rejection": bear_reject},
        "buy": {"zone": [_round(buy_zone - 0.3 * a, digits), _round(buy_zone + 0.3 * a, digits)]},
        "sell": {"zone": [_round(sell_zone - 0.3 * a, digits), _round(sell_zone + 0.3 * a, digits)]},
        "atr": a,
    }
