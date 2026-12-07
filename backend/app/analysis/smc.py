"""Smart-money-concepts primitives and the "Liquidity Sweep + Displacement" model.

Candles are lists: [time, open, high, low, close, volume], as returned by the broker.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

T, O, H, L, C = 0, 1, 2, 3, 4

KILLZONES_NY = {"London": (2, 5), "New York": (7, 10)}  # ICT killzones in New York local time (DST handled)
SESSIONS_UTC = {"Asia": (0, 7), "London": (7, 12), "New York": (12, 21)}


def _sunday(year: int, month: int, n: int) -> dt.date:
    """n-th Sunday of the month (n = -1: the last one)."""
    if n > 0:
        d = dt.date(year, month, 1)
        return d + dt.timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def ny_offset(t: dt.datetime) -> int:
    """New York hours from UTC: -4 in summer time (2nd Sunday of March to 1st Sunday of November), else -5."""
    y = t.year
    start = dt.datetime.combine(_sunday(y, 3, 2), dt.time(7), dt.timezone.utc)
    end = dt.datetime.combine(_sunday(y, 11, 1), dt.time(6), dt.timezone.utc)
    return -4 if start <= t < end else -5


def london_offset(t: dt.datetime) -> int:
    """London hours from UTC: +1 in summer time (last Sunday of March to last Sunday of October), else 0."""
    y = t.year
    start = dt.datetime.combine(_sunday(y, 3, -1), dt.time(1), dt.timezone.utc)
    end = dt.datetime.combine(_sunday(y, 10, -1), dt.time(1), dt.timezone.utc)
    return 1 if start <= t < end else 0


def session_opens(ts: float) -> dict:
    """Today's London open (08:00 London) and New York open (09:30 New York) as UTC timestamps."""
    t = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
    day = dt.datetime.combine(t.date(), dt.time(0), dt.timezone.utc)
    return {"london": (day + dt.timedelta(hours=8 - london_offset(t))).timestamp(),
            "new_york": (day + dt.timedelta(hours=9.5 - ny_offset(t))).timestamp()}


# ------------------------------------------------------------------ basics

def atr(c: list, n: int = 14) -> float:
    if len(c) < 2:
        return 0.0
    trs = [max(c[i][H] - c[i][L], abs(c[i][H] - c[i - 1][C]), abs(c[i][L] - c[i - 1][C])) for i in range(1, len(c))]
    tail = trs[-n:]
    return sum(tail) / len(tail)


@dataclass
class Pivot:
    idx: int
    kind: str  # "H" | "L"
    price: float


def pivots(c: list, k: int = 3) -> list[Pivot]:
    out: list[Pivot] = []
    for i in range(k, len(c) - k):
        hi, lo = c[i][H], c[i][L]
        win = c[i - k:i + k + 1]
        if hi == max(x[H] for x in win) and hi > c[i - 1][H]:
            out.append(Pivot(i, "H", hi))
        if lo == min(x[L] for x in win) and lo < c[i - 1][L]:
            out.append(Pivot(i, "L", lo))
    return out


@dataclass
class Event:
    idx: int
    dir: int  # 1 bull, -1 bear
    kind: str  # "BOS" | "CHoCH"
    level: float
    swing_idx: int


@dataclass
class Structure:
    trend: int
    events: list[Event]
    pivots: list[Pivot]


def structure(c: list, k: int = 3) -> Structure:
    """Close-confirmed breaks of the latest swing high/low."""
    piv = pivots(c, k)
    confirm: dict[int, list[Pivot]] = {}
    for p in piv:
        confirm.setdefault(p.idx + k, []).append(p)
    trend, events = 0, []
    last_h: Pivot | None = None
    last_l: Pivot | None = None
    h_broken = l_broken = True
    for i, bar in enumerate(c):
        for p in confirm.get(i, ()):
            if p.kind == "H":
                last_h, h_broken = p, False
            else:
                last_l, l_broken = p, False
        if last_h and not h_broken and bar[C] > last_h.price:
            events.append(Event(i, 1, "CHoCH" if trend == -1 else "BOS", last_h.price, last_h.idx))
            trend, h_broken = 1, True
        if last_l and not l_broken and bar[C] < last_l.price:
            events.append(Event(i, -1, "CHoCH" if trend == 1 else "BOS", last_l.price, last_l.idx))
            trend, l_broken = -1, True
    return Structure(trend, events, piv)


