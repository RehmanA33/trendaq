"""Free news sources: Google News RSS, GDELT, ForexFactory calendar."""
import datetime as dt
import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx
import orjson

from ..cache import cached

log = logging.getLogger("trendaq.news")
_http = httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 Trendaq"})

CCY = {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY", "CNH", "SGD", "ZAR", "MXN", "TRY", "SEK", "NOK", "HKD"}

PROFILES = [
    (r"^XAU", "gold", "commodity (precious metal, safe haven)", "gold price", ["USD"]),
    (r"^XAG", "silver", "commodity (precious metal)", "silver price", ["USD"]),
    (r"^XP[TD]", "platinum/palladium", "commodity (metal)", "platinum palladium price", ["USD"]),
    (r"^BTC", "Bitcoin", "crypto (risk asset)", "bitcoin price", ["USD"]),
    (r"^ETH", "Ethereum", "crypto (risk asset)", "ethereum price", ["USD"]),
    (r"^(SOL|XRP|LTC|BNB|ADA|DOGE)", "crypto", "crypto (risk asset)", "crypto market", ["USD"]),
    (r"(USOIL|WTI|XTI|CL)", "WTI crude oil", "commodity (energy)", "crude oil price", ["USD"]),
    (r"(UKOIL|BRENT|XBR)", "Brent crude oil", "commodity (energy)", "brent oil price", ["USD"]),
    (r"(XNG|NGAS|NATGAS)", "natural gas", "commodity (energy)", "natural gas price", ["USD"]),
    (r"(US30|DJ30|DOW|WS30)", "Dow Jones", "US stock index (risk asset)", "Dow Jones stock market", ["USD"]),
    (r"(US500|SPX|SP500)", "S&P 500", "US stock index (risk asset)", "S&P 500 stock market", ["USD"]),
    (r"(USTEC|NAS|NDX|US100)", "Nasdaq 100", "US tech stock index (risk asset)", "Nasdaq stock market", ["USD"]),
    (r"(DE30|DE40|GER|DAX)", "DAX", "German stock index", "DAX stock market", ["EUR"]),
    (r"(UK100|FTSE)", "FTSE 100", "UK stock index", "FTSE 100", ["GBP"]),
    (r"(JP225|JPN|NIKKEI)", "Nikkei 225", "Japan stock index", "Nikkei stock market", ["JPY"]),
    (r"(DXY|USDX)", "US Dollar Index", "currency index", "US dollar index", ["USD"]),
]


def profile(symbol: str, description: str = "") -> dict:
    s = symbol.upper()
    for pat, name, kind, query, ccys in PROFILES:
        if re.search(pat, s):
            return {"symbol": symbol, "name": name, "asset_class": kind, "query": query, "currencies": ccys}
    base, quote = s[:3], s[3:6]
    if base in CCY and quote in CCY:
        return {
            "symbol": symbol, "name": f"{base}/{quote}", "asset_class": "forex pair",
            "query": f"{base}/{quote} forex", "currencies": [base, quote],
        }
    q = description or symbol
    return {"symbol": symbol, "name": q, "asset_class": "instrument", "query": q, "currencies": ["USD"]}


async def google_news(query: str, limit: int = 12) -> list[dict]:
    async def fetch():
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": f"{query} when:1d", "hl": "en-US", "gl": "US", "ceid": "US:en"}
        )
        r = await _http.get(url)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        out = []
        for item in root.iter("item"):
            src = item.find("source")
            out.append({
                "title": (item.findtext("title") or "").strip(),
                "source": src.text if src is not None else "",
                "time": item.findtext("pubDate") or "",
            })
            if len(out) >= limit:
                break
        return out

    try:
        return await cached(f"gnews:{query}", 600, fetch)
    except Exception as e:  # noqa: BLE001
        log.warning("google news failed: %s", e)
        return []


GEO_QUERY = "(war OR sanctions OR geopolitical OR military OR missile OR tariffs OR ceasefire OR election) sourcelang:english"


async def geopolitics(limit: int = 15) -> list[dict]:
    async def fetch():
        r = await _http.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": GEO_QUERY, "mode": "artlist", "format": "json", "maxrecords": limit,
                    "timespan": "24h", "sort": "hybridrel"},
        )
        r.raise_for_status()
        arts = orjson.loads(r.content).get("articles", []) if r.content else []
        return [{"title": a.get("title", ""), "source": a.get("domain", ""), "time": a.get("seendate", "")} for a in arts]

    try:
        items = await cached("gdelt:geo", 900, fetch)
    except Exception as e:  # noqa: BLE001
        log.warning("gdelt failed: %s", e)
        items = []
    if not items:  # GDELT rate-limits hard; fall back to Google News
        items = await google_news("geopolitics war sanctions markets", limit)
    return items


