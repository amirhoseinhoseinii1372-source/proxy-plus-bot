#!/usr/bin/env python3
"""External-vantage network health checks for Proxy Plus.

This runs on GitHub Actions infrastructure, not on Iranian mobile/TD-LTE
connections. It is useful for checking target availability from the runner
and must not be interpreted as an in-country reachability measurement.
"""
import json
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TIMEOUT = 8
TARGETS = [
    {"name": "example.com", "url": "https://example.com/"},
    {"name": "Cloudflare trace", "url": "https://www.cloudflare.com/cdn-cgi/trace"},
    {"name": "Wikipedia", "url": "https://www.wikipedia.org/"},
    {"name": "NeverSSL HTTP", "url": "http://neverssl.com/"},
    {"name": "Digikala", "url": "https://www.digikala.com/"},
    {"name": "Aparat", "url": "https://www.aparat.com/"},
]

def check_dns(host):
    started = time.monotonic()
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return {"ok": True, "latency_ms": round((time.monotonic() - started) * 1000)}
    except Exception as exc:
        return {"ok": False, "latency_ms": round((time.monotonic() - started) * 1000),
                "error": type(exc).__name__}

def check_http(url):
    started = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": "ProxyPlus-NetworkMonitor/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            # Read a tiny amount only; no page content is stored.
            response.read(128)
            return {"ok": 200 <= response.status < 400, "status": response.status,
                    "latency_ms": round((time.monotonic() - started) * 1000)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code,
                "latency_ms": round((time.monotonic() - started) * 1000),
                "error": "HTTPError"}
    except Exception as exc:
        return {"ok": False, "latency_ms": round((time.monotonic() - started) * 1000),
                "error": type(exc).__name__}

def main():
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "vantage": "GitHub Actions hosted runner (outside the user's Iranian networks)",
        "warning": "This report does not measure reachability from Iran, Irancell mobile, or TD-LTE.",
        "checks": []
    }
    for target in TARGETS:
        host = target["url"].split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
        report["checks"].append({
            "name": target["name"],
            "host": host,
            "dns": check_dns(host),
            "http": check_http(target["url"]),
        })
    output = Path("network-report.json")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok = sum(1 for item in report["checks"] if item["http"]["ok"])
    print(f"External vantage: {ok}/{len(report['checks'])} HTTP targets reachable.")
    print(f"Report written to {output}")

if __name__ == "__main__":
    main()
