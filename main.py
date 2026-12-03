import imaplib
import email
import time
from email.utils import parseaddr

from config import IMAP_SERVER, EMAIL_USER, EMAIL_PASS, TZ_NAME, ALLOWED_EMAILS
from services import help as help_service
from services import review as review_service
from services import event as event_service
from services import task_commands
from services.scheduler import run_scheduled_jobs

# Handle explicit task-management commands before general keyword handlers.
SERVICES = [task_commands, help_service, review_service, event_service]


def sender_is_allowed(sender: str) -> bool:
    """Return whether a sender is permitted to interact with the secretary."""
    if not ALLOWED_EMAILS:
        return True

    sender_address = parseaddr(sender or "")[1].strip().casefold()
    return sender_address in ALLOWED_EMAILS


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
                        sender = msg.get("From")
                        subject = msg.get("Subject") or "No Subject"

                        if not sender_is_allowed(sender):
                            sender_address = parseaddr(sender or "")[1].strip()
                            print(f"⚠️ Ignoring email from unauthorized sender: {sender_address or sender}")
                            mail.store(e_id, "+FLAGS", "\\Seen")
                            break

                        body = ""
                        if msg.is_multipart():
                            for part in msg.walk():
                                if part.get_content_type() == "text/plain":
                                    payload = part.get_payload(decode=True)
                                    body = payload.decode(errors="ignore") if payload else ""
                                    break
                        else:
                            payload = msg.get_payload(decode=True)
                            body = payload.decode(errors="ignore") if payload else ""

                        for service in SERVICES:
                            try:
                                if service.handle(sender, subject, body):
                                    mail.store(e_id, "+FLAGS", "\\Seen")
                                    break
                            except Exception as service_err:
                                print(
                                    f"❌ Service error ({service.__name__}): "
                                    f"{service_err}"
                                )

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
