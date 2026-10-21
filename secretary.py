import os
import re
import time
import imaplib
import smtplib
import email
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime, timedelta, time as dtime
import zoneinfo
import json
import google.genai as genai

# Optional file locking fallback
try:
    from filelock import FileLock
    HAS_FILELOCK = True
except ImportError:
    HAS_FILELOCK = False

# --- Configuration & Envs ---
TZ_NAME = os.environ.get("TZ", "America/Toronto")
LOCAL_TZ = zoneinfo.ZoneInfo(TZ_NAME)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
EMAIL_USER = os.environ.get("EMAIL_USER")
EMAIL_PASS = os.environ.get("EMAIL_PASS")
IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmail.com")
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
OBSIDIAN_TASKS_PATH = os.environ.get("OBSIDIAN_TASKS_PATH", "/obsidian/Tasks.md")

client = genai.Client(api_key=GEMINI_API_KEY)

# Keywords triggering Stream 2 (Task Review)
REVIEW_KEYWORDS = ["task list", "my tasks", "status check", "show tasks", "get tasks", "pending tasks"]

# Keywords triggering Stream 3 (Help / Capabilities Guide)
HELP_KEYWORDS = ["help", "what can you do", "commands", "options", "secretary info"]

def calculate_business_slot(target_dt: datetime) -> datetime:
    """
    Adjusts date to ensure it lands on a weekday during business hours (9 AM - 5 PM).
    All weekend requests shift to Monday morning at 9:00 AM.
    """
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=LOCAL_TZ)
    
    # Shift Saturday -> Monday 9 AM
    if target_dt.weekday() == 5:
        target_dt = datetime.combine((target_dt + timedelta(days=2)).date(), dtime(9, 0), tzinfo=LOCAL_TZ)
    # Shift Sunday -> Monday 9 AM
    elif target_dt.weekday() == 6:
        target_dt = datetime.combine((target_dt + timedelta(days=1)).date(), dtime(9, 0), tzinfo=LOCAL_TZ)
    # Handle weekday after-hours
    elif target_dt.hour < 9 or target_dt.hour >= 17:
        if target_dt.hour >= 17:
            # Pushed to next day at 9 AM (recursive call handles Friday -> Monday push)
            next_day = target_dt + timedelta(days=1)
            return calculate_business_slot(datetime.combine(next_day.date(), dtime(9, 0), tzinfo=LOCAL_TZ))
            
    target_dt = datetime.combine(target_dt.date(), dtime(9, 0), tzinfo=LOCAL_TZ)
    return target_dt

def create_ics_content(summary: str, start_dt: datetime, duration_minutes: int = 30) -> str:
    """Generates standard iCalendar (.ics) string including required ORGANIZER field."""
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    fmt = "%Y%m%dT%H%M%S"
    dtstamp = datetime.now(LOCAL_TZ).strftime("%Y%m%dT%H%M%SZ")
    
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

def append_to_obsidian(task_text: str, original_requested_dt: str, scheduled_dt: str):
    """Appends task entry with file-lock safety to prevent write conflicts."""
    markdown_entry = f"- [ ] {task_text} 📅 {scheduled_dt} ⏱️ Requested: {original_requested_dt}\n"
    os.makedirs(os.path.dirname(OBSIDIAN_TASKS_PATH), exist_ok=True)
    
    if HAS_FILELOCK:
        lock_path = OBSIDIAN_TASKS_PATH + ".lock"
        with FileLock(lock_path, timeout=10):
            with open(OBSIDIAN_TASKS_PATH, "a") as f:
                f.write(markdown_entry)
    else:
        # Retry write loop fallback
        for _ in range(5):
            try:
                with open(OBSIDIAN_TASKS_PATH, "a") as f:
                    f.write(markdown_entry)
                break
            except IOError:
                time.sleep(0.5)

def get_obsidian_tasks() -> str:
    """Reads and returns all active/completed tasks logged in Obsidian."""
    if not os.path.exists(OBSIDIAN_TASKS_PATH):
        return "No tasks recorded yet."
    with open(OBSIDIAN_TASKS_PATH, "r") as f:
        content = f.read().strip()
    return content if content else "Task list is currently empty."

def send_plain_reply(to_email: str, subject: str, body: str):
    """Sends plain text email response."""
    msg = MIMEMultipart()
    msg['From'] = EMAIL_USER
    msg['To'] = to_email
    msg['Subject'] = f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    msg.attach(MIMEText(body, 'plain'))
    
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)

def send_reply_with_ics(to_email: str, subject: str, body: str, ics_data: str):
    """Sends email response with attached .ics invite."""
    msg = MIMEMultipart()
    msg['From'] = EMAIL_USER
    msg['To'] = to_email
    msg['Subject'] = f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    msg.attach(MIMEText(body, 'plain'))
    
    part = MIMEBase('text', 'calendar', method='REQUEST', name='invite.ics')
    part.set_payload(ics_data.encode('utf-8'))
    encoders.encode_base64(part)
    part.add_header('Content-Disposition', 'attachment; filename="invite.ics"')
    msg.attach(part)
    
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(msg)

