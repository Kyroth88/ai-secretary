import html
import os
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import (
    EMAIL_USER,
    EMAIL_PASS,
    SMTP_SERVER,
    SMTP_PORT,
    OBSIDIAN_TASKS_PATH,
)
from services.scheduler import _read_and_identify_tasks, format_task_list

REVIEW_KEYWORDS = [
    "task list",
    "my tasks",
    "status check",
    "show tasks",
    "get tasks",
    "pending tasks",
    "review tasks",
    "list of tasks",
    "outstanding tasks",
]


def get_obsidian_tasks() -> str:
    if not os.path.exists(OBSIDIAN_TASKS_PATH):
        return "No tasks recorded yet."
    return format_task_list(_read_and_identify_tasks())


def _plain_text_from_html(content: str) -> str:
    """Create a readable plain-text alternative for HTML digest replies."""
    content = re.sub(r"(?i)<br\s*/?>|</div>|</h[1-6]>|</p>", "\n", content)
    content = re.sub(r"<[^>]+>", "", content)
    return html.unescape(content).strip()


def send_plain_reply(to_email: str, subject: str, body: str):
    msg = MIMEMultipart("alternative")
    msg["From"] = EMAIL_USER
    msg["To"] = to_email
    msg["Subject"] = (
        f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    )
    is_html = body.lstrip().lower().startswith("<!doctype html")
    plain_body = _plain_text_from_html(body) if is_html else body
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    if is_html:
        msg.attach(MIMEText(body, "html", "utf-8"))

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)


def is_review_request(subject: str, body: str) -> bool:
    request_text = f"{subject or ''}\n{body or ''}".casefold()
    return any(keyword in request_text for keyword in REVIEW_KEYWORDS)


def handle(sender: str, subject: str, body: str) -> bool:
    if not is_review_request(subject, body):
        return False

    try:
        print(f"🔍 Processing Task Review Request from: {sender}")
        current_tasks = get_obsidian_tasks()
        reply_body = f"Hello!<br><br>{current_tasks}<br><br>AI Secretary"

        send_plain_reply(sender, subject, reply_body)
        print(f"✅ Sent task list to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing review request from {sender}: {err}")
        return False
