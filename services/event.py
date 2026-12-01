import os
import re
import json
import time
import smtplib

from datetime import (
    datetime,
    timedelta,
    time as dtime
)

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

from config import *


def calculate_business_slot(
    target_dt
):

    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(
            tzinfo=LOCAL_TZ
        )

    if target_dt.weekday() == 5:

        target_dt = datetime.combine(
            (
                target_dt +
                timedelta(days=2)
            ).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    elif target_dt.weekday() == 6:

        target_dt = datetime.combine(
            (
                target_dt +
                timedelta(days=1)
            ).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    elif target_dt.hour >= 17:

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

    return datetime.combine(
        target_dt.date(),
        dtime(9, 0),
        tzinfo=LOCAL_TZ
    )


def create_ics_content(
    summary,
    start_dt
):

    end_dt = (
        start_dt +
        timedelta(minutes=30)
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


def handle(
    sender,
    subject,
    body
):

    print(
        f"📩 Processing Task Request "
        f"from: {sender}"
    )

    now_str = datetime.now(
        LOCAL_TZ
    ).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    prompt = f"""
Extract the task action and relative requested time from this email.

Current local date/time:
{now_str}

Email content:
"{body}"

Respond ONLY with JSON:

{{
    "task":"description",
    "target_iso_date":"YYYY-MM-DDTHH:MM:SS"
}}
"""

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={
            "response_mime_type":
            "application/json"
        }
    )

    json_match = re.search(
        r'\\{{.*\\}}',
        response.text,
        re.DOTALL
    )

    if not json_match:

        print(
            "❌ Gemini JSON parse failed"
        )

        return True

    data = json.loads(
        json_match.group(0)
    )

    raw_dt = datetime.fromisoformat(
        data["target_iso_date"]
    )

    if raw_dt.tzinfo is None:

        raw_dt = raw_dt.replace(
            tzinfo=LOCAL_TZ
        )

    scheduled_dt = calculate_business_slot(
        raw_dt
    )

    os.makedirs(
        os.path.dirname(
            OBSIDIAN_TASKS_PATH
        ),
        exist_ok=True
    )

    with open(
        OBSIDIAN_TASKS_PATH,
        "a"
    ) as f:

        f.write(
            f"- [ ] {data['task']} "
            f"📅 {scheduled_dt.strftime('%Y-%m-%d %H:%M')} "
            f"⏱️ Requested: "
            f"{raw_dt.strftime('%Y-%m-%d %H:%M')}\n"
        )

    ics_content = create_ics_content(
        data["task"],
        scheduled_dt
    )

    reply_body = (
        f"Hello!\n\n"
        f"Logged task:\n"
        f"- Task: {data['task']}\n"
        f"- Requested Time: "
        f"{raw_dt.strftime('%Y-%m-%d %H:%M')}\n"
        f"- Scheduled Slot: "
        f"{scheduled_dt.strftime('%Y-%m-%d %H:%M')}\n\n"
        f"Attached is your calendar invite."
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

    part = MIMEBase(
        "text",
        "calendar"
    )

    part.set_payload(
        ics_content.encode("utf-8")
    )

    encoders.encode_base64(
        part
    )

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

    print(
        f"✅ Successfully processed "
        f"task: {data['task']}"
    )

    return True
