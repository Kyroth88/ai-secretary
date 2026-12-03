import os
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
]


def get_obsidian_tasks() -> str:
    if not os.path.exists(OBSIDIAN_TASKS_PATH):
        return "No tasks recorded yet."
    return format_task_list(_read_and_identify_tasks())


def send_plain_reply(to_email: str, subject: str, body: str):
    msg = MIMEMultipart()
    msg["From"] = EMAIL_USER
    msg["To"] = to_email
    msg["Subject"] = (
        f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    )
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)


def is_review_request(subject: str, body: str) -> bool:
    return (
        any(keyword in subject.lower() for keyword in REVIEW_KEYWORDS)
        or any(keyword in body.lower() for keyword in REVIEW_KEYWORDS)
    )


def handle(sender: str, subject: str, body: str) -> bool:
    if not is_review_request(subject, body):
        return False

    try:
        print(f"🔍 Processing Task Review Request from: {sender}")
        current_tasks = get_obsidian_tasks()
        reply_body = f"Hello!\n\n{current_tasks}\n\n---\nAI Secretary"

        send_plain_reply(sender, subject, reply_body)
        print(f"✅ Sent task list to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing review request from {sender}: {err}")
        return False
