import html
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


def format_task_list(tasks, now=None):
    """Render the active-task digest as an email-safe HTML dashboard."""
    now = now or datetime.now(LOCAL_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=LOCAL_TZ)
    else:
        now = now.astimezone(LOCAL_TZ)

    # Keep the existing selection, ordering, and count logic unchanged.
    open_tasks = [task for task in tasks if not task["completed"]]
    overdue = sorted(
        (task for task in open_tasks if task["due_at"] and task["due_at"] < now),
        key=lambda task: task["due_at"],
    )
    horizon = now + timedelta(days=7)
    upcoming = sorted(
        (
            task for task in open_tasks
            if task["due_at"] and now <= task["due_at"] <= horizon
        ),
        key=lambda task: task["due_at"],
    )
    week_end = datetime.combine(
        now.date() + timedelta(days=6 - now.weekday()), time.max, tzinfo=LOCAL_TZ
    )
    due_this_week = sum(
        now <= task["due_at"] <= week_end
        for task in open_tasks
        if task["due_at"] is not None
    )

    def task_card(task, detail, days_overdue=None):
        if days_overdue is None:
            card_class = "future"
            background, border, accent = "#f0fdf4", "#16a34a", "#166534"
        elif days_overdue >= 14:
            card_class = "critical"
            background, border, accent = "#fef2f2", "#dc2626", "#991b1b"
        elif days_overdue >= 7:
            card_class = "warning"
            background, border, accent = "#fff7ed", "#f97316", "#9a3412"
        else:
            card_class = "overdue"
            background, border, accent = "#fefce8", "#eab308", "#854d0e"

        safe_title = html.escape(str(task["description"]))
        safe_id = html.escape(str(task["id"]))
        if days_overdue is not None:
            icon = "🔴" if days_overdue >= 14 else "🟠" if days_overdue >= 7 else "🟡"
        else:
            icon = "🟢"
        safe_detail = html.escape(detail)
        return (
            f'<div class="task-card {card_class}" style="margin:0 0 12px;padding:16px 18px;'
            f'background:{background};border-left:5px solid {border};border-radius:6px;">'
            f'<div class="title" style="font-size:17px;line-height:1.4;font-weight:700;'
            f'color:#1f2937;margin:0 0 5px;">{safe_title}</div>'
            f'<div class="status" style="font-size:14px;line-height:1.5;color:{accent};'
            f'margin:0 0 8px;">{icon} {safe_detail}</div>'
            f'<div class="task-id" style="font-size:12px;color:#4b5563;">'
            f'<code style="font-family:Consolas,Monaco,monospace;background:#ffffff;'
            f'padding:3px 6px;border:1px solid #e5e7eb;border-radius:3px;">{safe_id}</code>'
            f'</div></div>'
        )

    def section(title, content):
        return (
            f'<h2 style="font-size:18px;line-height:1.4;color:#1f2937;'
            f'margin:26px 0 12px;padding-bottom:7px;border-bottom:1px solid #e5e7eb;">'
            f'{title}</h2>{content}'
        )

    priorities = overdue[:3]
    if priorities:
        priority_cards = "".join(
            task_card(
                task,
                f"{days := max(1, (now.date() - task['due_at'].date()).days)} "
                f"{'day' if days == 1 else 'days'} overdue",
                days,
            )
            for task in priorities
        )
    else:
        priority_cards = '<p style="margin:0;color:#6b7280;">No overdue priorities</p>'

    remaining_overdue = overdue[3:]
    if remaining_overdue:
        other_cards = "".join(
            task_card(
                task,
                f"{days := max(1, (now.date() - task['due_at'].date()).days)} "
                f"{'day' if days == 1 else 'days'} overdue",
                days,
            )
            for task in remaining_overdue
        )
    else:
        other_cards = '<p style="margin:0;color:#6b7280;">None</p>'

    if upcoming:
        upcoming_cards = ""
        for task in upcoming:
            due_at = task["due_at"]
            day_delta = (due_at.date() - now.date()).days
            if day_delta == 0:
                relative_day = "Today"
            elif day_delta == 1:
                relative_day = "Tomorrow"
            else:
                relative_day = due_at.strftime("%A")
            time_label = due_at.strftime("%I:%M %p").lstrip("0")
            upcoming_cards += task_card(task, f"{relative_day} {time_label}")
    else:
        upcoming_cards = (
            '<p style="margin:0;padding:14px 16px;background:#f9fafb;'
            'border-radius:6px;color:#6b7280;">Nothing due in the next 7 days</p>'
        )

    return (
        '<!DOCTYPE html><html><body style="margin:0;padding:24px 12px;background:#f3f4f6;'
        'font-family:Arial,Helvetica,sans-serif;color:#1f2937;">'
        '<div style="max-width:680px;margin:0 auto;padding:24px;background:#ffffff;'
        'border:1px solid #e5e7eb;border-radius:10px;">'
        '<h1 style="font-size:28px;line-height:1.25;color:#111827;margin:0 0 18px;">'
        '📋 Daily Task Digest</h1>'
        '<div style="padding:16px 18px;background:#eff6ff;border:1px solid #bfdbfe;'
        'border-radius:7px;font-size:15px;line-height:1.6;color:#1e3a8a;">'
        f'<strong>Open Tasks:</strong> {len(open_tasks)} &nbsp;|&nbsp; '
        f'<strong>Overdue:</strong> {len(overdue)} &nbsp;|&nbsp; '
        f'<strong>Due This Week:</strong> {due_this_week}</div>'
        f'{section("🔥 Top Priorities", priority_cards)}'
        f'{section("⚠️ Other Overdue", other_cards)}'
        f'{section("📅 Upcoming", upcoming_cards)}'
        '<div style="margin-top:26px;padding:16px 18px;background:#f9fafb;'
        'border:1px solid #e5e7eb;border-radius:7px;">'
        '<h2 style="font-size:17px;color:#1f2937;margin:0 0 9px;">🛠 Quick Commands</h2>'
        '<div style="font-family:Consolas,Monaco,monospace;font-size:13px;line-height:1.8;'
        'color:#374151;">DONE TASK-ID<br>REMOVE TASK-ID</div></div>'
        '<p style="margin:22px 0 0;color:#6b7280;font-size:13px;">AI Secretary</p>'
        '</div></body></html>'
    )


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
    if body.lstrip().lower().startswith("<!doctype html"):
        message.set_content("Your email client does not support HTML. Please view this message in an HTML-capable email client.")
        message.add_alternative(body, subtype="html")
    else:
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

        today = now.date()
        summary_date = state.get("last_weekly_summary")
        if now.weekday() == 0 and now.time() >= time(9, 30) and summary_date != today.isoformat():
            summary = format_task_list(outstanding, now=now)
            try:
                _send_email(EMAIL_USER, "📋 Daily Task Digest", summary)
                state["last_weekly_summary"] = today.isoformat()
                _save_state(state)
                print("📨 Sent Monday task summary")
            except Exception as err:
                print(f"❌ Could not send Monday task summary: {err}")
        else:
            _save_state(state)

    except Exception as err:
        # Scheduler failures should not stop inbox processing.
        print(f"❌ Scheduled task check failed: {err}")
