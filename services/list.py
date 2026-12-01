import os
import smtplib

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import *


KEYWORDS = [
    "task list",
    "my tasks",
    "status check",
    "show tasks",
    "get tasks",
    "pending tasks"
]


def handle(
    sender,
    subject,
    body
):

    if not (
        any(
            kw in subject.lower()
            for kw in KEYWORDS
        )
        or
        any(
            kw in body.lower()
            for kw in KEYWORDS
        )
    ):
        return False

    print(
        f"🔍 Processing Task Review "
        f"from: {sender}"
    )

    if not os.path.exists(
        OBSIDIAN_TASKS_PATH
    ):
        current_tasks = (
            "No tasks recorded yet."
        )

    else:

        with open(
            OBSIDIAN_TASKS_PATH,
            "r"
        ) as f:

            current_tasks = (
                f.read().strip()
            )

        if not current_tasks:

            current_tasks = (
                "Task list is currently empty."
            )

    reply_body = (
        f"Hello!\n\n"
        f"Here is your current task log:\n\n"
        f"{current_tasks}\n\n"
        f"---\nAI Secretary"
    )

    msg = MIMEMultipart()

    msg["From"] = EMAIL_USER
    msg["To"] = sender
    msg["Subject"] = (
        f"Re: {subject}"
        if not subject.lower().startswith("re:")
        else subject
    )

    msg.attach(
        MIMEText(
            reply_body,
            "plain"
        )
    )

    with smtplib.SMTP(
        SMTP_SERVER,
        SMTP_PORT
    ) as server:

        server.starttls()

        server.login(
            EMAIL_USER,
            EMAIL_PASS
        )

        server.send_message(msg)

    print(
        f"✅ Task list sent to {sender}"
    )

    return True
