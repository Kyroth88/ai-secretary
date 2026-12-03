import imaplib
import email
import os
import time
from email.header import decode_header, make_header
from email.utils import parseaddr

from config import IMAP_SERVER, EMAIL_USER, EMAIL_PASS, TZ_NAME, ALLOWED_EMAILS
from services import help as help_service
from services import review as review_service
from services import event as event_service
from services import task_commands
from services.email_utils import extract_new_reply_text
from services.scheduler import run_scheduled_jobs

# Commands run first so quoted help/list text cannot steal a valid command.
SERVICES = [task_commands, help_service, review_service, event_service]
LOG_EMAIL_BODY = os.environ.get("LOG_EMAIL_BODY", "").strip().casefold() in {
    "1", "true", "yes", "on"
}


def _decode_header(value: str | None) -> str:
    if not value:
        return "No Subject"
    try:
        return str(make_header(decode_header(value)))
    except (TypeError, ValueError):
        return value


def sender_is_allowed(sender: str) -> bool:
    """Return whether a sender is permitted to interact with the secretary."""
    if not ALLOWED_EMAILS:
        return True

    sender_address = parseaddr(sender or "")[1].strip().casefold()
    return sender_address in ALLOWED_EMAILS


def _extract_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() != "text/plain":
                continue
            payload = part.get_payload(decode=True)
            if payload:
                charset = part.get_content_charset() or "utf-8"
                try:
                    return payload.decode(charset, errors="replace")
                except LookupError:
                    return payload.decode("utf-8", errors="replace")
        return ""

    payload = msg.get_payload(decode=True)
    if not payload:
        return ""
    charset = msg.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def process_inbox():
    mail = None

    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER)
        mail.login(EMAIL_USER, EMAIL_PASS)
        mail.select("inbox")

        status, messages = mail.search(None, "UNSEEN")
        if status == "OK" and messages[0]:
            for e_id in messages[0].split():
                try:
                    _, msg_data = mail.fetch(e_id, "(RFC822)")

                    for response_part in msg_data:
                        if not isinstance(response_part, tuple):
                            continue

                        msg = email.message_from_bytes(response_part[1])
                        sender = msg.get("From") or ""
                        subject = _decode_header(msg.get("Subject"))
                        body = _extract_body(msg)
                        new_reply = extract_new_reply_text(body)

                        print(f"📨 Inbox message: sender={sender!r}; subject={subject!r}")
                        if LOG_EMAIL_BODY:
                            print(f"📨 Extracted new-reply body: {new_reply!r}")
                        else:
                            print("📨 Extracted new-reply body: [hidden; set LOG_EMAIL_BODY=1 to log]")

                        if not sender_is_allowed(sender):
                            sender_address = parseaddr(sender)[1].strip()
                            print(
                                "🚫 Routing decision: sender is not on ALLOWED_EMAILS; "
                                f"ignored ({sender_address or sender})"
                            )
                            mail.store(e_id, "+FLAGS", "\\Seen")
                            break

                        handled = False
                        for service in SERVICES:
                            try:
                                print(f"➡️ Routing to {service.__name__}")
                                if service.handle(sender, subject, body):
                                    print(f"✅ Routing decision: handled by {service.__name__}")
                                    mail.store(e_id, "+FLAGS", "\\Seen")
                                    handled = True
                                    break
                                print(f"↪️ Routing decision: {service.__name__} did not handle message")
                            except Exception as service_err:
                                print(
                                    f"❌ Service error ({service.__name__}): "
                                    f"{service_err}"
                                )

                        if not handled:
                            print("⚠️ Routing decision: no service handled this message")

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


if __name__ == "__main__":
    print(
        f"🤖 AI Secretary operational (Timezone: {TZ_NAME}). "
        "Listening for incoming tasks..."
    )

    while True:
        run_scheduled_jobs()
        process_inbox()
        time.sleep(60)
