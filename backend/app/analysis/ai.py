"""AI through OpenRouter, always on the user's OWN key (Settings > AI Model): free or paid, and the model they
pick (without a model the best free one). There is no shared server key: no key, no AI for that user.

Free models come and go, so the list is read from OpenRouter and ranked: particle-1 first (reads the chart,
kept the strategy rules best in a side-by-side test on 16 Nov 2026), then Qwen and DeepSeek, then other large
general models, and `openrouter/free` (OpenRouter picks any free model) last.
A free key has a daily free-request limit (50, or 1000 with credits) and every attempt counts, so only a few models are tried
per call and a daily-limit answer stops at once instead of burning more attempts.
A paid model is used alone: no silent fallback to another model.
"""
import base64
import hashlib
import logging
import re
import time

import os
import httpx
import orjson

from .. import db
from ..cache import cached
from ..security import decrypt_or_plain

log = logging.getLogger("trendaq.ai")

BASE = "https://openrouter.ai/api/v1"
ROUTER = "openrouter/free"
GROQ_BASE = "https://api.groq.com/openai/v1"
GROQ_MODELS = [
    {"id": "openai/gpt-oss-120b", "name": "GPT-OSS 120B (Groq Ultra-Fast)", "image": False, "json": True, "reasoning": False,
     "free": True, "price_in": 0.0, "price_out": 0.0, "context": 131072},
    {"id": "qwen/qwen3.8-27b", "name": "Qwen 3.8 27B (Groq Fast)", "image": False, "json": True, "reasoning": False,
     "free": True, "price_in": 0.0, "price_out": 0.0, "context": 131072},
    {"id": "openai/gpt-oss-20b", "name": "GPT-OSS 20B (Groq Instant)", "image": False, "json": True, "reasoning": False,
     "free": True, "price_in": 0.0, "price_out": 0.0, "context": 131072},
]
# Preferred families, best first (matched against the model id).
PREFER = ("particle-1", "qwen", "deepseek", "kimi", "moonshot", "glm", "z-ai/", "llama-4", "gpt-oss",
          "nemotron-3-ultra", "gemma-4-31b", "nemotron-3.5-super", "ling-3", "ernie")
# Not useful for market analysis: music, code-only, tiny or audio models.
SKIP = ("lyria", "code", "coder", "1.7b", "-1b", "nano", "-mini", "lfm", "embed", "rerank", "guard", "tts",
        "voice", "decider", "recraft", "speech", "whisper", "lite")
RECOMMENDED = {"free": "openai/gpt-oss-120b", "paid": "qwen/qwen3.8-flash"}
EST_TOKENS = (8000, 2500)  # rough input / output tokens of one analysis, for the price shown in Settings
MAX_ATTEMPTS = 3  # + the openrouter/free router; each attempt uses one of the daily free requests
TIMEOUT = 90.0
LIMIT_MSG = "Today's free AI limit is used up. Try again after 00:00 UTC"


class AIError(Exception):
    pass


def is_groq(key: str) -> bool:
    return bool(key and key.startswith("gsk_"))


def _prefs(user_id: int | None) -> dict:
    s = db.get_settings(user_id) if user_id else db.DEFAULT_SETTINGS
    return {"mode": "paid" if s.get("ai_mode") == "paid" else "free", "model": (s.get("ai_model") or "").strip(),
            "fallback": s.get("ai_fallback") is not False}


def _key(user_id: int | None = None) -> str:
    """The user's own Groq or OpenRouter key. Each account sets their own key in Settings."""
    if user_id is not None:
        enc = db.get_settings(user_id).get("ai_key") or ""
        return decrypt_or_plain(enc) if enc else ""
    return os.getenv("GROQ_API_KEY") or os.getenv("OPENROUTER_API_KEY") or ""


def configured(user_id: int | None = None) -> bool:
    return bool(_key(user_id))


_http: httpx.AsyncClient | None = None


