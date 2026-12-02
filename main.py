from config import (
    imaplib,
    email,
    time,
    IMAP_SERVER,
    EMAIL_USER,
    EMAIL_PASS
)

from services import help as help_service
from services import review as review_service
from services import event as event_service


SERVICES = [
    help_service,
    review_service,
    event_service
]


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

                            msg = email.message_from_bytes(
                                response_part[1]
                            )

                            sender = msg.get("From")
                            subject = msg.get("Subject") or "No Subject"

                            # Extract Plaintext Body
                            body = ""

                            if msg.is_multipart():

                                for part in msg.walk():

                                    if part.get_content_type() == "text/plain":
                                        body = (
                                            part.get_payload(
                                                decode=True
                                            ).decode(errors='ignore')
                                        )
                                        break

                            else:
                                body = (
                                    msg.get_payload(
                                        decode=True
                                    ).decode(errors='ignore')
                                )

                            handled = False

                            for service in SERVICES:

                                try:
                                    if service.handle(
                                        sender,
                                        subject,
                                        body
                                    ):
                                        handled = True

                                        # Mark email read ONLY after handler succeeds
                                        mail.store(
                                            e_id,
                                            '+FLAGS',
                                            '\\Seen'
                                        )

                                        break

                                except Exception as service_err:
                                    print(
                                        f"❌ Service error "
                                        f"({service.__name__}): "
                                        f"{service_err}"
                                    )

                            if handled:
                                continue

                except Exception as msg_err:
                    print(
                        f"❌ Error processing message ID "
                        f"{e_id}: {msg_err}"
                    )

    except Exception as loop_err:
        print(
            f"❌ Error during IMAP loop execution: "
            f"{loop_err}"
        )

    finally:
        if mail:
            try:
                mail.logout()
            except Exception:
                pass


# --- Main Daemon Loop ---
if __name__ == "__main__":
    from config import TZ_NAME

    print(
        f"🤖 AI Secretary operational "
        f"(Timezone: {TZ_NAME}). "
        f"Listening for incoming tasks..."
    )

    while True:
        process_inbox()
        time.sleep(60)
