import json
import os
import re
import smtplib
import time
import uuid
from datetime import datetime, timedelta, time as dtime
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr

from config import (
    LOCAL_TZ,
    TZ_NAME,
    EMAIL_USER,
    EMAIL_PASS,
    SMTP_SERVER,
    SMTP_PORT,
    OBSIDIAN_TASKS_PATH,
    GEMINI_MODEL,
    client,
    HAS_FILELOCK,
)
from services.email_utils import extract_new_reply_text

if HAS_FILELOCK:
    from filelock import FileLock


def calculate_business_slot(target_dt: datetime) -> datetime:
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=LOCAL_TZ)

    if target_dt.weekday() == 5:
        target_dt = datetime.combine(
            (target_dt + timedelta(days=2)).date(), dtime(9, 0), tzinfo=LOCAL_TZ
        )
    elif target_dt.weekday() == 6:
        target_dt = datetime.combine(
            (target_dt + timedelta(days=1)).date(), dtime(9, 0), tzinfo=LOCAL_TZ
        )
    elif target_dt.hour >= 17:
        next_day = target_dt + timedelta(days=1)
        return calculate_business_slot(
            datetime.combine(next_day.date(), dtime(9, 0), tzinfo=LOCAL_TZ)
        )

    if target_dt.hour < 9:
        target_dt = datetime.combine(target_dt.date(), dtime(9, 0), tzinfo=LOCAL_TZ)

    return target_dt


def create_ics_content(summary: str, start_dt: datetime, duration_minutes: int = 30) -> str:
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=LOCAL_TZ)

    end_dt = start_dt + timedelta(minutes=duration_minutes)
    fmt = "%Y%m%dT%H%M%S"
    dtstamp = datetime.now(LOCAL_TZ).strftime("%Y%m%dT%H%M%SZ")

    return f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//AI Secretary//EN
METHOD:REQUEST
BEGIN:VEVENT
UID:ai-sec-{int(time.time())}@secretary.local
DTSTAMP:{dtstamp}
ORGANIZER;CN=AI Secretary:mailto:{EMAIL_USER}
DTSTART;TZID={TZ_NAME}:{start_dt.strftime(fmt)}
DTEND;TZID={TZ_NAME}:{end_dt.strftime(fmt)}
SUMMARY:{summary}
DESCRIPTION:Follow-up reminder set by your AI Secretary.
STATUS:CONFIRMED
END:VEVENT
END:VCALENDAR"""


def append_to_obsidian(
    task_text: str,
    original_requested_dt: str,
    scheduled_dt: str,
    owner_email: str | None = None,
):
    task_id = f"TASK-{uuid.uuid4().hex[:8].upper()}"
    owner_metadata = f" ✉️ {owner_email}" if owner_email else ""
    markdown_entry = (
        f"- [ ] {task_text} 📅 {scheduled_dt} "
        f"⏱️ Requested: {original_requested_dt} 🆔 {task_id}{owner_metadata}\n"
    )

    os.makedirs(os.path.dirname(OBSIDIAN_TASKS_PATH), exist_ok=True)

    if HAS_FILELOCK:
        with FileLock(OBSIDIAN_TASKS_PATH + ".lock", timeout=10):
            with open(OBSIDIAN_TASKS_PATH, "a", encoding="utf-8") as task_file:
                task_file.write(markdown_entry)
        return

    for _ in range(5):
        try:
            with open(OBSIDIAN_TASKS_PATH, "a", encoding="utf-8") as task_file:
                task_file.write(markdown_entry)
            return
        except IOError:
            time.sleep(0.5)


def send_reply_with_ics(to_email: str, subject: str, body: str, ics_data: str):
    msg = MIMEMultipart()
    msg["From"] = EMAIL_USER
    msg["To"] = to_email
    msg["Subject"] = (
        f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    )
    msg.attach(MIMEText(body, "plain"))

    part = MIMEBase("text", "calendar", method="REQUEST", name="invite.ics")
    part.set_payload(ics_data.encode("utf-8"))
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", 'attachment; filename="invite.ics"')
    msg.attach(part)

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)


def _is_non_task_message(subject: str, body: str) -> bool:
    """Route help, review, and command requests away from task scheduling."""
    text = f"{subject or ''}\n{extract_new_reply_text(body or '')}".casefold()

    help_patterns = (
        r"\bhelp\b", r"what can you do", r"\bcommands\b", r"\boptions\b",
        r"secretary info",
    )
    review_patterns = (
        r"\btask\s+list\b", r"\bmy\s+tasks\b", r"\bshow\s+(?:my\s+)?tasks\b",
        r"\bget\s+(?:my\s+)?tasks\b", r"\bpending\s+tasks\b",
        r"\bstatus\s+check\b", r"send\s+(?:me\s+)?(?:my\s+|the\s+)?task\s+list",
    )
    command_patterns = (
        r"\bdone\b\s+TASK-[A-F0-9]{8}\b",
        r"\bcomplete\b\s+TASK-[A-F0-9]{8}\b",
        r"\bremove\b\s+TASK-[A-F0-9]{8}\b",
    )

    return (
        any(re.search(pattern, text, re.IGNORECASE) for pattern in help_patterns)
        or any(re.search(pattern, text, re.IGNORECASE) for pattern in review_patterns)
        or any(re.search(pattern, text, re.IGNORECASE) for pattern in command_patterns)
    )


def handle(sender: str, subject: str, body: str) -> bool:
    # This is the final fallback, not a classifier for every incoming email.
    if _is_non_task_message(subject, body):
        print("↪️ Event handler skipped a help, review, or command request")
        return True

    try:
        print(f"📩 Checking whether message from {sender} requests a scheduled task")
        now_str = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
        email_text = extract_new_reply_text(body or "")

        prompt = f"""
