"""Gmail SMTP delivery via stdlib. No third-party dependency.

Sender and recipient are the same mailbox, so there is no sender
verification, SPF or DKIM concern.
"""
from __future__ import annotations

import logging
import os
import smtplib
import time
from email.message import EmailMessage

logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
MAX_ATTEMPTS = 2


class MailerError(Exception):
    """Raised when the message could not be sent."""


def build_message(recipient: str, subject: str, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = recipient
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def send(recipient: str, subject: str, body: str) -> None:
    password = os.environ.get("SURFALINDO_GMAIL_APP_PASSWORD")
    if not password:
        raise MailerError(
            "SURFALINDO_GMAIL_APP_PASSWORD is not set. "
            "Render .env with deploy/render-env.sh and source it before running."
        )

    msg = build_message(recipient, subject, body)
    last: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        # send_message() succeeding means the message is delivered. The
        # `with` block's __exit__ still calls smtp.quit() after that, and
        # if the server drops the connection during that handshake it
        # raises SMTPServerDisconnected - an SMTPException the except
        # clause below would otherwise catch and retry, resending a
        # message that already went out. sent tracks the true outcome so
        # a teardown failure after a successful send is logged and
        # swallowed, never retried.
        sent = False
        try:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
                smtp.starttls()
                smtp.login(recipient, password)
                smtp.send_message(msg)
                sent = True
            logger.info("sent %r to %s", subject, recipient)
            return
        except (smtplib.SMTPException, OSError) as e:
            if sent:
                logger.warning(
                    "sent %r to %s but connection teardown failed: %s",
                    subject, recipient, e,
                )
                return
            last = e
            if attempt < MAX_ATTEMPTS - 1:
                time.sleep(5)
    raise MailerError(f"send failed after {MAX_ATTEMPTS} attempts: {last}")