def _client() -> httpx.AsyncClient:
    global _http
    if _http is None:
        _http = httpx.AsyncClient(base_url=BASE, timeout=TIMEOUT)
    return _http


def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "X-Title": "Trendaq"}


def _rank(m: dict) -> tuple:
    mid = m["id"].lower()
    pref = next((i for i, p in enumerate(PREFER) if p in mid), len(PREFER))
    return (pref, "preview" in mid, -(m.get("context_length") or 0), -(m.get("created") or 0))


def _price(x) -> float:
    try:
        return float(x) * 1e6  # $ per 1M tokens
    except (TypeError, ValueError):
        return 0.0


async def catalog() -> list[dict]:
    """All chat models (text in, text out), best free first:
    [{id, name, image, json, reasoning, free, price_in, price_out, context}] with prices in $ per 1M tokens."""

    async def fetch():
        r = await _client().get("/models")
        r.raise_for_status()
        out = []
        for m in r.json().get("data", []):
            mid = m.get("id", "")
            if mid == ROUTER or any(s in mid.lower() for s in SKIP):
                continue
            arch = m.get("architecture") or {}
            mods = arch.get("input_modalities") or []
            if "text" not in mods or (arch.get("output_modalities") or ["text"]) != ["text"]:
                continue
            p = m.get("pricing") or {}
            pin, pout = _price(p.get("prompt")), _price(p.get("completion"))
            if pin < 0 or pout < 0 or mid.startswith("~"):
                continue  # routers with a variable price (-1) and "latest" aliases: no fixed model behind them
            params = m.get("supported_parameters") or []
            out.append({"id": mid, "name": m.get("name") or mid, "image": "image" in mods,
                        "json": "response_format" in params, "reasoning": "reasoning" in params,
                        "free": mid.endswith(":free") or (pin == 0 and pout == 0),
                        "price_in": round(pin, 4), "price_out": round(pout, 4),
                        "context": m.get("context_length") or 0, "_r": _rank(m)})
        out.sort(key=lambda x: (not x["free"], x.pop("_r")))
        return out

    # v2: the rows carry free / price fields; a new key so a list cached by the old code is never read
    return await cached("orouter:models:v2", 6 * 3600, fetch)


async def choices(mode: str) -> list[dict]:
    """Models the Settings dropdown offers: they read the chart (image) and answer in JSON. Free ones in the
    ranked order, paid ones cheapest first; each with the rough price of one analysis."""
    free = mode != "paid"
    or_rows = []
    try:
        or_rows = [m for m in await catalog() if m["free"] == free and m["image"] and m["json"]]
        if not free:
            or_rows.sort(key=lambda m: m["price_in"] * EST_TOKENS[0] + m["price_out"] * EST_TOKENS[1])
    except Exception as e:
        log.warning("OpenRouter catalog fetch failed (%s), proceeding with Groq choices", e)
    rec = RECOMMENDED["free" if free else "paid"]
    out = [{**m, "per_analysis": round((m["price_in"] * EST_TOKENS[0] + m["price_out"] * EST_TOKENS[1]) / 1e6, 4),
            "recommended": m["id"] == rec} for m in or_rows]
    if free:
        groq_choices = [{**gm, "per_analysis": 0.0, "recommended": gm["id"] == "openai/gpt-oss-120b"} for gm in GROQ_MODELS]
        out = groq_choices + out
    out.sort(key=lambda m: not m["recommended"])  # stable: the recommended one on top, the rest keep their order
    return out


_last_ok: str | None = None  # free model that answered most recently; tried first next time


