# Contributing to Trendaq

Thanks for helping! Bug reports, ideas, docs fixes and code are all welcome.

## Reporting a bug or asking for a feature

1. Search the [issues](https://github.com/RehmanA33/ai-trading-terminal/issues) first, it may already be there.
2. Open a **New issue** and pick *Bug report* or *Feature request*.
3. For bugs, include what you did, what you expected, what happened, and the logs
   (`docker compose logs app --tail 100`).

**Never post API keys, secret keys, passwords or account numbers** in an issue, a log or a screenshot.
Security problems go to a private [security advisory](https://github.com/RehmanA33/ai-trading-terminal/security/advisories/new)
(see [SECURITY.md](SECURITY.md)).

## Sending code (pull request)

The `main` branch is protected: changes only come in through a reviewed pull request.

1. **Fork** the repository and clone your fork.
2. Create a branch: `git checkout -b fix/short-name`.
3. Make the change. Keep it focused on one thing.
4. Run the checks (the same ones CI runs):

   ```bash
   cd backend
   python -m pip install -r requirements.txt pyflakes
   python -m pyflakes app tests
   python -m unittest discover tests

   cd ../frontend
   npm ci
   npx tsc --noEmit
   npm run build
   ```

5. Commit with a clear message, push to your fork and open a **pull request** against `main`.
6. Fill in the PR template. The maintainer reviews it; CI must be green before it is merged.

## Code style

- Backend: Python 3.12+, FastAPI, type hints, small functions. Add a unit test in `backend/tests/` for strategy changes.
- Frontend: React + TypeScript (strict), Tailwind classes, TanStack Query for server data.
- UI text is short, plain English with standard trading terms (Buy, Sell, Stop loss, Take profit, BOS, FVG...).
- Don't commit `.env`, databases, keys or build output.

## Local setup

See [Local development](README.md#local-development) in the README.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
