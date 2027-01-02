#!/usr/bin/env python3
"""Proxy Plus on-device network probe for Android/Termux.

Run on the phone whose connection you want to measure.
Uses only Python's standard library. Does not upload results anywhere.
"""
import json
import socket
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

TIMEOUT = 8
TARGETS = [
    ("Cloudflare", "https://www.cloudflare.com/cdn-cgi/trace"),
    ("Google", "https://www.google.com/generate_204"),
    ("Wikipedia", "https://www.wikipedia.org/"),
    ("Digikala", "https://www.digikala.com/"),
    ("Aparat", "https://www.aparat.com/"),
    ("Bale", "https://web.bale.ai/"),
    ("NeverSSL HTTP", "http://neverssl.com/"),
]

def dns_check(host):
    start = time.monotonic()
    try:
        answers = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        ips = sorted({item[4][0] for item in answers})
        return {"ok": True, "latency_ms": round((time.monotonic()-start)*1000), "addresses_count": len(ips)}
    except Exception as exc:
        return {"ok": False, "latency_ms": round((time.monotonic()-start)*1000), "error": type(exc).__name__}

def http_check(url):
    start = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": "ProxyPlus-AndroidProbe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            res.read(128)
            return {"ok": 200 <= res.status < 400, "status": res.status,
                    "latency_ms": round((time.monotonic()-start)*1000)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code,
                "latency_ms": round((time.monotonic()-start)*1000), "error": "HTTPError"}
    except Exception as exc:
        return {"ok": False, "latency_ms": round((time.monotonic()-start)*1000),
                "error": type(exc).__name__}

def main():
    print("Proxy Plus - Android on-device network probe")
    print("Run this on the phone and network you want to test.")
    network = input("Network label (e.g. Irancell mobile / Irancell TD-LTE): ").strip() or "unspecified"
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "vantage": "user Android device",
        "network_label": network,
        "warning": "Results describe this phone's current connection at test time.",
        "checks": []
    }
    for name, url in TARGETS:
        host = url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
        print(f"Testing {name} ...", flush=True)
        report["checks"].append({
            "name": name, "host": host,
            "dns": dns_check(host), "http": http_check(url)
        })
    path = Path("proxy-plus-android-report.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\nSummary")
    for item in report["checks"]:
        dns = "DNS OK" if item["dns"]["ok"] else "DNS FAIL"
        http = item["http"]
        status = f"HTTP {http['status']}" if "status" in http else http.get("error", "failed")
        print(f"- {item['name']}: {dns}; {status}; {http['latency_ms']} ms")
    print(f"\nReport saved: {path.resolve()}")
    print("Nothing was uploaded. Share the JSON file here for analysis.")

if __name__ == "__main__":
    main()
