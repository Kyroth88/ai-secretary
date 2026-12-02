from config import (
    smtplib,
    MIMEMultipart,
    MIMEText,
    EMAIL_USER,
    EMAIL_PASS,
    SMTP_SERVER,
    SMTP_PORT
)

# Keywords triggering Stream 3 (Help / Capabilities Guide)
HELP_KEYWORDS = [
    "help",
    "what can you do",
    "commands",
    "options",
    "secretary info"
]


def send_plain_reply(to_email: str, subject: str, body: str):
    """Sends plain text email response."""
    msg = MIMEMultipart()

    msg['From'] = EMAIL_USER
    msg['To'] = to_email
    msg['Subject'] = (
        f"Re: {subject}"
        if not subject.lower().startswith("re:")
        else subject
    )

    msg.attach(MIMEText(body, 'plain'))

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)


def is_help_request(subject: str, body: str) -> bool:
    return (
        any(kw in subject.lower() for kw in HELP_KEYWORDS)
        or
        any(kw in body.lower() for kw in HELP_KEYWORDS)
    )


def handle(sender: str, subject: str, body: str) -> bool:
    """
    Returns:
        True  -> message handled successfully
        False -> not a help request OR processing failed
    """

    if not is_help_request(subject, body):
        return False

    try:
        print(f"ℹ️ Processing Help Request from: {sender}")

        help_body = (
            "Hello!\n\n"
            "I am your AI Secretary. Here is what I can do for you:\n\n"
            "1. **Task Logging & Scheduling (Stream 1)**:\n"
            "   - Send an email with a task and a relative time (e.g., 'Remind me to review the CCDC 2 contract tomorrow at 2 PM').\n"
            "   - I will extract the task, adjust it to a valid weekday business slot (Mon–Fri, 9 AM–5 PM), log it to your Obsidian `Tasks.md` file, and email you back with an attached `.ics` calendar invite.\n\n"
            "2. **Task Review (Stream 2)**:\n"
            "   - Send an email with subjects or keywords like `task list`, `my tasks`, or `pending tasks`.\n"
            "   - I will reply with your current active and completed tasks directly from Obsidian.\n\n"
            "3. **Help & Capabilities (Stream 3)**:\n"
            "   - Send an email with `help` or `what can you do` to receive this overview.\n\n"
            "---\nAI Secretary"
        )

        send_plain_reply(sender, subject, help_body)

        print(f"✅ Sent help guide to: {sender}")

        return True

    except Exception as err:
        print(
            f"❌ Error processing help request "
            f"from {sender}: {err}"
        )
        return False
