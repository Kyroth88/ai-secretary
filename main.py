import email
import imaplib
import time

from config import *

from services import help
from services import review
from services import event

SERVICES = [
    help,
    review,
    event
]


def process_inbox():

    mail = None

    try:

        mail = imaplib.IMAP4_SSL(
            IMAP_SERVER
        )

        mail.login(
            EMAIL_USER,
            EMAIL_PASS
        )

        mail.select("inbox")

        status, messages = mail.search(
            None,
            "UNSEEN"
        )

        if status != "OK":
            return

        for e_id in messages[0].split():

            try:

                _, msg_data = mail.fetch(
                    e_id,
                    "(RFC822)"
                )

                for response_part in msg_data:

                    if not isinstance(
                        response_part,
                        tuple
                    ):
                        continue

                    msg = email.message_from_bytes(
                        response_part[1]
                    )

                    sender = msg.get("From")
                    subject = (
                        msg.get("Subject")
                        or
                        "No Subject"
                    )

                    body = ""

                    if msg.is_multipart():

                        for part in msg.walk():

                            if (
                                part.get_content_type()
                                ==
                                "text/plain"
                            ):

                                body = (
                                    part
                                    .get_payload(
                                        decode=True
                                    )
                                    .decode(
                                        errors="ignore"
                                    )
                                )

                                break

                    else:

                        body = (
                            msg
                            .get_payload(
                                decode=True
                            )
                            .decode(
                                errors="ignore"
                            )
                        )

                    handled = False

                        for service in SERVICES:

                            if service.handle(
                                sender,
                                subject,
                                body
                            ):

                    handled = True
                        break

                    if handled:

                        mail.store(
                            e_id,
                            "+FLAGS",
                            "\\Seen"
                        )

            except Exception as msg_err:

                print(
                    f"❌ Error processing "
                    f"message {e_id}: "
                    f"{msg_err}"
                )

    except Exception as loop_err:

        print(
            f"❌ Error during "
            f"processing: "
            f"{loop_err}"
        )

    finally:

        if mail:

            try:
                mail.logout()
            except Exception:
                pass


if __name__ == "__main__":

    print(
        f"🤖 AI Secretary operational "
        f"(Timezone: {TZ_NAME})"
    )

    while True:

        process_inbox()
        time.sleep(60)
