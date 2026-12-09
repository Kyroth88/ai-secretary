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
    """Create a readable plain-text alternative for an HTML email body."""
    content = re.sub(r"(?i)<br\s*/?>|</div>|</h[1-6]>|</p>|</tr>", "\n", content)
    content = re.sub(r"(?i)</td>", "  ", content)
    content = re.sub(r"<[^>]+>", "", content)
    return html.unescape(content).strip()


def _is_html_body(body: str) -> bool:
    """Detect HTML documents and fragments without requiring a doctype prefix."""
    return bool(re.search(r"(?is)<(?:!doctype\s+html|html\b|body\b|div\b|h[1-6]\b)", body or ""))


def send_plain_reply(to_email: str, subject: str, body: str):
    """Send a multipart email, preserving HTML markup in its text/html part."""
    if not to_email:
        raise ValueError("A recipient email address is required")
    subject = (subject or "Task List").strip()
    body = body or ""

    msg = MIMEMultipart("alternative")
    msg["From"] = EMAIL_USER
    msg["To"] = to_email
    msg["Subject"] = (
        f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    )

    if _is_html_body(body):
        # Do not escape the HTML document: the HTML alternative must contain the
        # original tags, while the plain-text alternative is for fallback clients.
        msg.attach(MIMEText(_plain_text_from_html(body), "plain", "utf-8"))
        msg.attach(MIMEText(body, "html", "utf-8"))
    else:
        msg.attach(MIMEText(body, "plain", "utf-8"))

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)


def is_review_request(subject: str | None, body: str | None) -> bool:
    request_text = f"{subject or ''}\n{body or ''}".casefold()
    return any(keyword in request_text for keyword in REVIEW_KEYWORDS)


def handle(sender: str | None, subject: str | None, body: str | None) -> bool:
    if not is_review_request(subject, body):
        return False

    sender = (sender or "").strip()
    subject = (subject or "Task List").strip()
    if not sender:
        print("❌ Cannot send task review: sender address is missing")
        # Claim review requests with incomplete metadata to keep the event
        # fallback from interpreting them as new calendar tasks.
        return True

    try:
        print(f"🔍 Processing Task Review Request from: {sender}")
        current_tasks = get_obsidian_tasks()
        if _is_html_body(current_tasks):
            # Keep the generated dashboard raw. Greeting is included in the HTML
            # fragment; send_plain_reply sends the entire body as text/html.
            reply_body = f"<p>Hello!</p>{current_tasks}"
        else:
            reply_body = f"Hello!\n\n{current_tasks}\n\nAI Secretary"

        send_plain_reply(sender, subject, reply_body)
        print(f"✅ Sent task list to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing review request from {sender}: {err}")
        return False
