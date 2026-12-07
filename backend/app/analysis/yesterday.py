from .smc import C, H, L, O, SESSIONS_UTC, T, day_key, utc_hour


def summary(d1: list, m15: list, offset_h: float) -> dict | None:
    """What the last completed trading day did (d1[-1] is today's forming bar)."""
    if len(d1) < 3:
        return None
    y, p = d1[-2], d1[-3]
    change = y[C] - y[O]
    rng = y[H] - y[L] or 1e-9
    close_pos = (y[C] - y[L]) / rng

    if change > 0:
        character = "Strong bullish, closed near the high of the day" if close_pos > 0.75 else "Bullish, but rejected from the highs" if close_pos < 0.55 else "Bullish"
    else:
        character = "Strong bearish, closed near the low of the day" if close_pos < 0.25 else "Bearish, but rejected from the lows" if close_pos > 0.45 else "Bearish"

    liquidity = []
    if y[H] > p[H]:
        liquidity.append("Swept the prior day high (PDH) and closed back below" if y[C] < p[H] else "Broke and closed above the prior day high (PDH)")
    if y[L] < p[L]:
        liquidity.append("Swept the prior day low (PDL) and closed back above" if y[C] > p[L] else "Broke and closed below the prior day low (PDL)")
    if not liquidity:
        liquidity.append("Inside day: stayed within the prior day range")

    key = day_key(y[T], offset_h)
    bars = [b for b in m15 if day_key(b[T], offset_h) == key]
    sessions = []
    for name, (a, b) in SESSIONS_UTC.items():
        seg = [x for x in bars if a <= utc_hour(x[T], offset_h) < b]
        if not seg:
            continue
        move = seg[-1][C] - seg[0][O]
        sessions.append({
            "name": name,
            "open": seg[0][O], "close": seg[-1][C],
            "high": max(x[H] for x in seg), "low": min(x[L] for x in seg),
            "move": move,
        })

    return {
        "date": key,
        "open": y[O], "high": y[H], "low": y[L], "close": y[C],
        "change": change,
        "change_pct": change / y[O] * 100 if y[O] else 0,
        "direction": "up" if change >= 0 else "down",
        "range": rng,
        "character": character,
        "liquidity": liquidity,
        "sessions": sessions,
    }
