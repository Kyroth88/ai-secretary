import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import EMAIL_USER, EMAIL_PASS, SMTP_SERVER, SMTP_PORT

HELP_KEYWORDS = ["help", "what can you do", "commands", "options", "secretary info"]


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


def is_help_request(subject: str, body: str) -> bool:
    return (
        any(keyword in subject.lower() for keyword in HELP_KEYWORDS)
        or any(keyword in body.lower() for keyword in HELP_KEYWORDS)
    )


def handle(sender: str, subject: str, body: str) -> bool:
    if not is_help_request(subject, body):
        return False

    try:
        print(f"ℹ️ Processing Help Request from: {sender}")

        help_body = (
            "Hello!\n\n"
            "I am your AI Secretary. Here is what I can do for you:\n\n"
            "1. **Task Logging & Scheduling (Stream 1)**:\n"
            "   - Send an email with a task and a relative time.\n"
            "   - I log it to Obsidian and send a calendar invite.\n\n"
            "2. **Task Review (Stream 2)**:\n"
            "   - Send `task list`, `my tasks`, or `pending tasks`.\n\n"
            "3. **Help & Capabilities (Stream 3)**:\n"
            "   - Send `help` or `what can you do`.\n\n"
            "---\nAI Secretary"
        )

        send_plain_reply(sender, subject, help_body)
        print(f"✅ Sent help guide to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing help request from {sender}: {err}")
        return False