def trend_of(c: list, k: int = 3) -> dict:
    """Market-structure trend for one timeframe (no moving averages)."""
    if len(c) < 30:
        return {"trend": "range", "strength": 0, "reason": "Not enough data"}
    s = structure(c, k)
    highs = [p.price for p in s.pivots if p.kind == "H"][-2:]
    lows = [p.price for p in s.pivots if p.kind == "L"][-2:]
    hh = len(highs) == 2 and highs[1] > highs[0]
    hl = len(lows) == 2 and lows[1] > lows[0]
    lh = len(highs) == 2 and highs[1] < highs[0]
    ll = len(lows) == 2 and lows[1] < lows[0]
    last = s.events[-1] if s.events else None
    parts = []
    if hh or lh:
        parts.append("Higher high" if hh else "Lower high")
    if hl or ll:
        parts.append("higher low" if hl else "lower low")
    if last:
        parts.append(f"last {last.kind} {'up' if last.dir == 1 else 'down'} @ {last.level:g}")
    reason = ", ".join(parts) or "No clear structure"

    if s.trend == 1 and (hh or hl) and not (lh and ll):
        return {"trend": "bullish", "strength": 2 if hh and hl else 1, "reason": reason}
    if s.trend == -1 and (lh or ll) and not (hh and hl):
        return {"trend": "bearish", "strength": 2 if lh and ll else 1, "reason": reason}
    if hh and hl:
        return {"trend": "bullish", "strength": 1, "reason": reason}
    if lh and ll:
        return {"trend": "bearish", "strength": 1, "reason": reason}
    return {"trend": "range", "strength": 0, "reason": reason}


# ------------------------------------------------------------------ zones

@dataclass
class Zone:
    kind: str  # "FVG" | "OB"
    dir: int
    top: float
    bottom: float
    idx: int
    mitigated: bool = False


def fvgs(c: list, start: int = 2, min_size: float = 0.0) -> list[Zone]:
    out = []
    for i in range(max(2, start), len(c)):
        if c[i][L] > c[i - 2][H] and c[i][L] - c[i - 2][H] >= min_size:
            out.append(Zone("FVG", 1, c[i][L], c[i - 2][H], i - 1))
        elif c[i][H] < c[i - 2][L] and c[i - 2][L] - c[i][H] >= min_size:
            out.append(Zone("FVG", -1, c[i - 2][L], c[i][H], i - 1))
    for z in out:
        for bar in c[z.idx + 2:]:
            if (z.dir == 1 and bar[L] <= z.bottom) or (z.dir == -1 and bar[H] >= z.top):
                z.mitigated = True
                break
    return out


def order_block(c: list, start: int, end: int, direction: int) -> Zone | None:
    """Last opposite-colour candle before the impulse that ran from start..end."""
    if end <= start:
        return None
    seg = range(start, end + 1)
    ext = min(seg, key=lambda i: c[i][L]) if direction == 1 else max(seg, key=lambda i: c[i][H])
    for i in range(ext, max(start - 5, 0) - 1, -1):
        bear = c[i][C] < c[i][O]
        if (direction == 1 and bear) or (direction == -1 and not bear):
            return Zone("OB", direction, c[i][H], c[i][L], i)
    return None


# ------------------------------------------------------------------ liquidity & context

def utc_hour(ts: int, offset_h: float) -> float:
    d = dt.datetime.fromtimestamp(ts - offset_h * 3600, tz=dt.timezone.utc)
    return d.hour + d.minute / 60


