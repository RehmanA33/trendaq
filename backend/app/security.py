import binascii
import hashlib
import hmac
import logging
import os
import secrets
import time
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, WebSocket

from . import db
from .config import DATA_DIR

log = logging.getLogger("trendaq.security")

COOKIE = "tq_session"
CSRF_HEADER = "x-trendaq"
SESSION_DAYS = 365  # 1 year token validity per user request


# ------------------------------------------------------------------ encryption at rest for Exness API secrets and AI keys
def _fernet() -> Fernet:
    key = os.getenv("APP_SECRET")
    if not key:
        f = DATA_DIR / "secret.key"
        if not f.exists():
            f.write_bytes(Fernet.generate_key())
        key = f.read_bytes().decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


_F = _fernet()


def encrypt(text: str) -> str:
    return _F.encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    return _F.decrypt(token.encode()).decode()


def decrypt_or_plain(value: str) -> str:
    try:
        return decrypt(value)
    except (InvalidToken, ValueError):
        return value


# ------------------------------------------------------------------ password hashing (PBKDF2-HMAC-SHA256)
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2:sha256:100000${salt}${binascii.hexlify(key).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 3:
            return False
        salt, expected_hex = parts[1], parts[2]
        key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return hmac.compare_digest(binascii.hexlify(key).decode(), expected_hex)
    except Exception:
        return False


# ------------------------------------------------------------------ brute-force protection
MAX_FAILS, WINDOW, LOCK = 5, 15 * 60, 15 * 60
_fails: dict[str, list[float]] = {}
_locked: dict[str, float] = {}


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return (fwd.split(",")[0].strip() if fwd else None) or (request.client.host if request.client else "?")


def check_rate_limit(ip: str) -> None:
    now = time.time()
    if _locked.get(ip, 0) > now:
        mins = int((_locked[ip] - now) / 60) + 1
        raise HTTPException(429, f"Too many failed attempts. Try again in {mins} minutes.")


def record_login_failure(ip: str) -> None:
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < WINDOW] + [now]
    _fails[ip] = recent
    if len(recent) >= MAX_FAILS:
        _locked[ip] = now + LOCK
        _fails.pop(ip, None)
        log.warning("login locked for %s after %d failures", ip, MAX_FAILS)


def record_login_success(ip: str) -> None:
    _fails.pop(ip, None)
    _locked.pop(ip, None)


# ------------------------------------------------------------------ sessions (1-Year Validity)
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(user_id: int, days: int = SESSION_DAYS) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO sessions(token_hash, user_id, expires, created) VALUES(?, ?, ?, ?)",
        (_hash(token), user_id, db.now() + days * 86400, db.now()),
    )
    db.execute("DELETE FROM sessions WHERE expires < ?", (db.now(),))
    return token


def drop_session(token: str | None) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def get_session_user(token: str | None) -> dict | None:
    if not token:
        return None
    row = db.one(
        """
        SELECT s.user_id, s.expires, u.username
        FROM sessions s
        JOIN users u ON s.user_id = u.id
        WHERE s.token_hash = ?
        """,
        (_hash(token),),
    )
    if not row or row["expires"] <= db.now():
        return None
    return {"id": row["user_id"], "username": row["username"]}


def require_auth(request: Request) -> dict:
    user = get_session_user(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Please sign in")
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "Request blocked (CSRF protection)")
    return user


def ws_authed(ws: WebSocket) -> dict | None:
    origin = ws.headers.get("origin")
    if origin and urlparse(origin).netloc != ws.headers.get("host"):
        return None
    return get_session_user(ws.cookies.get(COOKIE))
