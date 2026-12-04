import hashlib
import json
import os
import random
import socket
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

SOURCE = "https://iwizard7.github.io/MTProxy_list/working.txt"
STATE = Path("state.json")
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = os.environ.get("TELEGRAM_CHANNEL", "@ProxyPlus_Free")
COUNT = 10
TCP_TIMEOUT = 3

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ProxyPlusBot/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")

def valid_link(line):
    line = line.strip()
    if line.startswith("https://t.me/proxy?"):
        line = "tg://proxy?" + line.split("?", 1)[1]
    if not line.startswith("tg://proxy?"):
        return None
    q = urllib.parse.parse_qs(urllib.parse.urlparse(line).query)
    if not all(q.get(k) for k in ("server", "port", "secret")):
        return None
    try:
        port = int(q["port"][0])
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    return line

def tcp_reachable(link):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    host, port = q["server"][0], int(q["port"][0])
    try:
        with socket.create_connection((host, port), timeout=TCP_TIMEOUT):
            return True
    except (OSError, ValueError):
        return False

def main():
    raw = get(SOURCE)
    links = list(dict.fromkeys(x for line in raw.splitlines() if (x := valid_link(line))))
    if not links:
        raise RuntimeError("No valid MTProto links were found; refusing to publish.")

    state = json.loads(STATE.read_text()) if STATE.exists() else {"recent": []}
    recent = set(state.get("recent", []))
    fresh = [x for x in links if hashlib.sha256(x.encode()).hexdigest() not in recent]
    if not fresh:
        raise RuntimeError("No new proxies are available; skipping this publication.")

    random.SystemRandom().shuffle(fresh)

    # Check TCP reachability only; this does not verify the MTProto handshake.
    with ThreadPoolExecutor(max_workers=40) as pool:
        results = list(pool.map(tcp_reachable, fresh))
    reachable = [link for link, ok in zip(fresh, results) if ok]
    if not reachable:
        raise RuntimeError("No new proxies passed the TCP reachability check; refusing to publish.")
    chosen = reachable[:COUNT]

    lines = ["<b>🚀 پروکسی‌های تلگرام | Proxy Plus</b>", "",
             "📡 پروکسی‌های جدید با پورت پاسخ‌گو (آزمایش اتصال TCP):", ""]
    for i, link in enumerate(chosen, 1):
        lines.append(f'{i}. <a href="{escape(link, quote=True)}">اتصال به پروکسی</a>')
    lines += ["", "🔄 بروزرسانی خودکار هر ۲ ساعت",
              "⚠️ تست TCP تضمین‌کننده اتصال موفق تلگرام نیست. پروکسی عمومی است؛ برای اطلاعات حساس استفاده نکنید."]
    payload = json.dumps({
        "chat_id": CHANNEL,
        "text": "\n".join(lines),
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")
    hashes = [hashlib.sha256(x.encode()).hexdigest() for x in chosen]
    state["recent"] = (state.get("recent", []) + hashes)[-100:]
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    print(f"Found {len(reachable)} new TCP-reachable proxies; published {len(chosen)}.")

if __name__ == "__main__":
    main()
