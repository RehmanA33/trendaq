# Trendaq

> [!WARNING]
> **Not financial advice.** Trendaq is a decision-support tool, not a trading bot. It never places trades on its own:
> you place every order, and the AI's entry, stop loss and take profit are suggestions only. Trading forex, gold and
> CFDs carries a high risk of losing money, and AI answers can be wrong. Test on a demo account first.

**Open-source, self-hosted AI trading terminal for Exness accounts.**
Trade from the browser through the official Exness Trader API (no MT5 install), and get an AI trade plan
for any symbol, based on ICT / Smart Money Concepts, using your own free Groq or OpenRouter key.

**Who it is for:** traders who already know price action and SMC / ICT (around 6+ months of experience) and want
trend, structure, liquidity, news and the economic calendar in one place. Trendaq does the reading, you make the call.
It is not for beginners looking for a "buy / sell button" or guaranteed profit.

[![CI](https://github.com/RehmanA33/ai-trading-terminal/actions/workflows/ci.yml/badge.svg)](https://github.com/RehmanA33/ai-trading-terminal/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

▶️ **Live demo (sample data, no sign-up):** https://rehmana33.github.io/ai-trading-terminal/demo/<br>
📖 **User manual:** https://rehmana33.github.io/ai-trading-terminal/

![Trendaq terminal with the AI signal panel](docs/img/terminal.png)

---

## Features

- **Trading terminal**: live prices, candlestick chart, watchlist, symbol search (`Ctrl + K`).
- **Orders**: Buy / Sell at market or pending (limit / stop), with **TP / SL in dollars**. The backend turns
  dollars into prices and re-anchors them to the real fill price. Margin is checked before sending.
- **Positions & history**: open positions with live P/L, close or edit TP / SL, closed-trade history.
- **AI analysis** for the selected symbol, timeframe and $ target:
  - Code collects the facts: multi-timeframe trend and dealing range, liquidity sweeps, CHoCH / BOS, FVG / order
    blocks, today's range, economic calendar and news, and a chart image.
  - One AI call reads them and gives a final call: **BUY / SELL** (market or pending), **TRAP WATCH** or **WAIT**,
    with its own stop loss and take profit.
  - Hard safety limits in code: no new trade with a high-impact event within 30 minutes, SL / TP on the right
    side, risk : reward at least 1 : 1.
  - Short memory of earlier decisions so the AI does not flip every few minutes.
- **Auto analysis**: optional background analysis of your watchlist every few minutes, on your own key.
- **Multi-user**: every user adds their own Exness API key and AI key. Keys are encrypted at rest.
- **Light footprint**: one FastAPI process + SQLite + Redis (optional). Runs on a small VPS.

## Screenshots

| AI market view | AI setup view |
|---|---|
| ![Market tab: where price is today and news impact](docs/img/ai-market.png) | ![Setup tab: draw on liquidity, sweep + displacement checklist](docs/img/ai-setup.png) |

| Connect an Exness account | Mobile |
|---|---|
| ![Accounts sheet with the API key guide](docs/img/connect-account.png) | <img src="docs/img/mobile.png" alt="Mobile layout" width="260"> |

<sub>Screenshots use demo data.</sub>

## How it works

```
Browser ──HTTPS──> Caddy ──> app (FastAPI + built React) ──signed REST + WebSocket──> Exness Trader API
                               ├─ SQLite  (users, accounts, settings, AI memory, signals)
                               ├─ Redis   (cache; falls back to memory)
                               └─ Groq / OpenRouter (each user's own key)
```

## Quick start (Docker)

You need a Linux server (or your PC) with [Docker](https://docs.docker.com/engine/install/) and ports 80 / 443 open.

```bash
git clone https://github.com/RehmanA33/ai-trading-terminal.git
cd ai-trading-terminal
cp .env.example .env      # then edit DOMAIN (and APP_SECRET)
docker compose up -d --build
```

Open `https://<your DOMAIN>`, click **Create Account**, then add your Exness account in the side menu.

- **No domain?** Use your server IP with [sslip.io](https://sslip.io): IP `203.0.113.10` → `DOMAIN=203-0-113-10.sslip.io`.
  Caddy gets a real HTTPS certificate for it automatically.
- **On your own PC**: `DOMAIN=localhost` (the browser will warn about Caddy's local certificate once).
- After creating your own user, set `ALLOW_REGISTRATION=0` in `.env` and run `docker compose up -d` again,
  so strangers cannot register on your server.

Update later with `git pull && docker compose up -d --build`. Data lives in the `app_data` Docker volume.

### Configuration (`.env`)

| Variable | Default | What it does |
|---|---|---|
| `DOMAIN` | (required for Docker) | Hostname Caddy serves and gets the HTTPS certificate for |
| `APP_SECRET` | auto-created in `data/secret.key` | Fernet key that encrypts saved API secrets. Never change it after accounts are saved |
| `ALLOW_REGISTRATION` | `1` | `0` closes the *Create Account* form |
| `AI_WORKER_MINUTES` | `5` | Interval of the auto analysis |
| `SERVER_UTC_OFFSET` | `0` | Broker server clock offset from UTC in hours (Exness = 0) |
| `SESSION_DAYS` | `365` | How long a login stays valid |
| `REDIS_URL` | `redis://redis:6379/0` | Cache; without Redis the app uses memory |

## What you need

1. **Exness API key**: [Exness Personal Area](https://my.exness.com) → Profile → **API management** → **New API key**,
   type *Trading*, pick the trading account. Copy the **API key** (`exnsk-…`) and the **Secret key** (shown only once).
   The Account ID is the number of that trading account. Needs a fully verified (KYC) Exness profile. Demo and real
   accounts both work.
2. **AI key** (free): [Groq](https://console.groq.com/keys) (`gsk_…`) or [OpenRouter](https://openrouter.ai/keys)
   (`sk-or-v1-…`). Paste it in *Settings → AI Model*.

Step-by-step screens are in the [user manual](https://rehmana33.github.io/ai-trading-terminal/).

## Local development

Requirements: Python 3.12+ and Node.js 22+.

```bash
# backend (http://127.0.0.1:8000)
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
.venv/bin/python -m uvicorn app.main:app --reload --port 8000

# frontend (http://localhost:5173, proxies /api to the backend)
cd frontend
npm ci
npm run dev
```

Redis is optional locally. To serve the built UI from the backend instead, run `npm run build` (output goes to
`backend/static`) and open http://127.0.0.1:8000.

Checks (the same as CI):

```bash
cd backend && python -m pyflakes app tests && python -m unittest discover tests
cd frontend && npx tsc --noEmit && npm run build
```

## Project layout

| Path | What |
|---|---|
| `backend/app/main.py`, `routes.py` | FastAPI app, REST + WebSocket API |
| `backend/app/security.py`, `db.py`, `cache.py` | Auth, CSRF, encryption, SQLite, cache |
| `backend/app/exness/client.py` | Exness Trader API client: signed requests, live ticks, orders |
| `backend/app/exness/manager.py` | Keeps every account connected and streams prices to the browser |
| `backend/app/analysis/` | Strategy facts (`horizon`, `smc`, `context`, `news`, `chart`), the AI call (`prompt`, `ai`), `engine`, `memory`, `signals`, `worker` |
| `backend/tests/` | Unit tests for the strategy rules |
| `frontend/src/` | React 19 + Vite + Tailwind v4 + TanStack Query + lightweight-charts |
| `docs/` | The user manual (GitHub Pages) |

## Security

- Exness secrets and AI keys are encrypted at rest with `APP_SECRET`; every Exness request is signed with the user's own key.
- HttpOnly session cookie, login lock after 5 wrong attempts per IP (15 minutes).
- Writes need a same-site header (CSRF protection); WebSockets check the origin.
- Run it behind HTTPS (the Docker setup does this with Caddy).

Found a security problem? Please open a private
[security advisory](https://github.com/RehmanA33/ai-trading-terminal/security/advisories/new) instead of a public issue.

## Contributing

Issues and pull requests are welcome. `main` is protected, so code comes in through a pull request from your fork.
Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Disclaimer

Trendaq is a decision-support tool, **not financial advice** and not an auto-trading bot. It never opens or closes
trades by itself; every entry, stop loss and take profit it shows is a suggestion, and you decide and place every order.
Trading forex, gold and CFDs carries a high risk of losing money. AI answers can be wrong, and past results do not
guarantee future results. Test on a **demo account** first and use it at your own risk.
This project is not affiliated with or endorsed by Exness, Groq or OpenRouter.

## License

[MIT](LICENSE)