def day_key(ts: int, offset_h: float) -> str:
    return dt.datetime.fromtimestamp(ts - offset_h * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%d")


def killzone(ts: int, offset_h: float) -> str | None:
    t = dt.datetime.fromtimestamp(ts - offset_h * 3600, tz=dt.timezone.utc)
    ny = t + dt.timedelta(hours=ny_offset(t))
    h = ny.hour + ny.minute / 60
    for name, (a, b) in KILLZONES_NY.items():
        if a <= h < b:
            return name
    return None


def liquidity_levels(ltf: list, d1_prev: list | None, offset_h: float, a: float, tf_label: str = "15m") -> list[dict]:
    """Named pools calibrated to the user's selected timeframe."""
    levels: list[dict] = []
    piv = pivots(ltf, 3)
    tol = 0.15 * a if a else 0
    hs = [p for p in piv if p.kind == "H"]
    ls = [p for p in piv if p.kind == "L"]

    # 1. Active timeframe swings (highest priority for intraday/scalper)
    for p in hs[-3:]:
        levels.append({"name": f"{tf_label} Swing High", "price": p.price, "side": "buy", "internal": False})
    for p in ls[-3:]:
        levels.append({"name": f"{tf_label} Swing Low", "price": p.price, "side": "sell", "internal": False})

    # 2. Active timeframe Equal Highs / Lows
    for grp, side, name in ((hs[-6:], "buy", f"{tf_label} Equal Highs"), (ls[-6:], "sell", f"{tf_label} Equal Lows")):
        for i in range(len(grp) - 1):
            for j in range(i + 1, len(grp)):
                if abs(grp[i].price - grp[j].price) <= tol:
                    p = max(grp[i].price, grp[j].price) if side == "buy" else min(grp[i].price, grp[j].price)
                    levels.append({"name": name, "price": p, "side": side, "internal": False})

    # 3. Session range (Asia)
    if ltf:
        today = day_key(ltf[-1][T], offset_h)
        asia = [b for b in ltf if day_key(b[T], offset_h) == today and utc_hour(b[T], offset_h) < SESSIONS_UTC["Asia"][1]]
        if len(asia) >= 4:
            levels.append({"name": "Asia High", "price": max(b[H] for b in asia), "side": "buy", "internal": False})
            levels.append({"name": "Asia Low", "price": min(b[L] for b in asia), "side": "sell", "internal": False})

    # 4. Previous day boundaries
    if d1_prev:
        levels.append({"name": "PDH", "price": d1_prev[H], "side": "buy", "internal": False})
        levels.append({"name": "PDL", "price": d1_prev[L], "side": "sell", "internal": False})

    return levels


def dealing_range(htf: list) -> dict | None:
    piv = pivots(htf, 3)
    hs = [p for p in piv if p.kind == "H"]
    ls = [p for p in piv if p.kind == "L"]
    if not hs or not ls:
        return None
    hi, lo = hs[-1].price, ls[-1].price
    if hi <= lo:
        return None
    return {"high": hi, "low": lo, "eq": (hi + lo) / 2}


def station_journey(
    ltf: list,
    htf: list,
    levels: list[dict],
    bias: str,
    price: float,
    pip_size: float = 0.1,
) -> dict | None:
    """True ICT Station-to-Station (Draw on Liquidity) journey (Guardeer Model).

    Calculates:
    - Origin Station: Where current push started (recent tapped liquidity/POI).
    - Destination Station (Draw on Liquidity): Target institutional liquidity pool (BSL/SSL).
    - Progress % & remaining distance in pips.
    """
    if not levels or len(ltf) < 10:
        return None

    major_levels = [lv for lv in levels if not lv.get("internal")]
    if not major_levels:
        major_levels = levels

    is_bull = bias == "bullish"
    is_bear = bias == "bearish"
    if not is_bull and not is_bear:
        above = [lv for lv in major_levels if lv["price"] > price]
        below = [lv for lv in major_levels if lv["price"] < price]
        if not above or not below:
            return None
        nearest_above = min(above, key=lambda lv: lv["price"])
        nearest_below = max(below, key=lambda lv: lv["price"])
        is_bull = abs(price - nearest_above["price"]) < abs(price - nearest_below["price"])
        is_bear = not is_bull

    if is_bull:
        origins = [lv for lv in major_levels if lv["price"] < price]
        destinations = [lv for lv in major_levels if lv["price"] > price]
        if not origins or not destinations:
            return None
        origin = max(origins, key=lambda lv: lv["price"])
        dest = min(destinations, key=lambda lv: lv["price"])
    else:
        origins = [lv for lv in major_levels if lv["price"] > price]
        destinations = [lv for lv in major_levels if lv["price"] < price]
        if not origins or not destinations:
            return None
        origin = min(origins, key=lambda lv: lv["price"])
        dest = max(destinations, key=lambda lv: lv["price"])

    orig_p = origin["price"]
    dest_p = dest["price"]
    total = abs(dest_p - orig_p)
    if total <= 0:
        return None

    traveled = abs(price - orig_p)
    remaining = abs(dest_p - price)
    progress = max(0, min(100, round(traveled / total * 100)))
    rem_pips = round(remaining / pip_size, 1) if pip_size > 0 else round(remaining, 2)

    return {
        "origin": {
            "name": origin["name"],
            "price": round(orig_p, 4),
            "side": origin.get("side", ""),
        },
        "destination": {
            "name": dest["name"],
            "price": round(dest_p, 4),
            "side": dest.get("side", ""),
        },
        "progress_pct": progress,
        "remaining_pips": rem_pips,
    }


# ------------------------------------------------------------------ the model

@dataclass
class Setup:
    side: str  # "buy" | "sell"
    state: str  # "in_zone" | "waiting_retrace"
    score: int
    entry_top: float
    entry_bottom: float
    entry: float
    sl: float
    tp: float
    rr: float
    sweep: dict
    choch: dict
    zone: dict
    checks: dict = field(default_factory=dict)
    idm: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _sweeps(c: list, levels: list[dict], direction: int, lookback: int) -> list[dict]:
    out = []
    n = len(c)
    for lv in levels:
        if (direction == 1 and lv["side"] != "sell") or (direction == -1 and lv["side"] != "buy"):
            continue
        for j in range(max(0, n - lookback), n):
            b = c[j]
            if direction == 1 and b[L] < lv["price"] < b[C]:
                out.append({"idx": j, "level": lv["name"], "price": lv["price"], "extreme": b[L], "internal": lv.get("internal", False)})
                break
            if direction == -1 and b[H] > lv["price"] > b[C]:
                out.append({"idx": j, "level": lv["name"], "price": lv["price"], "extreme": b[H], "internal": lv.get("internal", False)})
                break
    return out


def inducement(c: list, brk_idx: int, direction: int, zone_edge: float) -> dict | None:
    """IDM: the first internal pullback (minor k=1 swing) after the structure break, sitting between the
    POI and price. Smart money usually takes that pullback's liquidity before price reaches the POI,
    so an entry before the IDM is swept is a likely retail trap.
    Returns {price, swept, time} or None when the leg has no internal pullback."""
    kind = "L" if direction == 1 else "H"
    for p in pivots(c[brk_idx:], 1):
        if p.kind != kind:
            continue
        if (direction == 1 and p.price <= zone_edge) or (direction == -1 and p.price >= zone_edge):
            continue  # at / inside the POI: not an inducement in front of it
        i = brk_idx + p.idx
        after = c[i + 2:]
        swept = any((b[L] < p.price) if direction == 1 else (b[H] > p.price) for b in after)
        return {"price": p.price, "swept": swept, "time": c[i][T]}
    return None


def htf_context(htf: list) -> tuple[dict, dict | None]:
    return trend_of(htf), dealing_range(htf)


CONT_WINDOW = 36  # entry-TF bars searched for the pullback top / bottom (3h on 5m)
MINOR_K = 1  # pivot size of the pullback's last higher low / lower high: 1 = the first small break confirms


def _continuation(c: list, a: float, gaps: list, direction: int, price: float, max_risk_mult: float,
                  bias: int, kz: str | None, rng: dict | None) -> Setup | None:
    """Pullback-continuation setup. For a SELL (direction -1, BUY is the mirror):
    leg = last swing high H0 (k=3) that the pullback did NOT take -> lowest low L0 after it (at least 3 ATR);
    the pullback top PH is in the leg's premium (above its 50%) but below H0 (a lower high); after PH a candle
    CLOSES below the pullback's last higher low (structure break); entry = the bearish FVG / OB that move left,
    SL just above PH, target = L0 (the leg's sell-side liquidity). R:R to L0 must clear 1 / max_risk_mult."""
    d = direction
    if len(c) < CONT_WINDOW + 10 or a <= 0:
        return None
    hi = (lambda b: b[H]) if d == -1 else (lambda b: -b[L])   # "against the trade" extreme, sign-normalised
    lo = (lambda b: b[L]) if d == -1 else (lambda b: -b[H])
    n = len(c)
    win = range(n - CONT_WINDOW, n - 1)
    ph_i = max(win, key=lambda i: hi(c[i]))                   # pullback top (SELL) / bottom (BUY)
    ph = hi(c[ph_i])
    kind = "H" if d == -1 else "L"
    origin = [p for p in pivots(c[:ph_i], 3) if p.kind == kind and hi(c[p.idx]) > ph]
    if not origin:
        return None
    h0_i = origin[-1].idx
    if ph_i - h0_i < 3:
        return None
    l0_i = min(range(h0_i + 1, ph_i), key=lambda i: lo(c[i]))
    h0, l0 = hi(c[h0_i]), lo(c[l0_i])
    leg = h0 - l0
    if leg < 3 * a or ph - l0 < 0.5 * leg:                    # a real leg, and the pullback reached its premium
        return None
    minors = [p for p in pivots(c[l0_i:ph_i + 1], MINOR_K) if p.kind == ("L" if d == -1 else "H") and p.idx > 0]
    minor = lo(c[l0_i + minors[-1].idx]) if minors else min(lo(b) for b in c[max(l0_i, ph_i - 5):ph_i])
    closes_past = (lambda i, lvl: c[i][C] < lvl) if d == -1 else (lambda i, lvl: -c[i][C] < lvl)
    brk_i = next((i for i in range(ph_i + 1, n) if closes_past(i, minor)), None)
    # earlier confirmation: after the top a first low, then a LOWER high, then a close below that low (internal MSS)
    after = pivots(c[ph_i:], 1)
    for j, p in enumerate(after):
        if p.kind != ("L" if d == -1 else "H") or p.idx == 0:
            continue
        lh = next((q for q in after[j + 1:] if q.kind == ("H" if d == -1 else "L")), None)
        if lh is None or hi(c[ph_i + lh.idx]) >= ph:
            break
        first = next((i for i in range(ph_i + lh.idx + 1, n) if closes_past(i, lo(c[ph_i + p.idx]))), None)
        if first is not None and (brk_i is None or first < brk_i):
            brk_i, minor = first, lo(c[ph_i + p.idx])
        break
    if brk_i is None:
        return None
    zone = next((z for z in reversed(gaps) if z.dir == d and ph_i <= z.idx <= brk_i + 2 and not z.mitigated), None)
    zone = zone or order_block(c, ph_i, brk_i, d)
    if zone is None:
        return None
    entry = zone.bottom if d == -1 else zone.top
    sl = (ph + 0.25 * a) if d == -1 else -(ph + 0.25 * a)
    target = l0 if d == -1 else -l0
    risk, reward = (sl - entry) * -d, (entry - target) * -d
    if risk <= 0 or reward <= 0 or reward < risk / max(max_risk_mult, 1e-9):
        return None
    post = c[brk_i + 1:]
    if any((b[C] > sl) if d == -1 else (b[C] < sl) for b in post):
        return None                                            # closed through the stop: pullback was not over
    if post and (min(b[L] for b in post) <= target if d == -1 else max(b[H] for b in post) >= target):
        return None                                            # the target was already hit
    in_zone = zone.bottom - 0.1 * a <= price <= zone.top + 0.1 * a
    body = abs(c[brk_i][C] - c[brk_i][O])
    displaced = body >= 0.9 * a
    pd_ok = rng is not None and ((entry > rng["eq"]) if d == -1 else (entry < rng["eq"]))
    score = (25 if bias == d else 10 if bias == 0 else 0) + 20 + 14 + (10 if zone.kind == "FVG" else 7) \
        + (5 if displaced else 0) + (10 if pd_ok else 0) + (10 if kz else 0)
    side = "sell" if d == -1 else "buy"
    return Setup(
        side=side, state="in_zone" if in_zone else "waiting_retrace", score=min(score, 100),
        entry_top=zone.top, entry_bottom=zone.bottom, entry=entry, sl=sl, tp=target,
        rr=round(reward / risk, 2),
        sweep={"level": "Pullback " + ("lower high" if d == -1 else "higher low") + " (continuation)",
               "price": abs(ph), "extreme": abs(ph), "time": c[ph_i][T]},
        choch={"kind": "BOS", "level": abs(minor), "time": c[brk_i][T]},
        zone={"kind": zone.kind, "top": zone.top, "bottom": zone.bottom, "poi_type": "Continuation POI"},
        checks={"model": "continuation", "htf_bias": bias == d, "liquidity_sweep": False, "displacement": displaced,
                "fvg": zone.kind == "FVG", "premium_discount": pd_ok, "killzone": kz is not None, "in_zone": in_zone,
                "leg_from": abs(h0), "leg_to": abs(l0)},
    )


def detect(ltf: list, htf: list, d1_prev: list | None, offset_h: float, tp_dist: float, lookback: int = 36,
           htf_ctx: tuple[dict, dict | None] | None = None, max_risk_mult: float = 3.0, pip_size: float = 0.1,
           tf_label: str = "15m") -> dict:
    """Run the Liquidity Sweep + Displacement model on the latest bars.

    ltf: the user's entry timeframe, htf: the confirm timeframe (bias + dealing range).
    tp_dist: take-profit distance in price (the user's pip target). Setups whose
             stop is wider than max_risk_mult x tp_dist are skipped.
    htf_ctx: precomputed htf_context(htf), if the caller already has it.
    """
    if len(ltf) < 60 or (htf_ctx is None and len(htf) < 30):
        return {"setup": None, "bias": "range", "notes": ["Not enough data"], "stations": None}
    a = atr(ltf)
    price = ltf[-1][C]
    bias_t, rng = htf_ctx or htf_context(htf)
    bias = {"bullish": 1, "bearish": -1}.get(bias_t["trend"], 0)
    levels = liquidity_levels(ltf, d1_prev, offset_h, a, tf_label=tf_label)
    s = structure(ltf)
    gaps = fvgs(ltf, start=len(ltf) - lookback - 5, min_size=0.1 * a)
    kz = killzone(ltf[-1][T], offset_h)

    # True ICT Station Journey (Draw on Liquidity)
    journey = station_journey(ltf, htf, levels, bias_t["trend"], price, pip_size)

    best: Setup | None = None
    by_side: dict[str, Setup] = {}
    for direction in (1, -1):
        for sw in _sweeps(ltf, levels, direction, lookback):
            brk = next((e for e in s.events if e.idx > sw["idx"] and e.dir == direction), None)
            if brk is None:
                continue
            leg = ltf[sw["idx"]:]
            leg_ext = max(b[H] for b in leg) if direction == 1 else min(b[L] for b in leg)
            leg_size = abs(leg_ext - sw["extreme"])
            body = abs(ltf[brk.idx][C] - ltf[brk.idx][O])
            displaced = body >= 0.9 * a or leg_size >= 2.0 * a
            if not displaced:
                continue
            fvg = next((z for z in reversed(gaps) if z.dir == direction and sw["idx"] <= z.idx <= brk.idx + 2 and not z.mitigated), None)
            zone = fvg or order_block(ltf, sw["idx"], brk.idx, direction)
            if zone is None:
                continue
            ote_a = leg_ext - direction * 0.62 * leg_size
            ote_b = leg_ext - direction * 0.79 * leg_size
            ote_top, ote_bot = max(ote_a, ote_b), min(ote_a, ote_b)
            overlap = zone.bottom <= ote_top and zone.top >= ote_bot
            sl = sw["extreme"] - direction * 0.25 * a
            entry = zone.top if direction == 1 else zone.bottom
            if (entry - sl) * direction <= 0:
                continue  # the zone sits beyond the sweep: the stop would be on the wrong side of the entry
            # invalidated: closed through the stop, or the move already ran away
            post = ltf[brk.idx + 1:]
            if any((b[C] < sl) if direction == 1 else (b[C] > sl) for b in post):
                continue
            risk = abs(entry - sl)
            if risk <= 0:
                continue
            if risk > max_risk_mult * tp_dist:
                continue
            tp = entry + direction * tp_dist
            if post:
                ran = max(b[H] for b in post) >= tp if direction == 1 else min(b[L] for b in post) <= tp
                if ran:
                    continue
            in_zone = zone.bottom - 0.1 * a <= price <= zone.top + 0.1 * a
            # 50% on this timeframe's small range is only a score point; premium / discount of the bigger
            # timeframes (horizon.py) is judged by the AI.
            pd_ok = rng is not None and ((entry < rng["eq"]) if direction == 1 else (entry > rng["eq"]))

            # True ICT POI Classification (Extreme vs Decisional) & Inducement
            poi_type = "Decisional POI"
            if rng is not None:
                tot_rng = abs(rng["high"] - rng["low"])
                if tot_rng > 0:
                    if direction == 1 and (zone.bottom - rng["low"]) / tot_rng <= 0.35:
                        poi_type = "Extreme POI"
                    elif direction == -1 and (rng["high"] - zone.top) / tot_rng <= 0.35:
                        poi_type = "Extreme POI"

            idm = inducement(ltf, brk.idx, direction, zone.top if direction == 1 else zone.bottom)
            idm_swept = None if idm is None else idm["swept"]

            checks = {
                "htf_bias": bias == direction,
                "liquidity_sweep": True,
                "named_liquidity": not sw["internal"],
                "idm_swept": idm_swept,
                "poi_type": poi_type,
                "choch": brk.kind == "CHoCH",
                "displacement": displaced,
                "fvg": zone.kind == "FVG",
                "ote": overlap,
                "premium_discount": pd_ok,
                "killzone": kz is not None,
                "in_zone": in_zone,
            }
            score = (
                (25 if bias == direction else 10 if bias == 0 else 0)
                + (20 if not sw["internal"] else 12)
                + (20 if brk.kind == "CHoCH" else 14)
                + (10 if zone.kind == "FVG" else 7)
                + (5 if overlap else 0)
                + (10 if pd_ok else 0)
                + (10 if kz else 0)
            )
            cand = Setup(
                side="buy" if direction == 1 else "sell",
                # IDM not taken yet: price will probably sweep it first -> trap watch, no entry yet
                state="trap_watch" if idm is not None and not idm["swept"] else "in_zone" if in_zone else "waiting_retrace",
                score=min(score, 100),
                entry_top=zone.top, entry_bottom=zone.bottom, entry=entry,
                sl=sl, tp=tp, rr=round(abs(tp - entry) / risk, 2),
                sweep={"level": sw["level"], "price": sw["price"], "extreme": sw["extreme"], "time": ltf[sw["idx"]][T]},
                choch={"kind": brk.kind, "level": brk.level, "time": ltf[brk.idx][T]},
                zone={"kind": zone.kind, "top": zone.top, "bottom": zone.bottom, "poi_type": poi_type},
                checks=checks,
                idm=idm,
            )
            if best is None or (cand.score, cand.sweep["time"]) > (best.score, best.sweep["time"]):
                best = cand
            cur = by_side.get(cand.side)
            if cur is None or (cand.score, cand.sweep["time"]) > (cur.score, cur.sweep["time"]):
                by_side[cand.side] = cand

    # Trend continuation (no sweep needed): a pullback into the premium / discount of the last leg that fails to
    # take the leg's origin and breaks back the leg's way. The reversal model above never sees these.
    for direction in (1, -1):
        cand = _continuation(ltf, a, gaps, direction, price, max_risk_mult, bias, kz, rng)
        if cand is None:
            continue
        if best is None or cand.score > best.score:
            best = cand
        cur = by_side.get(cand.side)
        if cur is None or cand.score > cur.score:
            by_side[cand.side] = cand

    return {
        "setup": best.to_dict() if best else None,
        # the best setup of each side: the AI picks the side, not the score
        "setups": {side: s.to_dict() for side, s in by_side.items()},
        "bias": bias_t["trend"],
        "bias_reason": bias_t["reason"],
        "dealing_range": rng,
        "zone": None if not rng else ("discount" if price < rng["eq"] else "premium"),
        "killzone": kz,
        "atr": a,
        "price": price,
        "levels": [lv for lv in levels if not lv.get("internal")],
        "stations": journey,
    }
