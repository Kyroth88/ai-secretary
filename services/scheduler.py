import json
import os
import re
import smtplib
import uuid
from datetime import date, datetime, time, timedelta
from email.message import EmailMessage

from config import (
    EMAIL_PASS,
    EMAIL_USER,
    LOCAL_TZ,
    OBSIDIAN_TASKS_PATH,
    SMTP_PORT,
    SMTP_SERVER,
)

TASK_LINE_RE = re.compile(r"^(\s*- \[([ xX])\] )(.*)$")
TASK_ID_RE = re.compile(r"🆔\s*(TASK-[A-F0-9]{8})\b")
DUE_RE = re.compile(r"📅\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?")
OWNER_RE = re.compile(r"✉️\s*([^\s]+)")


def _business_days_after(day: date, count: int) -> date:
    """Return the date count weekdays after day; weekends are not counted."""
    result = day
    added = 0
    while added < count:
        result += timedelta(days=1)
        if result.weekday() < 5:
            added += 1
    return result


def _read_and_identify_tasks():
    """Read Obsidian checkboxes, adding stable IDs to legacy task rows."""
    if not os.path.exists(OBSIDIAN_TASKS_PATH):
        return []

    with open(OBSIDIAN_TASKS_PATH, "r", encoding="utf-8") as task_file:
        lines = task_file.readlines()

    updated = False
    tasks = []
    for index, line in enumerate(lines):
        match = TASK_LINE_RE.match(line.rstrip("\r\n"))
        if not match:
            continue

        prefix, checkbox, remainder = match.groups()
        id_match = TASK_ID_RE.search(remainder)
        if not id_match:
            task_id = f"TASK-{uuid.uuid4().hex[:8].upper()}"
            remainder = f"{remainder.rstrip()} 🆔 {task_id}"
            lines[index] = f"{prefix}{remainder}\n"
            updated = True
        else:
            task_id = id_match.group(1)

        due_match = DUE_RE.search(remainder)
        due_at = None
        if due_match:
            due_date = date.fromisoformat(due_match.group(1))
            due_time = time.fromisoformat(due_match.group(2) or "09:00")
            due_at = datetime.combine(due_date, due_time, tzinfo=LOCAL_TZ)

        owner_match = OWNER_RE.search(remainder)
        owner_email = owner_match.group(1) if owner_match else None

        # Task description excludes scheduling, ID, and owner metadata.
        description = re.split(r"\s+(?:📅|⏱️|🆔|✉️)\s*", remainder, maxsplit=1)[0].strip()
        tasks.append({
            "id": task_id,
            "description": description or remainder.strip(),
            "due_at": due_at,
            "completed": checkbox.lower() == "x",
            "owner_email": owner_email,
        })

    if updated:
        with open(OBSIDIAN_TASKS_PATH, "w", encoding="utf-8") as task_file:
            task_file.writelines(lines)

    return tasks


def format_task_list(tasks):
    """Format task dictionaries as a readable, date-grouped email list."""
    if not tasks:
        return "No tasks recorded yet."

    open_count = sum(not task["completed"] for task in tasks)
    completed_count = len(tasks) - open_count
    lines = [f"Task overview: {open_count} open · {completed_count} completed", ""]
    grouped = {}
    for task in tasks:
        due_at = task["due_at"]
        group_key = due_at.date() if due_at else None
        grouped.setdefault(group_key, []).append(task)

    for group_key in sorted((key for key in grouped if key is not None)) + ([None] if None in grouped else []):
        if group_key is None:
            heading = "No due date"
        else:
            heading = group_key.strftime("%A, %B %d, %Y")
        lines.extend([heading, "─" * len(heading)])

        for task in grouped[group_key]:
            due_at = task["due_at"]
            status = "✓ Completed" if task["completed"] else "○ Open"
            if not task["completed"] and due_at and due_at < datetime.now(LOCAL_TZ):
                status = "⚠ Overdue"
            time_label = due_at.strftime("%I:%M %p").lstrip("0") if due_at else None
            schedule = f" · {time_label}" if time_label else ""
            lines.append(f"{status}  {task['description']}")
            lines.append(f"         {task['id']}{schedule}")
        lines.append("")

    return "\n".join(lines).rstrip()


def _state_path() -> str:
    return OBSIDIAN_TASKS_PATH + ".scheduler.json"


def _load_state():
    try:
        with open(_state_path(), "r", encoding="utf-8") as state_file:
            state = json.load(state_file)
        if isinstance(state, dict):
            state.setdefault("tasks", {})
            return state
    except (OSError, json.JSONDecodeError):
        pass
    return {"tasks": {}, "last_weekly_summary": None}


