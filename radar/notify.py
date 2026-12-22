"""Notifications: Telegram (main) and email (optional backup)."""
import json
import os
import smtplib
import urllib.request
import uuid
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def _post(url, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def telegram(text, html_report=None, filename="radar-report.html"):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat):
        return "skipped (no Telegram secrets)"
    base = f"https://api.telegram.org/bot{token}/"
    _post(base + "sendMessage",
          json.dumps({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}).encode(),
          {"Content-Type": "application/json"})
    if html_report:
        b = uuid.uuid4().hex
        parts = [f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
                 f"--{b}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{filename}\"\r\n"
                 f"Content-Type: text/html\r\n\r\n".encode() + html_report.encode() + b"\r\n",
                 f"--{b}--\r\n".encode()]
        _post(base + "sendDocument", b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={b}"})
    return "sent"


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
