from config import (
    os,
    smtplib,
    MIMEMultipart,
    MIMEText,
    EMAIL_USER,
    EMAIL_PASS,
    SMTP_SERVER,
    SMTP_PORT,
    OBSIDIAN_TASKS_PATH
)

# Keywords triggering Stream 2 (Task Review)
REVIEW_KEYWORDS = [
    "task list",
    "my tasks",
    "status check",
    "show tasks",
    "get tasks",
    "pending tasks"
]


def get_obsidian_tasks() -> str:
    """Reads and returns all active/completed tasks logged in Obsidian."""
    if not os.path.exists(OBSIDIAN_TASKS_PATH):
        return "No tasks recorded yet."

    with open(OBSIDIAN_TASKS_PATH, "r") as f:
        content = f.read().strip()

    return (
        content
        if content
        else "Task list is currently empty."
    )


def send_plain_reply(
    to_email: str,
    subject: str,
    body: str
):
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


def is_review_request(
    subject: str,
    body: str
) -> bool:

    return (
        any(
            kw in subject.lower()
            for kw in REVIEW_KEYWORDS
        )
        or
        any(
            kw in body.lower()
            for kw in REVIEW_KEYWORDS
        )
    )


def handle(
    sender: str,
    subject: str,
    body: str
) -> bool:
    """
    Returns:
        True  -> successfully handled
        False -> not a review request or failed
    """

    if not is_review_request(
        subject,
        body
    ):
        return False

    try:
        print(
            f"🔍 Processing Task Review Request from: "
            f"{sender}"
        )

        current_tasks = get_obsidian_tasks()

        reply_body = (
            f"Hello!\n\n"
            f"Here is your current task log from Obsidian:\n\n"
            f"{current_tasks}\n\n"
            f"---\nAI Secretary"
        )

        send_plain_reply(
            sender,
            subject,
            reply_body
        )

        print(
            f"✅ Sent task list to: "
            f"{sender}"
        )

        return True

    except Exception as err:

        print(
            f"❌ Error processing review request "
            f"from {sender}: {err}"
        )

        return False