async def models(user_id: int | None = None) -> list[dict]:
    """The models one analysis may try, in order."""
    key = _key(user_id)
    if is_groq(key):
        pref = _prefs(user_id)
        if pref["model"]:
            preferred = [gm for gm in GROQ_MODELS if gm["id"] == pref["model"]]
            if not preferred:
                preferred = [{"id": pref["model"], "name": pref["model"], "image": False, "json": True, "reasoning": False, "free": True}]
            if pref.get("fallback", True):
                others = [gm for gm in GROQ_MODELS if gm["id"] != pref["model"]]
                return preferred + others
            return preferred
        return GROQ_MODELS

    pref = _prefs(user_id)
    try:
        cat = await catalog()
    except httpx.HTTPError as e:
        log.warning("openrouter model list failed: %s", e)
        cat = []
    by_id = {m["id"]: m for m in cat}
    blank = {"image": False, "json": False, "reasoning": False}
    if pref["model"]:
        picked = by_id.get(pref["model"]) or {"id": pref["model"], **blank}
        if pref["mode"] == "paid" or not pref["fallback"]:
            return [picked]  # a paid / pinned model is used alone
        order = [pref["model"]]
    else:
        order = [_last_ok] if _last_ok in by_id else []
    order += [m["id"] for m in cat if m["free"] and m["id"] not in order]
    picked = [by_id.get(i) or {"id": i, **blank} for i in order[:MAX_ATTEMPTS]]
    return picked + [{"id": ROUTER, "image": True, "json": False, "reasoning": False}]


async def model_name(user_id: int | None = None) -> str:
    return (await models(user_id))[0]["id"]


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text.strip(), re.S)
    if not m:
        raise AIError("The AI did not return JSON")
    return orjson.loads(m.group(0))


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def _daily_limit(status: int, body: str) -> bool:
    b = body.lower()
    return status == 429 and ("per-day" in b or "per day" in b or "free-models-per-day" in b or "daily" in b)


_limit_day: dict[str, str] = {}  # key fingerprint -> UTC date its free daily limit was hit (resets 00:00 UTC)
_live_groq_status: dict[str, dict] = {}  # key fingerprint -> live rate limit status from Groq response headers


