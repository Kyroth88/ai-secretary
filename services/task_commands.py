import os
import re
import smtplib
from contextlib import nullcontext
from email.message import EmailMessage
from email.utils import parseaddr

from config import (
    EMAIL_PASS,
    EMAIL_USER,
    HAS_FILELOCK,
    OBSIDIAN_TASKS_PATH,
    SMTP_PORT,
    SMTP_SERVER,
)

COMMAND_RE = re.compile(
    r"^(DONE|COMPLETE|REMOVE)\s+(TASK-[A-F0-9]{8}(?:[\s,]+TASK-[A-F0-9]{8})*)\s*[.!]?$",
    re.IGNORECASE,
)
TASK_ID_RE = re.compile(r"TASK-[A-F0-9]{8}", re.IGNORECASE)
TASK_LINE_RE = re.compile(r"^(\s*- \[)([ xX])(\] )(.*)$")

if HAS_FILELOCK:
    from filelock import FileLock


def _get_command(subject: str, body: str):
    candidates = [subject.strip()]
    candidates.extend(line.strip() for line in body.splitlines() if line.strip())

    for candidate in candidates:
        # Allow common reply prefixes in the subject, e.g. "Re: DONE TASK-1234ABCD".
        candidate = re.sub(r"^(?:re:\s*)+", "", candidate, flags=re.IGNORECASE)
        match = COMMAND_RE.fullmatch(candidate)
        if match:
            action = match.group(1).upper()
            task_ids = [task_id.upper() for task_id in TASK_ID_RE.findall(match.group(2))]
            return action, list(dict.fromkeys(task_ids))
    return None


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
    parsed_sender = parseaddr(sender or "")[1].casefold()
    command = _get_command(subject, body)
    if command is None:
        return False

    # Destructive or state-changing commands must come from the configured mailbox.
    if not EMAIL_USER or parsed_sender != EMAIL_USER.casefold():
        print(f"⚠️ Ignoring task command from unauthorized sender: {sender}")
        return True

    action, task_ids = command
    try:
        changed, unchanged, not_found = _apply_command(action, set(task_ids))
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
            # The command is already applied; don't let the inbox dispatcher
            # fall through and interpret it as a new task if reply delivery fails.
            print(f"❌ Task command applied, but result email failed: {mail_err}")

        print(f"✅ Applied {action} command to {len(changed)} task(s)")
        return True
    except Exception as err:
        print(f"❌ Could not apply task command: {err}")
        return False
