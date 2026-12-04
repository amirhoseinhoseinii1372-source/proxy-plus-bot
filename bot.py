import hashlib
import json
import mimetypes
import os
import random
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import escape, unescape
from pathlib import Path

from bs4 import BeautifulSoup
from mtproxy_checker import CheckOptions, check_proxy

SOURCE = "https://iwizard7.github.io/MTProxy_list/working.txt"
CONTENT_SOURCE = "https://t.me/s/kafiha"
STATE = Path("state.json")
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = os.environ.get("TELEGRAM_CHANNEL", "@ProxyPlus_Free")
COUNT = 10
CHECK_CONNECT_TIMEOUT = 3.0
CHECK_RESPONSE_TIMEOUT = 4.0


def get_bytes(url, timeout=30):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; ProxyPlusBot/1.0)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def get_text(url):
    return get_bytes(url).decode("utf-8", errors="replace")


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


def mtproto_reachable(link):
    """Verify a real MTProxy handshake and Telegram resPQ response without login."""
    try:
        result = check_proxy(
            link,
            CheckOptions(
                mode="auto",
                connect_timeout=CHECK_CONNECT_TIMEOUT,
                response_timeout=CHECK_RESPONSE_TIMEOUT,
            ),
        )
        return (bool(result.ok), result.rtt_ms if result.ok else None)
    except Exception as exc:
        # Never log proxy URLs or secrets; only report a generic failed check.
        print(f"MTProto check failed safely: {type(exc).__name__}")
        return (False, None)


def clean_post_text(text):
    """Remove trailing channel handles, author signatures, and reaction-only lines."""
    lines = [line.strip() for line in (text or "").splitlines()]

    # Remove the channel handle and any author label immediately before it.
    for i, line in enumerate(lines):
        match = re.search(r"@kafiha\b", line, re.I)
        if match:
            prefix = line[:match.start()].rstrip()
            prefix = re.sub(r"\s+[A-Za-z][A-Za-z0-9_]{0,30}$", "", prefix).rstrip()
            lines = lines[:i] + ([prefix] if prefix else [])
            break

    # Remove the known signature shown in the sample post.
    while lines and lines[-1].casefold() == "the t":
        lines.pop()

    # Strip trailing reaction-only lines, without touching emojis in the post body.
    while lines:
        tail = lines[-1].strip()
        if not tail or re.fullmatch(r"[\W_]+", tail, re.UNICODE):
            lines.pop()
            continue
        break

    # Remove a trailing Latin-script author name (up to four words).
    if lines and re.fullmatch(
        r"[A-Za-z][A-Za-z0-9'’._-]*(?:\s+[A-Za-z][A-Za-z0-9'’._-]*){0,3}",
        lines[-1],
    ):
        lines.pop()
        while lines and (
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", lines[-1])
            or re.fullmatch(r"[\W_]+", lines[-1], re.UNICODE)
        ):
            lines.pop()

    return "\n".join(line for line in lines if line).strip()
def css_url(style):
    """Extract a URL from a CSS url(...) declaration."""
    if not style:
        return None
    match = re.search(r"url\((?:['\"])?(.*?)(?:['\"])?\)", style)
    return unescape(match.group(1).strip()) if match else None


