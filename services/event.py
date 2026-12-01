import os
import re
import time
import json
import smtplib

from datetime import datetime, timedelta, time as dtime

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

from config import *


def calculate_business_slot(target_dt: datetime) -> datetime:

    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(
            tzinfo=LOCAL_TZ
        )

    if target_dt.weekday() == 5:

        target_dt = datetime.combine(
            (target_dt + timedelta(days=2)).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    elif target_dt.weekday() == 6:

        target_dt = datetime.combine(
            (target_dt + timedelta(days=1)).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    elif target_dt.hour < 9 or target_dt.hour >= 17:

        if target_dt.hour >= 17:

            next_day = (
                target_dt +
                timedelta(days=1)
            )

            return calculate_business_slot(
                datetime.combine(
                    next_day.date(),
                    dtime(9, 0),
                    tzinfo=LOCAL_TZ
                )
            )

    target_dt = datetime.combine(
        target_dt.date(),
        dtime(9, 0),
        tzinfo=LOCAL_TZ
    )

    return target_dt


def create_ics_content(
    summary: str,
    start_dt: datetime,
    duration_minutes: int = 30
) -> str:

    if start_dt.tzinfo is None:

        start_dt = start_dt.replace(
            tzinfo=LOCAL_TZ
        )

    end_dt = (
        start_dt +
        timedelta(minutes=duration_minutes)
    )

    fmt = "%Y%m%dT%H%M%S"

    dtstamp = datetime.now(
        LOCAL_TZ
    ).strftime("%Y%m%dT%H%M%SZ")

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
    scheduled_dt: str
):

    markdown_entry = (
        f"- [ ] {task_text} "
        f"📅 {scheduled_dt} "
        f"⏱️ Requested: "
        f"{original_requested_dt}\n"
    )

    os.makedirs(
        os.path.dirname(
            OBSIDIAN_TASKS_PATH
        ),
        exist_ok=True
    )

    if HAS_FILELOCK:

        lock_path = (
            OBSIDIAN_TASKS_PATH +
            ".lock"
        )

        with FileLock(
            lock_path,
            timeout=10
        ):

            with open(
                OBSIDIAN_TASKS_PATH,
                "a"
            ) as f:

                f.write(markdown_entry)

    else:

        for _ in range(5):

            try:

                with open(
                    OBSIDIAN_TASKS_PATH,
                    "a"
                ) as f:

                    f.write(markdown_entry)

                break

            except IOError:

                time.sleep(0.5)


def send_reply_with_ics(
    to_email: str,
    subject: str,
    body: str,
    ics_data: str
):

    msg = MIMEMultipart()

    msg["From"] = EMAIL_USER
    msg["To"] = to_email

    msg["Subject"] = (
        f"Re: {subject}"
        if not subject.lower().startswith("re:")
        else subject
    )

    msg.attach(
        MIMEText(body, "plain")
    )

    part = MIMEBase(
        "text",
        "calendar",
        method="REQUEST",
        name="invite.ics"
    )

    part.set_payload(
        ics_data.encode("utf-8")
    )

    encoders.encode_base64(part)

    part.add_header(
        "Content-Disposition",
        'attachment; filename="invite.ics"'
    )

    msg.attach(part)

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


def handle(
    sender,
    subject,
    body
):

    print(
        f"📩 Processing New Task Request "
        f"from: {sender}"
    )

    now_str = datetime.now(
        LOCAL_TZ
    ).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    prompt = f"""
Extract the task action and relative requested time from this email.

Current local date/time: {now_str} ({TZ_NAME})

Email content: "{body}"

Assume all relative times are in local timezone: {TZ_NAME}.

Respond strictly in JSON format:

{{"task":"<description>",
"target_iso_date":"YYYY-MM-DDTHH:MM:SS"}}
"""

    response = None
    max_retries = 3

    for attempt in range(max_retries):

        try:

            response = (
                client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config={
                        "response_mime_type":
                        "application/json"
                    }
                )
            )

            break

        except Exception as api_err:

            if (
                "429" in str(api_err)
                or
                "RESOURCE_EXHAUSTED"
                in str(api_err)
            ):

                print(
                    f"⚠️ Quota rate-limit hit. "
                    f"Waiting 50s before retry "
                    f"({attempt+1}/{max_retries})"
                )

                time.sleep(50)

            else:

                raise api_err

    if not response:

        print(
            "❌ Gemini failed to respond."
        )

        return False

    json_match = re.search(
        r'\{.*\}',
        response.text,
        re.DOTALL
    )

    if not json_match:

        print(
            "❌ Failed to extract JSON."
        )

        return False

    data = json.loads(
        json_match.group(0)
    )

    iso_str = (
        data["target_iso_date"]
        .replace("Z", "")
    )

    raw_dt = datetime.fromisoformat(
        iso_str
    )

    if raw_dt.tzinfo is None:

        raw_dt = raw_dt.replace(
            tzinfo=LOCAL_TZ
        )

    scheduled_dt = calculate_business_slot(
        raw_dt
    )

    req_str = raw_dt.strftime(
        "%Y-%m-%d %H:%M"
    )

    sched_str = scheduled_dt.strftime(
        "%Y-%m-%d %H:%M"
    )

    append_to_obsidian(
        data["task"],
        req_str,
        sched_str
    )

    ics_content = create_ics_content(
        data["task"],
        scheduled_dt
    )

    reply_body = (
        f"Hello!\n\n"
        f"Logged in task list:\n"
        f"- Task: {data['task']}\n"
        f"- Requested Time: {req_str} ({TZ_NAME})\n"
        f"- Scheduled Slot: {sched_str} ({TZ_NAME})\n\n"
        f"Attached is your calendar invite."
    )

    send_reply_with_ics(
        sender,
        subject,
        reply_body,
        ics_content
    )

    print(
        f"✅ Successfully processed task: "
        f"{data['task']}"
    )

    return True
