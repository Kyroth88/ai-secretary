import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import EMAIL_USER, EMAIL_PASS, SMTP_SERVER, SMTP_PORT
from services.email_utils import extract_new_reply_text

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
    new_reply = extract_new_reply_text(body).casefold()
    subject_text = (subject or "").casefold()
    return any(keyword in subject_text or keyword in new_reply for keyword in HELP_KEYWORDS)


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
            "• Mark one or more tasks complete: send `DONE TASK-12345` or "
            "`COMPLETE TASK-12345`. You can include multiple task IDs separated "
            "by spaces or commas.\n"
            "• Permanently delete tasks: send `REMOVE TASK-12345`.\n\n"
            "Task commands must come from an address configured in ALLOWED_EMAILS.\n\n"
            "---\nAI Secretary"
        )

        send_plain_reply(sender, subject, help_body)
        print(f"✅ Sent help guide to: {sender}")
        return True

    except Exception as err:
        print(f"❌ Error processing help request from {sender}: {err}")
        return False