def extract_public_posts(limit=40):
    """Read text and media exposed by Telegram's public web preview."""
    soup = BeautifulSoup(get_text(CONTENT_SOURCE), "html.parser")
    posts = []
    for node in soup.select("div.tgme_widget_message"):
        try:
            post_id = node.get("data-post") or ""
            if not post_id:
                continue
            text_node = node.select_one(".tgme_widget_message_text")
            caption = clean_post_text(text_node.get_text("\n", strip=True)) if text_node else ""

            media_url = None
            media_type = None

            # Detect video/GIF placeholders even when Telegram exposes no direct file URL.
            video_player = node.select_one(
                ".tgme_widget_message_video_player, "
                ".tgme_widget_message_videosticker, "
                ".js-videosticker_video, "
                ".tgme_widget_message_animation"
            )
            preview_text = node.get_text(" ", strip=True)
            has_video_placeholder = (
                "This media is not supported in your browser" in preview_text
                and re.search(r"\b\d{1,2}:\d{2}\b", preview_text)
            )
            if video_player or has_video_placeholder:
                media_type = "video"

            # Standard photo posts.
            photo = node.select_one(".tgme_widget_message_photo_wrap")
            if photo and media_type != "video":
                media_url = css_url(photo.get("style", ""))
                if media_url:
                    media_type = "photo"

            # Telegram web previews often store the actual MP4 URL on a
            # div/i named tgme_widget_message_video, not on a <video> tag.
            if not media_url and video_player:
                video_source = video_player.select_one(
                    ".tgme_widget_message_video[src], video[src], source[src], "
                    ".js-videosticker_video[src]"
                )
                if video_source:
                    media_url = video_source.get("src")
                    if media_url:
                        media_type = "video"

                # Keep video classified as video if only a poster is exposed.

            # Video stickers / animated media.
            if not media_url:
                sticker_video = node.select_one(
                    ".tgme_widget_message_videosticker .js-videosticker_video[src], "
                    ".js-videosticker_video[src]"
                )
                if sticker_video:
                    media_url = sticker_video.get("src")
                    if media_url:
                        media_type = "video"

            # Fallback for ordinary <video><source> markup.
            if not media_url:
                video = node.select_one("video[src], video source[src]")
                if video:
                    media_url = video.get("src")
                    if media_url:
                        media_type = "animation" if ".gif" in media_url.lower() else "video"

            # Inline image fallback, excluding channel/user avatars.
            if not media_url and media_type != "video":
                for img in node.select("img[src]"):
                    if img.find_parent(
                        class_=re.compile(
                            r"(user_photo|author_photo|reply|forwarded_from)"
                        )
                    ):
                        continue
                    media_url = img.get("src")
                    if media_url:
                        media_type = "photo"
                        break

            if not caption and not media_url:
                continue
            posts.append({
                "id": post_id,
                "text": caption,
                "media_url": media_url,
                "media_type": media_type,
                "source_url": "https://t.me/" + post_id,
            })
        except Exception as exc:
            print(f"Skipping unsupported public post: {exc}")
            continue
    return posts[-limit:]
_sent_requests = {}


def telegram_api_open(request, timeout, method):
    """Retry temporary connection resets before Telegram's HTTPS request completes."""
    for attempt in range(3):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError:
            # Telegram returned an HTTP response; preserve its explicit result.
            raise
        except urllib.error.URLError as exc:
            reason = exc.reason
            transient = isinstance(
                reason,
                (ConnectionResetError, TimeoutError, socket.timeout, socket.gaierror),
            )
            if not transient or attempt >= 2:
                raise
            wait = 2 ** (attempt + 1)
            print(
                f"Temporary Telegram network error for {method}; "
                f"retrying in {wait}s (attempt {attempt + 2}/3)."
            )
            time.sleep(wait)