MACRO = {"dxy": ("DX-Y.NYB", "US Dollar Index"), "us10y": ("^TNX", "US 10-year yield (%)")}


async def macro() -> dict:
    """Today's US dollar index and 10-year yield moves (Yahoo, free), so the AI can check whether a news driver
    is confirmed by rates and the dollar. Each: {name, last, day_change, change_1h}; the yield change is in bps."""
    async def one(sym: str, name: str) -> dict | None:
        r = await _http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}",
                            params={"interval": "5m", "range": "1d"})
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        closes = [(t, c) for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c]
        prev = res["meta"].get("chartPreviousClose")
        if not closes or not prev:
            return None
        last = closes[-1][1]
        hour = next((c for t, c in closes if t >= closes[-1][0] - 3600), last)
        is_yield = sym == "^TNX"

        def chg(a: float, b: float) -> str:
            return f"{(a - b) * 100:+.1f} bps" if is_yield else f"{(a - b) / b * 100:+.2f}%"

        return {"name": name, "last": round(last, 3), "day_change": chg(last, prev), "change_1h": chg(last, hour),
                "age": _span((dt.datetime.now(dt.timezone.utc).timestamp() - closes[-1][0]) / 60) + " ago"}

    async def fetch():
        out = {}
        for key, (sym, name) in MACRO.items():
            try:
                v = await one(sym, name)
            except Exception as e:  # noqa: BLE001
                log.warning("macro %s failed: %s", sym, e)
                v = None
            if v:
                out[key] = v
        return out

    return await cached("macro", 300, fetch)


async def market_news(limit: int = 12) -> list[dict]:
    return await google_news("stock market OR Federal Reserve OR inflation OR dollar OR treasury yields", limit)


async def calendar(currencies: list[str]) -> dict:
    """High/medium impact events for the symbol's currencies: today's past + next 48h."""
    async def fetch():
        r = await _http.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json")
        r.raise_for_status()
        return orjson.loads(r.content)

    try:
        events = await cached("ffcal", 1800, fetch)
    except Exception as e:  # noqa: BLE001
        log.warning("calendar failed: %s", e)
        return {"upcoming": [], "recent": []}

    now = dt.datetime.now(dt.timezone.utc)
    upcoming, recent = [], []
    for e in events:
        if e.get("country") not in currencies or e.get("impact") not in ("High", "Medium"):
            continue
        try:
            t = dt.datetime.fromisoformat(e["date"]).astimezone(dt.timezone.utc)
        except Exception:  # noqa: BLE001
            continue
        item = {
            "title": e.get("title"), "currency": e.get("country"), "impact": e.get("impact"),
            "time": int(t.timestamp()), "forecast": e.get("forecast"), "previous": e.get("previous"),
        }
        mins = (t - now).total_seconds() / 60
        # status is set here, not guessed by the AI: an event that has not happened has no direction yet
        if 0 <= mins <= 48 * 60:
            upcoming.append({**item, "when": "in " + _span(mins), "minutes": int(mins),
                             "status": "upcoming: result not known yet"})
        elif -24 * 60 <= mins < 0:
            # the feed has no actual figure: the AI judges the result from price and headlines
            recent.append({**item, "when": _span(-mins) + " ago (released)", "minutes": int(mins),
                           "status": "released: read the result from the price reaction and headlines"})
    upcoming.sort(key=lambda x: x["time"])
    recent.sort(key=lambda x: x["time"], reverse=True)
    return {"upcoming": upcoming[:10], "recent": recent[:10]}


def _span(mins: float) -> str:
    """Minutes as '2h 05m' / '40m', worked out in code so the AI never does time maths."""
    m = int(round(mins))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def age(stamp: str, now: dt.datetime | None = None) -> str:
    """How long ago a headline came out ('3h 10m ago'); '' when the source gave no usable time.
    Google News sends RFC 2822 ('Sat, 14 Nov 2026 10:00:00 GMT'), GDELT '20261114T100000Z'."""
    if not stamp:
        return ""
    try:
        t = dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        try:
            t = parsedate_to_datetime(stamp)
        except (TypeError, ValueError):
            return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    mins = ((now or dt.datetime.now(dt.timezone.utc)) - t).total_seconds() / 60
    return _span(max(mins, 0)) + " ago"
