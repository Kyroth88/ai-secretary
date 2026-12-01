import smtplib

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import *


KEYWORDS = [
    "help",
    "what can you do",
    "commands",
    "options",
    "secretary info"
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
        f"ℹ️ Processing Help Request "
        f"from: {sender}"
    )

    help_body = (
        "Hello!\n\n"
        "I am your AI Secretary.\n\n"
        "I can:\n"
        "- Create tasks\n"
        "- Schedule reminders\n"
        "- Create calendar invites\n"
        "- Return your task list\n"
        "- Provide help information\n\n"
        "---\nAI Secretary"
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
            help_body,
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
        f"✅ Help guide sent to {sender}"
    )

    return True
