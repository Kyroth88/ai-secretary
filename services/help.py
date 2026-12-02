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
            "AI Secretary commands:\n\n"
            "• Add a task: describe the task and requested time in an email.\n"
            "• Review tasks: email `task list`, `my tasks`, or `pending tasks`.\n"
            "• Mark one or more tasks complete: send a line containing `DONE TASK-XXXXXXXX` "
            "(or `COMPLETE TASK-XXXXXXXX`). Add additional IDs separated by spaces or commas, "
            "for example `DONE TASK-12AB34CD TASK-56EF78AB`. This checks the Obsidian box "
            "(`[ ]` to `[x]`) and stops future reminders.\n"
            "• Remove one or more tasks permanently: send `REMOVE TASK-XXXXXXXX` and optionally "
            "additional IDs separated by spaces or commas. Removed entries are deleted from "
            "the Obsidian task file.\n\n"
            "Task IDs are shown in the task list and Monday summary. Management commands must "
            "be sent from the configured secretary email account.\n\n"
            "A Monday 9:30 AM summary lists outstanding tasks. Incomplete overdue tasks receive "
            "follow-up emails every two business days.\n\n"
            "---\nAI Secretary"
        )

        send_plain_reply(sender, subject, help_body)
        print(f"✅ Sent help guide to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing help request from {sender}: {err}")
        return False
