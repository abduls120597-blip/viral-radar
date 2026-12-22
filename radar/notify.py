"""Notifications: Telegram (main) and email (optional backup)."""
import json
import os
import smtplib
import time
import urllib.error
import urllib.request
import uuid
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


class TelegramError(Exception):
    pass


def _post(url, data, headers, tries=4):
    for attempt in range(tries):
        try:
            return _post_once(url, data, headers)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) or attempt == tries - 1:
                raise TelegramError(f"could not reach Telegram: {e}") if not isinstance(e, urllib.error.HTTPError) else e
            time.sleep(3 * (attempt + 1))


def _post_once(url, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="ignore")
        try:
            desc = json.loads(body).get("description", body)
        except ValueError:
            desc = body
        hint = ""
        if e.code == 401:
            hint = " -> the bot token is wrong or was revoked: update TELEGRAM_BOT_TOKEN"
        elif "chat not found" in desc.lower():
            hint = " -> wrong TELEGRAM_CHAT_ID, or you haven't pressed Start in your bot yet"
        elif "blocked" in desc.lower():
            hint = " -> you blocked the bot; unblock it in Telegram"
        raise TelegramError(f"Telegram said {e.code}: {desc}{hint}") from None


def telegram(text, html_report=None, filename="radar-report.html"):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat):
        return "skipped (no Telegram secrets)"
    base = f"https://api.telegram.org/bot{token}/"
    payload = {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    try:
        _post(base + "sendMessage", json.dumps(payload).encode(), {"Content-Type": "application/json"})
    except TelegramError as e:
        if "parse" not in str(e).lower():
            raise
        # formatting problem: send the same text without formatting
        import re
        payload.pop("parse_mode")
        payload["text"] = re.sub(r"<[^>]+>", "", text).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        _post(base + "sendMessage", json.dumps(payload).encode(), {"Content-Type": "application/json"})
    if html_report:
        try:
            _send_doc(base, chat, html_report, filename)
        except Exception as e:
            return f"message sent, but the report file failed: {e}"
    return "sent"


def _send_doc(base, chat, html_report, filename):
    if True:
        b = uuid.uuid4().hex
        parts = [f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
                 f"--{b}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{filename}\"\r\n"
                 f"Content-Type: text/html\r\n\r\n".encode() + html_report.encode() + b"\r\n",
                 f"--{b}--\r\n".encode()]
        _post(base + "sendDocument", b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={b}"})


def email(subject, html_body):
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    pw = os.environ.get("SMTP_PASSWORD", "").strip()
    to = os.environ.get("EMAIL_TO", "").strip()
    if not (host and user and pw and to):
        return "skipped (no email secrets)"
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=30) as s:
        s.starttls()
        s.login(user, pw)
        s.sendmail(user, [to], msg.as_string())
    return "sent"
