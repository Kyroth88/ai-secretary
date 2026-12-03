import os
import re
import smtplib
from contextlib import nullcontext
from email.message import EmailMessage
from email.utils import parseaddr

from config import (
    ALLOWED_EMAILS,
    EMAIL_PASS,
    EMAIL_USER,
    HAS_FILELOCK,
    OBSIDIAN_TASKS_PATH,
    SMTP_PORT,
    SMTP_SERVER,
)
from services.email_utils import extract_new_reply_text

# Existing IDs are 8 hexadecimal characters; accept 5-8 alphanumeric characters
# so manually assigned IDs such as TASK-12345 can also be handled.
TASK_ID_RE = re.compile(r"(?<![A-Z0-9])TASK-[A-Z0-9]{5,8}(?![A-Z0-9])", re.IGNORECASE)
COMMAND_RE = re.compile(
    r"(?<![A-Z0-9])(?P<action>DONE|COMPLETE|REMOVE)\b\s*:?[\t ]*"
    r"(?P<ids>TASK-[A-Z0-9]{5,8}(?:[\s,]+TASK-[A-Z0-9]{5,8})*)"
    r"(?![A-Z0-9])",
    re.IGNORECASE,
)
TASK_LINE_RE = re.compile(r"^(\s*- \[)([ xX])(\] )(.*)$")

if HAS_FILELOCK:
    from filelock import FileLock


def _get_command(subject: str, body: str):
    """Find a command in the newly-authored reply body or subject."""
    new_reply = extract_new_reply_text(body)
    candidates = [new_reply, subject or ""]

    for candidate in candidates:
        match = COMMAND_RE.search(candidate)
        if not match:
            continue
        action = match.group("action").upper()
        task_ids = [task_id.upper() for task_id in TASK_ID_RE.findall(match.group("ids"))]
        task_ids = list(dict.fromkeys(task_ids))
        return action, task_ids, match.group(0).strip()
    return None


def _sender_is_allowed(sender: str) -> bool:
    """Authorize task edits using the same ALLOWED_EMAILS policy as inbox routing."""
    if not ALLOWED_EMAILS:
        return True
    sender_address = parseaddr(sender or "")[1].strip().casefold()
    return sender_address in ALLOWED_EMAILS


def _send_reply(subject: str, body: str):
    message = EmailMessage()
    message["From"] = EMAIL_USER
    message["To"] = EMAIL_USER
    message["Subject"] = f"AI Secretary: {subject}"
    message.set_content(body)

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.send_message(message)


def _apply_command(action: str, requested_ids: set[str]):
    directory = os.path.dirname(OBSIDIAN_TASKS_PATH)
    if directory:
        os.makedirs(directory, exist_ok=True)

    lock = (
        FileLock(OBSIDIAN_TASKS_PATH + ".lock", timeout=10)
        if HAS_FILELOCK
        else nullcontext()
    )

    with lock:
        try:
            with open(OBSIDIAN_TASKS_PATH, "r", encoding="utf-8", newline="") as task_file:
                lines = task_file.readlines()
        except FileNotFoundError:
            lines = []

        found_ids = set()
        changed_ids = set()
        updated_lines = []

        for line in lines:
            content = line.rstrip("\r\n")
            newline = line[len(content):]
            task_match = TASK_LINE_RE.match(content)
            id_match = TASK_ID_RE.search(content)

            if not task_match or not id_match or id_match.group(0).upper() not in requested_ids:
                updated_lines.append(line)
                continue

            task_id = id_match.group(0).upper()
            found_ids.add(task_id)

            if action == "REMOVE":
                changed_ids.add(task_id)
                continue

            prefix, checkbox, suffix, remainder = task_match.groups()
            if checkbox.lower() == "x":
                updated_lines.append(line)
            else:
                updated_lines.append(f"{prefix}x{suffix}{remainder}{newline}")
                changed_ids.add(task_id)

        if changed_ids:
            with open(OBSIDIAN_TASKS_PATH, "w", encoding="utf-8", newline="") as task_file:
                task_file.writelines(updated_lines)

    not_found = requested_ids - found_ids
    unchanged = found_ids - changed_ids
    return changed_ids, unchanged, not_found


def handle(sender: str, subject: str, body: str) -> bool:
    command = _get_command(subject, body)
    if command is None:
        print(f"🔎 Task command parser: no command found for sender={sender!r}, subject={subject!r}")
        return False

    action, task_ids, matched_text = command
    sender_address = parseaddr(sender or "")[1].strip().casefold()
    print(
        f"🎯 Task command matched: sender={sender!r}; subject={subject!r}; "
        f"command={matched_text!r}; action={action}; task_ids={task_ids!r}"
    )

    # Enforce the configured allowlist here as well as in main.py so every
    # authorized allowlist member can edit tasks, regardless of display-name casing.
    if not _sender_is_allowed(sender):
        print(
            f"🚫 Task command denied: sender {sender_address!r} is not in ALLOWED_EMAILS"
        )
        return True

    try:
        changed, unchanged, not_found = _apply_command(action, set(task_ids))
        print(
            f"🧭 Task command routing: action={action}; changed={sorted(changed)!r}; "
            f"unchanged={sorted(unchanged)!r}; not_found={sorted(not_found)!r}"
        )
        if action == "REMOVE":
            lines = [f"Removed tasks: {', '.join(sorted(changed)) or 'none'}."]
        else:
            lines = [f"Marked complete: {', '.join(sorted(changed)) or 'none'}."]

        if unchanged:
            label = "Already completed" if action != "REMOVE" else "Not removed"
            lines.append(f"{label}: {', '.join(sorted(unchanged))}.")
        if not_found:
            lines.append(f"Task IDs not found: {', '.join(sorted(not_found))}.")

        lines.append("\nAI Secretary")
        try:
            _send_reply("Task command results", "\n".join(lines))
        except Exception as mail_err:
            # The command is already applied; do not let the dispatcher fall through.
            print(f"❌ Task command applied, but result email failed: {mail_err}")

        print(f"✅ Applied {action} command to {len(changed)} task(s)")
        return True
    except Exception as err:
        print(f"❌ Could not apply task command: {err}")
        # A recognized command must not fall through to Help or task creation.
        try:
            _send_reply("Task command failed", f"The command could not be applied: {err}\n\nAI Secretary")
        except Exception as mail_err:
            print(f"❌ Could not send command failure email: {mail_err}")
        return True
