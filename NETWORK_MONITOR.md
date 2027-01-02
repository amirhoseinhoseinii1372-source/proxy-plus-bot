# Proxy Plus network monitor

This branch adds an **external-vantage** network monitor. GitHub Actions checks DNS resolution and HTTP/HTTPS reachability for a small set of public destinations and stores a JSON report as a workflow artifact.

## Important limitation

The checks run on GitHub-hosted infrastructure, not on an Irancell SIM or TD-LTE connection inside Iran. They can show whether a destination is reachable from the GitHub runner, but cannot prove that the same destination is reachable from a user's phone in Iran. In-country measurements require a probe that the user runs on their own network or trusted probes physically hosted inside the relevant networks.

## Run

1. Open **Actions → Proxy Plus Network Monitor**.
2. Select **Run workflow**.
3. Open the completed run and download the **proxy-plus-network-report** artifact.

The workflow also runs hourly. Reports are retained for 14 days. It does not read Telegram secrets, publish to a channel, or modify `state.json`.

## Checked destinations

- example.com (HTTPS)
- Cloudflare trace (HTTPS)
- Wikipedia (HTTPS)
- NeverSSL (HTTP)
- Digikala (HTTPS)
- Aparat (HTTPS)

Only status, timing, and generic error types are recorded. Response bodies and resolved IP addresses are not stored.