def _fp(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def daily_limit_hit(user_id: int | None = None) -> bool:
    key = _key(user_id)
    if is_groq(key):
        return False
    return bool(key) and _limit_day.get(_fp(key)) == _today() and _prefs(user_id)["mode"] == "free"


async def key_info(key: str) -> dict:
    """Checks a key with Groq or OpenRouter: {ok, free_used, free_limit, credit_left} or {ok: False, error}."""
    if is_groq(key):
        fp = _fp(key)
        st = _live_groq_status.get(fp)
        used = st.get("count", 0) if (st and st.get("day") == _today()) else 0
        rem_tokens = st.get("x-ratelimit-remaining-tokens") if st else None
        limit_tokens = st.get("x-ratelimit-limit-tokens") if st else "8000"
        rem_reqs = st.get("x-ratelimit-remaining-requests") if st else None
        limit_reqs = st.get("x-ratelimit-limit-requests") if st else "1000"
        try:
            async with httpx.AsyncClient(base_url=GROQ_BASE, timeout=10.0) as cl:
                r = await cl.get("/models", headers={"Authorization": f"Bearer {key}", "User-Agent": "Trendaq/1.0"})
                if r.status_code == 401:
                    return {"ok": False, "error": "Invalid Groq API key"}
                r.raise_for_status()
                return {
                    "ok": True, "free_used": used, "free_limit": 14400, "credit_left": None, "provider": "Groq",
                    "remaining_tokens": rem_tokens, "limit_tokens": limit_tokens,
                    "remaining_requests": rem_reqs, "limit_requests": limit_reqs,
                }
        except (httpx.HTTPError, ValueError) as e:
            return {"ok": False, "error": f"No response from Groq ({e.__class__.__name__})"}
    try:
        r = await _client().get("/key", headers=_headers(key))
        if r.status_code == 401:
            return {"ok": False, "error": "Invalid OpenRouter key"}
        r.raise_for_status()
        d = r.json().get("data") or {}
        fr = d.get("free_model_daily_requests") or {}
        out = {"ok": True, "free_used": fr.get("used"), "free_limit": fr.get("limit"), "credit_left": None, "provider": "OpenRouter"}
        c = await _client().get("/credits", headers=_headers(key))
        if c.status_code == 200:
            cd = c.json().get("data") or {}
            out["credit_left"] = round((cd.get("total_credits") or 0) - (cd.get("total_usage") or 0), 2)
        return out
    except (httpx.HTTPError, ValueError) as e:
        return {"ok": False, "error": f"No response from OpenRouter ({e.__class__.__name__})"}


async def usage(user_id: int | None = None) -> dict | None:
    """Today's free-model requests for the key this user's analysis uses: {used, limit, remaining}."""
    key = _key(user_id)
    if not key:
        return None
    if is_groq(key):
        fp = _fp(key)
        st = _live_groq_status.get(fp)
        used = st.get("count", 0) if (st and st.get("day") == _today()) else 0
        rem_tokens = st.get("x-ratelimit-remaining-tokens") if st else None
        limit_tokens = st.get("x-ratelimit-limit-tokens") if st else "8000"
        rem_reqs = st.get("x-ratelimit-remaining-requests") if st else None
        limit_reqs = st.get("x-ratelimit-limit-requests") if st else "1000"
        return {
            "used": used, "limit": 14400, "remaining": max(0, 14400 - used),
            "remaining_tokens": rem_tokens, "limit_tokens": limit_tokens,
            "remaining_requests": rem_reqs, "limit_requests": limit_reqs,
        }
    try:
        r = await _client().get("/key", headers=_headers(key))
        d = (r.json().get("data") or {}).get("free_model_daily_requests")
        return d if isinstance(d, dict) else None
    except (httpx.HTTPError, ValueError):
        return None


async def generate(system: str, prompt: str, json_out: bool = True, temperature: float = 0.3,
                   images: list[bytes] | None = None, user_id: int | None = None) -> dict | str:
    """Ask this user's model (or the best free one); a busy / rate-limited / bad free model falls to the next."""
    key = _key(user_id)
    if not key:
        raise AIError("No AI key: add your Groq or OpenRouter key in Settings > AI Model.")
    
    if is_groq(key):
        async with httpx.AsyncClient(base_url=GROQ_BASE, timeout=30.0) as g_client:
            note = "\n\n(The chart image was not sent to this model; answer from the given data only.)"
            est_tokens = int((len(system) + len(prompt)) / 3.4)
            safe_max = min(1400, max(500, 7750 - est_tokens))
            body: dict = {
                "model": "openai/gpt-oss-120b",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt + note}],
                "temperature": temperature,
                "max_tokens": safe_max if json_out else 800,
                "reasoning_effort": "low",
            }
            if json_out:
                body["response_format"] = {"type": "json_object"}
            groq_models_to_try = [m["id"] for m in await models(user_id)] or [m["id"] for m in GROQ_MODELS]
            last = ""
            for gm in groq_models_to_try:
                body["model"] = gm
                try:
                    r = await g_client.post("/chat/completions", headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "Trendaq/1.0"}, json=body)
                except httpx.HTTPError as e:
                    last = f"{gm}: {e!r}"
                    log.warning("groq %s failed (%s), trying next", gm, e)
                    continue
                if r.status_code == 401:
                    raise AIError("Invalid Groq API key")
                if r.status_code != 200:
                    err_text = ""
                    try:
                        err_text = r.json().get("error", {}).get("message", "")
                    except Exception:
                        err_text = r.text[:150]
                    last = f"{gm}: {err_text or r.status_code}"
                    log.warning("groq %s busy/error %s (%s), trying next", gm, r.status_code, err_text)
                    continue
                try:
                    # Update live status directly from Groq's response headers
                    fp = _fp(key)
                    live = _live_groq_status.get(fp) or {"day": _today(), "count": 0}
                    if live.get("day") != _today():
                        live = {"day": _today(), "count": 0}
                    live["count"] += 1
                    for hk in ("x-ratelimit-remaining-requests", "x-ratelimit-limit-requests", "x-ratelimit-remaining-tokens", "x-ratelimit-limit-tokens"):
                        if hk in r.headers:
                            live[hk] = r.headers[hk]
                    _live_groq_status[fp] = live

                    j = r.json()
                    text = _strip_think(j["choices"][0]["message"].get("content") or "")
                    if not text:
                        raise ValueError("empty answer")
                    out = _parse_json(text) if json_out else text
                    if isinstance(out, dict):
                        ud = j.get("usage") or {}
                        out["_usage"] = {
                            "provider": "Groq",
                            "model": gm,
                            "total_tokens": ud.get("total_tokens"),
                            "prompt_tokens": ud.get("prompt_tokens"),
                            "completion_tokens": ud.get("completion_tokens"),
                            "remaining_tokens": r.headers.get("x-ratelimit-remaining-tokens"),
                            "limit_tokens": r.headers.get("x-ratelimit-limit-tokens", "8000"),
                            "remaining_requests": r.headers.get("x-ratelimit-remaining-requests"),
                            "limit_requests": r.headers.get("x-ratelimit-limit-requests", "1000"),
                        }
                    log.info("AI answered by Groq %s (live used: %d, total tokens: %s)", gm, live["count"], (j.get("usage") or {}).get("total_tokens"))
                    return out
                except Exception as e:
                    last = f"{gm}: {e}"
                    log.warning("groq %s bad answer (%s), trying next", gm, e)
                    continue
            raise AIError(f"Groq AI: {last}")

    client = _client()
    if daily_limit_hit(user_id):
        raise AIError(LIMIT_MSG)
    last = ""
    for m in await models(user_id):
        imgs = images if m["image"] else []
        note = "" if imgs or not images else "\n\n(The chart image was not sent to this model; answer from the given data only.)"
        content: list | str = prompt + note
        if imgs:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(i).decode()}}
                for i in imgs
            ]
        body: dict = {
            "model": m["id"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "temperature": temperature,
            # room for the model's own thinking plus the full JSON; a low cap cut answers off mid-JSON
            "max_tokens": 8000 if json_out else 1500,
        }
        if json_out and m["json"]:
            body["response_format"] = {"type": "json_object"}
        if m["reasoning"]:
            body["reasoning"] = {"effort": "low", "exclude": True}
        try:
            r = await client.post("/chat/completions", headers=_headers(key), json=body)
        except httpx.HTTPError as e:
            last = f"{m['id']}: {e!r}"
            log.warning("openrouter %s failed (%s), trying next model", m["id"], e)
            continue
        if r.status_code == 401:
            raise AIError("Invalid OpenRouter API key")
        if r.status_code == 402:
            raise AIError("No credit on the OpenRouter account: add credit for paid models or choose Free")
        if _daily_limit(r.status_code, r.text):
            _limit_day[_fp(key)] = _today()
            raise AIError(LIMIT_MSG)
        if r.status_code != 200:
            last = f"{m['id']} {r.status_code}: {r.text[:200]}"
            log.warning("openrouter %s busy/error %s, trying next model", m["id"], r.status_code)
            continue
        try:
            j = r.json()
            if j.get("error"):
                raise ValueError(str(j["error"])[:200])
            text = _strip_think(j["choices"][0]["message"].get("content") or "")
            if not text:
                raise ValueError("empty answer")
            out = _parse_json(text) if json_out else text
        except (ValueError, KeyError, IndexError, AIError, orjson.JSONDecodeError) as e:
            last = f"{m['id']}: {e}"
            log.warning("openrouter %s bad answer (%s), trying next model", m["id"], e)
            continue
        global _last_ok  # noqa: PLW0603
        if m["id"] != ROUTER and not _prefs(user_id)["model"]:
            _last_ok = m["id"]
        log.info("AI answered by %s", j.get("model") or m["id"])
        return out
    log.warning("all AI models failed, last: %s", last)
    if "429" in last:
        raise AIError("The AI model is busy or rate-limited. Refresh in a moment (or pick another model in Settings)")
    raise AIError("The AI could not answer right now. Refresh in 1-2 minutes")
