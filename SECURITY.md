# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report it privately through GitHub:
[Security → Report a vulnerability](https://github.com/RehmanA33/ai-trading-terminal/security/advisories/new).

Include what is affected, how to reproduce it, and the impact. You will get a reply as soon as possible, and a fix
will be released before details are made public.

## Supported versions

Only the latest code on `main` gets security fixes.

## Running your own server safely

- Always serve Trendaq over HTTPS (the Docker setup does this with Caddy).
- Set `ALLOW_REGISTRATION=0` after creating your own users.
- Keep `APP_SECRET` (or `data/secret.key`) private and backed up; it decrypts the saved API secrets.
- Create Exness API keys only with the access you need, and delete keys you no longer use.
- Keep the server and Docker images updated: `git pull && docker compose up -d --build`.
