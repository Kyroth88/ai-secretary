from config import (
    os,
    re,
    json,
    time,
    smtplib,
    datetime,
    timedelta,
    dtime,
    MIMEMultipart,
    MIMEText,
    MIMEBase,
    encoders,
    LOCAL_TZ,
    TZ_NAME,
    EMAIL_USER,
    EMAIL_PASS,
    SMTP_SERVER,
    SMTP_PORT,
    OBSIDIAN_TASKS_PATH,
    GEMINI_MODEL,
    client,
    HAS_FILELOCK
)

# Optional file locking fallback
if HAS_FILELOCK:
    from filelock import FileLock


def calculate_business_slot(target_dt: datetime) -> datetime:
    """
    Adjusts date to ensure it lands on a weekday during business hours (9 AM - 5 PM).
    All weekend requests shift to Monday morning at 9:00 AM.
    """

    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=LOCAL_TZ)

    # Shift Saturday -> Monday 9 AM
    if target_dt.weekday() == 5:
        target_dt = datetime.combine(
            (target_dt + timedelta(days=2)).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    # Shift Sunday -> Monday 9 AM
    elif target_dt.weekday() == 6:
        target_dt = datetime.combine(
            (target_dt + timedelta(days=1)).date(),
            dtime(9, 0),
            tzinfo=LOCAL_TZ
        )

    # Handle weekday after-hours
    elif target_dt.hour < 9 or target_dt.hour >= 17:

        if target_dt.hour >= 17:
            # Pushed to next day at 9 AM (recursive call handles Friday -> Monday push)
            next_day = target_dt + timedelta(days=1)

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
    """Generates standard iCalendar (.ics) string including required ORGANIZER field."""

    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=LOCAL_TZ)

    end_dt = start_dt + timedelta(minutes=duration_minutes)

    fmt = "%Y%m%dT%H%M%S"

    dtstamp = datetime.now(
        LOCAL_TZ
    ).strftime("%Y%m%dT%H%M%SZ")

    ics = f"""BEGIN:VCALENDAR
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

    return ics


def append_to_obsidian(
    task_text: str,
    original_requested_dt: str,
    scheduled_dt: str
):
    """Appends task entry with file-lock safety to prevent write conflicts."""

    markdown_entry = (
        f"- [ ] {task_text} "
        f"📅 {scheduled_dt} "
        f"⏱️ Requested: {original_requested_dt}\n"
    )

    os.makedirs(
        os.path.dirname(OBSIDIAN_TASKS_PATH),
        exist_ok=True
    )

    if HAS_FILELOCK:

        lock_path = OBSIDIAN_TASKS_PATH + ".lock"

        with FileLock(lock_path, timeout=10):

            with open(
                OBSIDIAN_TASKS_PATH,
                "a"
            ) as f:

                f.write(markdown_entry)

    else:

        # Retry write loop fallback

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
    """Sends email response with attached .ics invite."""

    msg = MIMEMultipart()

    msg['From'] = EMAIL_USER
    msg['To'] = to_email

    msg['Subject'] = (
        f"Re: {subject}"
        if not subject.lower().startswith("re:")
        else subject
    )

    msg.attach(
        MIMEText(body, 'plain')
    )

    part = MIMEBase(
        'text',
        'calendar',
        method='REQUEST',
        name='invite.ics'
    )

    part.set_payload(
        ics_data.encode('utf-8')
    )

    encoders.encode_base64(part)

    part.add_header(
        'Content-Disposition',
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
    sender: str,
    subject: str,
    body: str
) -> bool:
    """
    Stream 1 - Task Creation

    Returns:
        True  -> Successfully handled
        False -> Processing failed
    """

    try:

        print(
            f"📩 Processing New Task Request from: "
            f"{sender}"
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

Assume all relative times (e.g. "tomorrow at 3pm") are in local timezone: {TZ_NAME}.
Respond strictly in JSON format:
{{"task": "<description of task>", "target_iso_date": "<ISO 8601 string without offset, e.g. YYYY-MM-DDTHH:MM:SS>"}}
"""

        # Gemini API execution with backoff retries

        response = None
        max_retries = 3

        for attempt in range(max_retries):

            try:

                response = client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config={
                        "response_mime_type":
                        "application/json"
                    }
                )

                break

            except Exception as api_err:

                if (
                    "429" in str(api_err)
                    or
                    "RESOURCE_EXHAUSTED" in str(api_err)
                ):

                    print(
                        f"⚠️ Quota rate-limit hit. "
                        f"Waiting 50s before retry "
                        f"({attempt+1}/{max_retries})..."
                    )

                    time.sleep(50)

                else:
                    raise api_err

        if not response:

            print(
                "❌ Gemini failed to respond. "
                "Leaving unread for next loop."
            )

            return False

        json_match = re.search(
            r'\{.*\}',
            response.text,
            re.DOTALL
        )

        if not json_match:

            print(
                "❌ Failed to extract valid "
                "JSON payload from Gemini response."
            )

            return False

        data = json.loads(
            json_match.group(0)
        )

        iso_str = data[
            "target_iso_date"
        ].replace(
            "Z",
            ""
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

    except Exception as err:

        print(
            f"❌ Error processing task request: "
            f"{err}"
        )

        return False