def _save_state(state):
    path = _state_path()
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temporary_path = f"{path}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as state_file:
        json.dump(state, state_file, indent=2)
    os.replace(temporary_path, path)


def _send_email(to_email: str, subject: str, body: str):
    if not EMAIL_USER or not EMAIL_PASS:
        raise RuntimeError("EMAIL_USER and EMAIL_PASS must be configured to send reminders")
    if not to_email:
        raise RuntimeError("A recipient email address is required")

    message = EmailMessage()
    message["From"] = EMAIL_USER
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(message, to_addrs=[to_email])


def _reminder_due_at(task, task_state):
    due_at = task["due_at"]
    if due_at is None:
        # Legacy tasks without a parsed due date are still included in summaries,
        # but cannot be placed on a meaningful follow-up schedule.
        return None

    last_reminder = task_state.get("last_reminder_date")
    if last_reminder:
        next_day = _business_days_after(date.fromisoformat(last_reminder), 2)
    else:
        next_day = _business_days_after(due_at.date(), 2)

    return datetime.combine(next_day, time(9, 30), tzinfo=LOCAL_TZ)


def run_scheduled_jobs(now=None):
    """Send overdue-task follow-ups and the Monday outstanding-task summary."""
    now = now or datetime.now(LOCAL_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=LOCAL_TZ)
    else:
        now = now.astimezone(LOCAL_TZ)

    try:
        tasks = _read_and_identify_tasks()
        state = _load_state()
        task_state = state.setdefault("tasks", {})
        outstanding = [task for task in tasks if not task["completed"]]
        active_ids = {task["id"] for task in outstanding}

        # Drop persisted reminder state for completed or deleted tasks.
        state["tasks"] = {
            task_id: details
            for task_id, details in task_state.items()
            if task_id in active_ids
        }
        task_state = state["tasks"]

        for task in outstanding:
            if task["due_at"] is None or now < task["due_at"]:
                continue

            details = task_state.setdefault(task["id"], {})
            reminder_due = _reminder_due_at(task, details)
            if reminder_due is None or now < reminder_due:
                continue

            try:
                # Older task rows do not contain an owner; keep their reminders
                # going to the configured mailbox rather than losing them.
                recipient = task.get("owner_email") or EMAIL_USER
                _send_email(
                    recipient,
                    f"Task follow-up: {task['description']}",
                    "This task is still marked incomplete in your Obsidian task list.\n\n"
                    f"Task: {task['description']}\n"
                    f"Task ID: {task['id']}\n"
                    f"Scheduled: {task['due_at'].strftime('%Y-%m-%d %H:%M %Z')}\n\n"
                    "Mark it complete with `- [x]` in Obsidian to stop future reminders. "
                    "Follow-ups are sent every two business days.",
                )
                details["last_reminder_date"] = now.date().isoformat()
                _save_state(state)
                print(f"📨 Sent follow-up for {task['id']} to {recipient}")
            except Exception as err:
                print(f"❌ Could not send follow-up for {task['id']}: {err}")

        # Send once on Monday after 9:30 in configured local timezone. If the
        # process was down at 9:30, it sends when it next runs that Monday.
        today = now.date()
        summary_date = state.get("last_weekly_summary")
        if now.weekday() == 0 and now.time() >= time(9, 30) and summary_date != today.isoformat():
            lines = [
                f"Outstanding tasks as of {now.strftime('%A, %B %d, %Y at %I:%M %p %Z')}:",
                "",
                format_task_list(outstanding),
                "",
                "Manage tasks by emailing the secretary account with one of these commands:",
                "• Mark complete: DONE TASK-XXXXXXXX (example: DONE TASK-EB9D87BE). "
                "You can include multiple task IDs separated by spaces or commas.",
                "• Permanently delete: REMOVE TASK-XXXXXXXX (multiple IDs are also supported).",
                "Commands must be sent from the configured secretary email account.",
            ]

            try:
                # The weekly overview remains a private summary for the mailbox owner.
                _send_email(EMAIL_USER, "Monday Outstanding Tasks Summary", "\n".join(lines))
                state["last_weekly_summary"] = today.isoformat()
                _save_state(state)
                print("📨 Sent Monday outstanding-task summary")
            except Exception as err:
                print(f"❌ Could not send Monday task summary: {err}")
        else:
            _save_state(state)

    except Exception as err:
        # Scheduler failures should not stop inbox processing.
        print(f"❌ Scheduled task check failed: {err}")