Determine whether the email is an explicit request to create and schedule a task.
Do not create a task for questions, greetings, help requests, task reviews,
status requests, commands, or general conversation.
Only return is_task_request=true when there is an action to track AND a requested
relative or absolute time.
Current local date/time: {now_str} ({TZ_NAME})
Email content: {email_text}
Respond strictly in JSON format:
{{"is_task_request": true, "task": "<description>", "target_iso_date": "<ISO 8601 without offset>"}}
For an email that is not an explicit scheduled-task request, respond:
{{"is_task_request": false}}
"""

        response = None
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config={"response_mime_type": "application/json"},
                )
                break
            except Exception as api_err:
                if "429" in str(api_err) or "RESOURCE_EXHAUSTED" in str(api_err):
                    print(
                        f"⚠️ Quota rate-limit hit. Waiting 50s before retry "
                        f"({attempt + 1}/3)..."
                    )
                    time.sleep(50)
                else:
                    raise

        if not response:
            print("❌ Gemini failed to respond. Leaving unread for next loop.")
            return False

        json_match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if not json_match:
            print("❌ Failed to extract valid JSON payload from Gemini response.")
            return False

        data = json.loads(json_match.group(0))
        if data.get("is_task_request") is not True:
            print("↪️ Event handler ignored a message that is not a task request")
            return True

        if not data.get("task") or not data.get("target_iso_date"):
            print("❌ Task request is missing task details or a requested date")
            return False

        iso_str = data["target_iso_date"].replace("Z", "")
        raw_dt = datetime.fromisoformat(iso_str)

        if raw_dt.tzinfo is None:
            raw_dt = raw_dt.replace(tzinfo=LOCAL_TZ)

        originator_email = parseaddr(sender or "")[1].strip()
        if (
            not originator_email
            or "@" not in originator_email
            or any(character.isspace() for character in originator_email)
        ):
            raise ValueError("Could not determine the task originator's email address")

        scheduled_dt = calculate_business_slot(raw_dt)
        req_str = raw_dt.strftime("%Y-%m-%d %H:%M")
        sched_str = scheduled_dt.strftime("%Y-%m-%d %H:%M")

        append_to_obsidian(data["task"], req_str, sched_str, originator_email)
        ics_content = create_ics_content(data["task"], scheduled_dt)

        reply_body = (
            "Hello!\n\n"
            "Logged in task list:\n"
            f"- Task: {data['task']}\n"
            f"- Requested Time: {req_str} ({TZ_NAME})\n"
            f"- Scheduled Slot: {sched_str} ({TZ_NAME})\n\n"
            "Attached is your calendar invite."
        )

        send_reply_with_ics(originator_email, subject, reply_body, ics_content)
        print(f"✅ Successfully processed task: {data['task']}")
        return True

    except Exception as err:
        print(f"❌ Error processing task request: {err}")
        return False
