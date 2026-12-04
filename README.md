# Proxy Plus Telegram Bot

Automatically publishes a small set of public MTProto proxy links to `@ProxyPlus_Free` every two hours using GitHub Actions.

## Required repository secrets

In **Settings → Secrets and variables → Actions**, add:

- `TELEGRAM_BOT_TOKEN`: the fresh token from BotFather (never commit it).
- `TELEGRAM_CHANNEL`: `@ProxyPlus_Free`.

The bot must be an administrator of the channel with permission to post messages.

## Run

Open **Actions → Publish Telegram proxies → Run workflow** to test manually. Scheduled runs use UTC cron and GitHub may delay them.

The publisher reads the upstream `working.txt` list, removes malformed/duplicate links, and remembers recently published links in `state.json`. The upstream list reports proxies that passed its own MTProto health check; this project does not independently handshake each proxy.

Public proxies are operated by third parties. They may log connection metadata or stop working; do not use them for sensitive traffic.