def process_inbox():
    mail = None
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER)
        mail.login(EMAIL_USER, EMAIL_PASS)
        mail.select("inbox")
        
        status, messages = mail.search(None, 'UNSEEN')
        if status == 'OK' and messages[0]:
            for e_id in messages[0].split():
                try:
                    _, msg_data = mail.fetch(e_id, '(RFC822)')
                    for response_part in msg_data:
                        if isinstance(response_part, tuple):
                            msg = email.message_from_bytes(response_part[1])
                            sender = msg.get("From")
                            subject = msg.get("Subject") or "No Subject"
                            
                            # Extract Plaintext Body
                            body = ""
                            if msg.is_multipart():
                                for part in msg.walk():
                                    if part.get_content_type() == "text/plain":
                                        body = part.get_payload(decode=True).decode(errors='ignore')
                                        break
                            else:
                                body = msg.get_payload(decode=True).decode(errors='ignore')

                            # STREAM 3: Help / Capabilities
                            is_help_request = (
                                any(kw in subject.lower() for kw in HELP_KEYWORDS) or 
                                any(kw in body.lower() for kw in HELP_KEYWORDS)
                            )

                            if is_help_request:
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
                                mail.store(e_id, '+FLAGS', '\\Seen')
                                print(f"✅ Sent help guide to: {sender}")
                                continue

                            # STREAM 2: Review/Query Existing Tasks
                            is_review_request = (
                                any(kw in subject.lower() for kw in REVIEW_KEYWORDS) or 
                                any(kw in body.lower() for kw in REVIEW_KEYWORDS)
                            )

                            if is_review_request:
                                print(f"🔍 Processing Task Review Request from: {sender}")
                                current_tasks = get_obsidian_tasks()
                                reply_body = (
                                    f"Hello!\n\n"
                                    f"Here is your current task log from Obsidian:\n\n"
                                    f"{current_tasks}\n\n"
                                    f"---\nAI Secretary"
                                )
                                send_plain_reply(sender, subject, reply_body)
                                mail.store(e_id, '+FLAGS', '\\Seen')
                                print(f"✅ Sent task list to: {sender}")
                                continue

                            # STREAM 1: Task Creation
                            print(f"📩 Processing New Task Request from: {sender}")
                            now_str = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
                            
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
                                        config={"response_mime_type": "application/json"}
                                    )
                                    break
                                except Exception as api_err:
                                    if "429" in str(api_err) or "RESOURCE_EXHAUSTED" in str(api_err):
                                        print(f"⚠️ Quota rate-limit hit. Waiting 50s before retry ({attempt+1}/{max_retries})...")
                                        time.sleep(50)
                                    else:
                                        raise api_err

                            if not response:
                                print(f"❌ Gemini failed to respond for message {e_id}. Leaving unread for next loop.")
                                continue

                            # Regex JSON Extraction
                            json_match = re.search(r'\{.*\}', response.text, re.DOTALL)
                            if not json_match:
                                print(f"❌ Failed to extract valid JSON payload from Gemini response for {e_id}.")
                                continue

                            data = json.loads(json_match.group(0))

                            # Datetime parsing
                            iso_str = data["target_iso_date"].replace("Z", "")
                            raw_dt = datetime.fromisoformat(iso_str)
                            if raw_dt.tzinfo is None:
                                raw_dt = raw_dt.replace(tzinfo=LOCAL_TZ)

                            scheduled_dt = calculate_business_slot(raw_dt)
                            req_str = raw_dt.strftime("%Y-%m-%d %H:%M")
                            sched_str = scheduled_dt.strftime("%Y-%m-%d %H:%M")

                            # Log to Obsidian
                            append_to_obsidian(data["task"], req_str, sched_str)

                            # Send Reply with Calendar Invite
                            ics_content = create_ics_content(data["task"], scheduled_dt)
                            reply_body = (
                                f"Hello!\n\n"
                                f"Logged in task list:\n"
                                f"- Task: {data['task']}\n"
                                f"- Requested Time: {req_str} ({TZ_NAME})\n"
                                f"- Scheduled Slot: {sched_str} ({TZ_NAME})\n\n"
                                f"Attached is your calendar invite."
                            )
                            send_reply_with_ics(sender, subject, reply_body, ics_content)

                            # Mark email read ONLY after full pipeline completes successfully
                            mail.store(e_id, '+FLAGS', '\\Seen')
                            print(f"✅ Successfully processed task: {data['task']}")

                except Exception as msg_err:
                    print(f"❌ Error processing message ID {e_id}: {msg_err}")

    except Exception as loop_err:
        print(f"❌ Error during IMAP loop execution: {loop_err}")
    finally:
        if mail:
            try:
                mail.logout()
            except Exception:
                pass

# --- Main Daemon Loop ---
if __name__ == "__main__":
    print(f"🤖 AI Secretary operational (Timezone: {TZ_NAME}). Listening for incoming tasks...")
    while True:
        process_inbox()
        time.sleep(60)