def telegram_upload_from_url(method, payload, field, media_url):
    """Download media ourselves and upload it as multipart/form-data."""
    media = get_bytes(media_url, timeout=60)
    if not media:
        raise RuntimeError("Downloaded media is empty.")
    if len(media) > 50 * 1024 * 1024:
        raise RuntimeError("Downloaded media exceeds Telegram's 50 MB upload limit.")

    path = urllib.parse.urlparse(media_url).path
    filename = Path(path).name or ("video.mp4" if field == "video" else "animation.gif")
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    boundary = "----ProxyPlus" + hashlib.sha256(media).hexdigest()[:24]
    chunks = []

    def add_field(name, value):
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"),
            b"\r\n",
        ])

    for name, value in payload.items():
        if name != field:
            add_field(name, value)

    chunks.extend([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode(),
        f"Content-Type: {content_type}\r\n\r\n".encode(),
        media,
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with telegram_api_open(request, timeout=90, method=method) as response:
            result = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram upload failed for {method}: {exc.code} {body}") from exc
    if not result.get("ok"):
        raise RuntimeError(f"Telegram upload API error for {method}: {result}")
    return result


def telegram_call(method, payload):
    # Avoid sending the exact same payload twice during one workflow run.
    fingerprint = hashlib.sha256(
        (method + json.dumps(payload, sort_keys=True, ensure_ascii=False)).encode()
    ).hexdigest()
    if method in ("sendMessage", "sendPhoto", "sendVideo", "sendAnimation"):
        if fingerprint in _sent_requests:
            print(f"Skipped duplicate in-run Telegram send: {method}")
            return _sent_requests[fingerprint]

    data = json.dumps(payload).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=data,
        headers={"Content-Type": "application/json"},
    )

    # Telegram may rate-limit publishing. A 429 response is safe to retry
    # because Telegram explicitly rejected that request.
    for attempt in range(3):
        try:
            with telegram_api_open(request, timeout=45, method=method) as response:
                result = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                error = json.loads(body)
            except ValueError:
                error = {}
            if exc.code == 429 and attempt < 2:
                retry_after = int(error.get("parameters", {}).get("retry_after", 2))
                wait = min(max(retry_after, 1), 60)
                print(f"Telegram rate limit; retrying {method} in {wait}s (attempt {attempt + 2}/3).")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Telegram HTTP error for {method}: {exc.code} {body}") from exc

        if not result.get("ok"):
            error_code = result.get("error_code")
            if error_code == 429 and attempt < 2:
                retry_after = int(result.get("parameters", {}).get("retry_after", 2))
                wait = min(max(retry_after, 1), 60)
                print(f"Telegram rate limit; retrying {method} in {wait}s (attempt {attempt + 2}/3).")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Telegram API error for {method}: {result}")

        if method in ("sendMessage", "sendPhoto", "sendVideo", "sendAnimation"):
            _sent_requests[fingerprint] = result
        return result

    raise RuntimeError(f"Telegram request failed after retries: {method}")


def proxy_html(chosen):
    lines = ["", "<b>🔗 پروکسی‌های تلگرام | Proxy Plus</b>", ""]
    for i, link in enumerate(chosen, 1):
        lines.append(f'{i}. <a href="{escape(link, quote=True)}">اتصال به پروکسی</a>')
    lines += [
        "",
        "🥀 @ProxyPlus_Free",
    ]
    return "\n".join(lines)


def send_content_and_proxies(post, chosen):
    content = (post.get("text") or "").strip()
    proxies = proxy_html(chosen)
    text_content = escape(content) if content else "🌹"
    media_url = post.get("media_url")
    media_type = post.get("media_type")
    sent = []
    if media_type in ("video", "animation") and not media_url:
        raise RuntimeError("Selected video/GIF has no downloadable media URL.")
    if media_url and media_type in ("photo", "video", "animation"):
        method = {"photo": "sendPhoto", "video": "sendVideo", "animation": "sendAnimation"}[media_type]
        field = {"photo": "photo", "video": "video", "animation": "animation"}[media_type]
        payload = {"chat_id": CHANNEL, field: media_url}
        # Telegram supports captions for photos, videos, and animations.
        # Keep the cleaned source text attached to the media instead of dropping
        # it for video/GIF posts.
        if content:
            payload["caption"] = text_content[:950]
            payload["parse_mode"] = "HTML"
        try:
            if media_type in ("video", "animation"):
                # Download and upload locally; Telegram may reject remote preview URLs.
                media_result = telegram_upload_from_url(method, payload, field, media_url)
            else:
                media_result = telegram_call(method, payload)
            sent.append(media_result["result"])
        except Exception as exc:
            # If Telegram rejects media+caption, skip this entire media post.
            # The caller will choose a text-only source post instead.
            print(f"Skipping source media post safely: {type(exc).__name__}")
            return None
        proxy_result = telegram_call("sendMessage", {"chat_id": CHANNEL, "text": proxies.lstrip(), "parse_mode": "HTML", "disable_web_page_preview": True})
        sent.append(proxy_result["result"])
        return sent
    full_text = f"{text_content}\n\n{proxies.lstrip()}"
    result = telegram_call("sendMessage", {"chat_id": CHANNEL, "text": full_text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True})
    sent.append(result["result"])
    return sent

def main():
    raw = get_text(SOURCE)
    links = list(dict.fromkeys(
        x for line in raw.splitlines() if (x := valid_link(line))
    ))
    if not links:
        raise RuntimeError("No valid MTProto links were found; refusing to publish.")

    state = json.loads(STATE.read_text()) if STATE.exists() else {"recent": [], "recent_content": []}
    recent = set(state.get("recent", []))
    fresh = [
        x for x in links
        if hashlib.sha256(x.encode()).hexdigest() not in recent
    ]
    if not fresh:
        raise RuntimeError("No new proxies are available; skipping this publication.")

    random.SystemRandom().shuffle(fresh)
    with ThreadPoolExecutor(max_workers=25) as pool:
        results = list(pool.map(mtproto_reachable, fresh))
    checked = [
        (link, rtt_ms)
        for link, (ok, rtt_ms) in zip(fresh, results)
        if ok and rtt_ms is not None
    ]
    # Prefer the fastest proxies among those that completed a valid MTProto handshake.
    checked.sort(key=lambda item: item[1])
    reachable = [link for link, _ in checked]
    if not reachable:
        raise RuntimeError("No new proxies passed the MTProto protocol check; refusing to publish.")
    chosen = reachable[:COUNT]
    chosen_rtts = [rtt for _, rtt in checked[:COUNT]]

    posts = extract_public_posts()
    media_counts = {}
    for item in posts:
        if item.get("media_type"):
            media_counts[item["media_type"]] = media_counts.get(item["media_type"], 0) + 1
    print(
        f"Public preview scan: {len(posts)} posts; "
        f"media found: {media_counts or 'none'}."
    )
    recent_content = set(state.get("recent_content", []))
    unused_posts = [post for post in posts if post["id"] not in recent_content]

    # Prefer media posts only when they have both a caption and a downloadable
    # media URL. If Telegram rejects the combined media+caption upload, fall back
    # to a genuinely text-only post (no photo/video/GIF attachment).
    media_posts = [
        post for post in unused_posts
        if post.get("media_type") in ("photo", "video", "animation")
        and post.get("media_url")
        and bool((post.get("text") or "").strip())
    ]
    text_only_posts = [
        post for post in unused_posts
        if not post.get("media_type")
        and not post.get("media_url")
        and bool((post.get("text") or "").strip())
    ]
    # Keep the channel varied: when both kinds are available, randomly choose
    # between a captioned media post and a text-only post instead of always
    # preferring video/GIF/photo content.
    available_groups = []
    if media_posts:
        available_groups.append(media_posts)
    if text_only_posts:
        available_groups.append(text_only_posts)
    post = (
        random.SystemRandom().choice(random.SystemRandom().choice(available_groups))
        if available_groups else
        {"id": None, "text": "", "media_url": None, "media_type": None}
    )

    proxy_hashes = [hashlib.sha256(x.encode()).hexdigest() for x in chosen]
    published_batches = state.get("published_batches", {})
    sent_messages = []
    duplicate_status = "no duplicate batch found"
    rejected_media_post_id = None

    # Try media+caption first. On any failure, do not publish that media item;
    # choose a source post that has no attachment and publish its text instead.
    if post.get("media_type") and post.get("id"):
        media_batch_key = hashlib.sha256(json.dumps({"channel": CHANNEL, "post_id": post.get("id"), "proxy_hashes": proxy_hashes}, sort_keys=True).encode()).hexdigest()
        if media_batch_key in published_batches:
            print("Duplicate media publication batch detected; skipped sending it again.")
            duplicate_status = "duplicate batch skipped; no extra message sent"
        else:
            sent_messages = send_content_and_proxies(post, chosen)
            if sent_messages is None:
                rejected_media_post_id = post.get("id")
                post = random.SystemRandom().choice(text_only_posts) if text_only_posts else {
                    "id": None, "text": "", "media_url": None, "media_type": None
                }
                print("Media post rejected; falling back to a text-only source post.")
            else:
                published_batches[media_batch_key] = [
                    {"message_id": item.get("message_id"), "chat_id": item.get("chat", {}).get("id"), "date": item.get("date")}
                    for item in sent_messages if item.get("message_id") is not None
                ]

    batch_key = hashlib.sha256(json.dumps({"channel": CHANNEL, "post_id": post.get("id"), "proxy_hashes": proxy_hashes}, sort_keys=True).encode()).hexdigest()
    if not sent_messages:
        if batch_key in published_batches:
            print("Duplicate publication batch detected; skipped sending it again.")
            duplicate_status = "duplicate batch skipped; no extra message sent"
        else:
            sent_messages = send_content_and_proxies(post, chosen)
            if sent_messages is None:
                raise RuntimeError("Could not publish selected text-only post.")
            published_batches[batch_key] = [
                {"message_id": item.get("message_id"), "chat_id": item.get("chat", {}).get("id"), "date": item.get("date")}
                for item in sent_messages if item.get("message_id") is not None
            ]

    if len(published_batches) > 100:
        for old_key in list(published_batches)[:-100]:
            published_batches.pop(old_key, None)
    state["published_batches"] = published_batches
    state["recent"] = (state.get("recent", []) + proxy_hashes)[-100:]
    used_content_ids = [
        content_id for content_id in (rejected_media_post_id, post.get("id"))
        if content_id
    ]
    if used_content_ids:
        state["recent_content"] = (state.get("recent_content", []) + used_content_ids)[-12:]
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    content_note = (
        "بدون محتوای منبع"
        if not post.get("id")
        else ("همراه با رسانه" if post.get("media_type") else "همراه با متن")
    )
    summary_lines = [
        "## Proxy Plus — گزارش اجرای ربات",
        "",
        "| شاخص | مقدار |",
        "|---|---:|",
        f"| کل لینک‌های معتبر دریافت‌شده | {len(links)} |",
        f"| پروکسی‌های تکراریِ اخیر | {len(links) - len(fresh)} |",
        f"| پروکسی‌های جدید بررسی‌شده | {len(fresh)} |",
        f"| پروکسی‌های تأییدشده با پاسخ واقعی MTProto | {len(reachable)} |",
        f"| پروکسی‌های ردشده در آزمون MTProto | {len(fresh) - len(reachable)} |",
        f"| میانگین زمان پاسخ پروکسی‌های منتخب | {sum(chosen_rtts) / len(chosen_rtts):.0f} میلی‌ثانیه |",
        f"| سریع‌ترین زمان پاسخ | {min(chosen_rtts):.0f} میلی‌ثانیه |",
        f"| پروکسی‌های منتشرشده | {len(chosen)} |",
        f"| پست‌های عمومی بررسی‌شده | {len(posts)} |",
        f"| نوع محتوای منتشرشده | {post['media_type'] or 'text'} |",
        f"| وضعیت کنترل تکرار | {duplicate_status} |",
        f"| تعداد شناسه پیام‌های ثبت‌شده | {len(sent_messages)} |",
        "",
        f"وضعیت: انتشار موفق — {content_note}.",
        "",
        "> آزمون MTProto با دست‌دهی پروکسی و دریافت پاسخ معتبر resPQ از تلگرام انجام می‌شود؛ بدون ورود به حساب کاربری.",
    ]
    summary = "\n".join(summary_lines) + "\n"
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as report:
            report.write(summary)
    print(summary)
    print(
        f"Published {len(chosen)} new MTProto-verified proxies {content_note} "
        f"(media={post['media_type'] or 'text'})."
    )


if __name__ == "__main__":
    main()
