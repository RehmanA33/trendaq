import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR = Path(os.getenv("STATIC_DIR", BASE_DIR / "static"))

# Broker server clock offset from UTC in hours (Exness = 0).
SERVER_UTC_OFFSET = float(os.getenv("SERVER_UTC_OFFSET", "0"))

COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "365"))

# Set to 0 after creating your own user to stop strangers registering on a public server.
ALLOW_REGISTRATION = os.getenv("ALLOW_REGISTRATION", "1") == "1"

# AI: every user sets their own Groq or OpenRouter key and model in Settings (analysis/ai.py); no server key.
# Each user switches their own auto analysis on / off; AI_WORKER_MINUTES is its interval (default 5).
AI_WORKER_MINUTES = float(os.getenv("AI_WORKER_MINUTES", "0") or 0)

# Redis cache URL (e.g. redis://redis:6379/0 or redis://127.0.0.1:6379/0)
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

