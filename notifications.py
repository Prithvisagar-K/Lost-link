"""
Email notification helper for CampusFind.
Sends SMTP email alerts containing finder details and updates SQLite notification status.
"""

import logging
import smtplib
from email.message import EmailMessage
from typing import Tuple

from config import (
    AUTOMATION_LOG_PATH,
    SMTP_FROM_EMAIL,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
)
from database import has_notification_been_sent, record_notification

logger = logging.getLogger("CampusFindAutomation")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    fh = logging.FileHandler(str(AUTOMATION_LOG_PATH), encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(fh)


def send_email_notification(
    match_id: str,
    recipient_email: str,
    subject: str,
    body: str,
    html_body: str = "",
    reply_to: str = "",
) -> Tuple[bool, str]:
    """
    Send an email notification using SMTP and record the result in SQLite.
    Prevents duplicate notifications for the same match_id.
    Returns (success, status_message).
    """
    if has_notification_been_sent(match_id):
        msg = f"Duplicate prevented: Email already sent for match {match_id}."
        logger.info(msg)
        return True, msg

    if not recipient_email or "@" not in recipient_email:
        err = f"Invalid or missing recipient email for match {match_id}."
        logger.warning(err)
        record_notification(match_id, recipient_email or "", body, "Failed - Invalid Email")
        return False, err

    if not SMTP_USER or not SMTP_PASSWORD:
        err = (
            "SMTP credentials not configured in environment variables "
            "(SMTP_USER, SMTP_PASSWORD, SMTP_HOST, SMTP_PORT)."
        )
        logger.warning(f"Match {match_id}: {err}")
        record_notification(match_id, recipient_email, body, "Failed - Missing Credentials")
        return False, err

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM_EMAIL or SMTP_USER
        msg["To"] = recipient_email
        if reply_to and "@" in reply_to:
            msg["Reply-To"] = reply_to
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)

        record_notification(match_id, recipient_email, body, "Sent")
        ok_msg = f"Email sent to {recipient_email} for match {match_id}."
        logger.info(ok_msg)
        return True, ok_msg
    except Exception as exc:
        err_msg = f"Failed to send email for match {match_id}: {exc}"
        logger.error(err_msg)
        record_notification(match_id, recipient_email, body, "Failed")
        return False, err_msg
