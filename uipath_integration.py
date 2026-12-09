"""
UiPath RPA integration module for CampusFind.
Writes structured match payloads for UiPath Studio / Robot and triggers
the UiPath automation workflow when UiRobot.exe is available.
"""

import hashlib
import hmac
import json
import logging
import os
import shutil
import subprocess
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config import (
    APP_URL,
    AUTOMATION_LOG_PATH,
    SMTP_FROM_EMAIL,
    SMTP_PASSWORD,
    SMTP_USER,
    UIPATH_DIR,
    UIPATH_QUEUE_DIR,
    UIPATH_ROBOT_PATH,
)
from database import has_notification_been_sent, record_notification
from notifications import send_email_notification

logger = logging.getLogger("CampusFindAutomation")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    fh = logging.FileHandler(str(AUTOMATION_LOG_PATH), encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(fh)


def find_uirobot_executable() -> Optional[str]:
    """Locate UiRobot.exe from config or standard Windows installation paths."""
    if UIPATH_ROBOT_PATH and os.path.exists(UIPATH_ROBOT_PATH):
        return UIPATH_ROBOT_PATH

    which_robot = shutil.which("UiRobot.exe")
    if which_robot:
        return which_robot

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        r"C:\Program Files\UiPath\Studio\UiRobot.exe",
        r"C:\Program Files (x86)\UiPath\Studio\UiRobot.exe",
        os.path.join(local_app_data, "Programs", "UiPath", "Studio", "UiRobot.exe"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def generate_decision_token(match_id: str) -> str:
    """Generate an HMAC token for verifying email Yes/No decision links."""
    secret = (SMTP_PASSWORD or "campusfind-secret").encode("utf-8")
    return hmac.new(secret, match_id.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def verify_decision_token(match_id: str, token: str) -> bool:
    expected = generate_decision_token(match_id)
    return hmac.compare_digest(expected, (token or "").strip())


def _build_match_email(match_info: Dict[str, Any]) -> Tuple[str, str, str, str]:
    lost_item_name = match_info.get("lost_item_name", "your item")
    found_item_name = match_info.get("found_item_name", "Found Item")
    found_location = match_info.get("found_location", "Campus")
    found_date = match_info.get("found_date", "N/A")
    owner_name = match_info.get("owner_name", "Student")
    finder_name = match_info.get("finder_name", "a student")
    finder_mobile = match_info.get("finder_mobile", "N/A")
    finder_email = (match_info.get("finder_email") or "").strip()
    reply_target = finder_email if "@" in finder_email else (SMTP_FROM_EMAIL or SMTP_USER or "")
    score = match_info.get("matching_score", 0.0)
    match_id = match_info["match_id"]
    token = generate_decision_token(match_id)

    base = APP_URL.rstrip("/")
    yes_url = f"{base}/match-response?match_id={urllib.parse.quote(match_id)}&decision=yes&token={token}"
    no_url = f"{base}/match-response?match_id={urllib.parse.quote(match_id)}&decision=no&token={token}"

    subject = f"CampusFind Alert: Possible Match Found for '{lost_item_name}'"
    body = (
        f"Hello {owner_name},\n\n"
        f"A possible match has been identified for your missing item on CampusFind "
        f"(Match ID: {match_id}, Similarity Score: {score:.1%}).\n\n"
        f"Item & Match Details:\n"
        f"- Missing Item Name: {lost_item_name}\n"
        f"- Found Item Name: {found_item_name}\n"
        f"- Found Location: {found_location}\n"
        f"- Found Date: {found_date}\n\n"
        f"Finder Contact Details:\n"
        f"- Finder's Name: {finder_name}\n"
        f"- Finder's Mobile Number: {finder_mobile}\n\n"
        f"Please confirm whether this item belongs to you:\n"
        f"- YES, it's mine (removes both listings): {yes_url}\n"
        f"- NO, it's not mine (keeps listings active): {no_url}\n\n"
        f"Regards,\nCampusFind Team"
    )
    html_body = (
        f"<p>Hello <strong>{owner_name}</strong>,</p>"
        f"<p>A possible match has been identified for your missing item on <strong>CampusFind</strong> "
        f"(Match ID: <code>{match_id}</code>, Similarity Score: <strong>{score:.1%}</strong>).</p>"
        f"<h3>Item &amp; Match Details</h3>"
        f"<ul>"
        f"<li><strong>Missing Item Name:</strong> {lost_item_name}</li>"
        f"<li><strong>Found Item Name:</strong> {found_item_name}</li>"
        f"<li><strong>Found Location:</strong> {found_location}</li>"
        f"<li><strong>Found Date:</strong> {found_date}</li>"
        f"</ul>"
        f"<h3>Finder Contact Details</h3>"
        f"<ul>"
        f"<li><strong>Finder's Name:</strong> {finder_name}</li>"
        f"<li><strong>Finder's Mobile Number:</strong> {finder_mobile}</li>"
        f"</ul>"
        f"<p><strong>Does this item belong to you?</strong> Select an option below:</p>"
        f"<p>"
        f"<a href=\"{yes_url}\" style=\"display:inline-block;padding:10px 18px;margin-right:10px;background:#16a34a;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:bold;\">"
        f"Yes, it's mine</a>"
        f"<a href=\"{no_url}\" style=\"display:inline-block;padding:10px 18px;background:#dc2626;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:bold;\">"
        f"No, it's not mine</a>"
        f"</p>"
        f"<p style=\"font-size:12px;color:#64748b;\">Selecting 'Yes, it's mine' will remove both the lost item request and found item posting from CampusFind.</p>"
        f"<p>Regards,<br>CampusFind Team</p>"
    )
    return subject, body, html_body, reply_target


def write_match_payload(match_info: Dict[str, Any]) -> Path:
    """Write a structured JSON file for UiPath to consume."""
    subject, body, _, _ = _build_match_email(match_info)
    payload = {
        "match_id": match_info["match_id"],
        "lost_item_id": match_info["lost_item_id"],
        "found_item_id": match_info["found_item_id"],
        "matching_score": match_info["matching_score"],
        "owner_name": match_info.get("owner_name", ""),
        "owner_email": match_info.get("owner_email", ""),
        "mobile_number": match_info["mobile_number"],
        "lost_item_name": match_info.get("lost_item_name", ""),
        "found_item_name": match_info.get("found_item_name", ""),
        "found_description": match_info.get("found_description", ""),
        "found_location": match_info.get("found_location", ""),
        "found_date": match_info.get("found_date", ""),
        "finder_name": match_info.get("finder_name", ""),
        "finder_mobile": match_info.get("finder_mobile", ""),
        "subject": subject,
        "message": body,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    json_path = UIPATH_QUEUE_DIR / f"match_{match_info['match_id']}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return json_path


def trigger_uipath_workflow(match_info: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Trigger the UiPath CampusFindAutomation workflow for a detected match.
    1. Prevents duplicate email notifications for the same match_id.
    2. Writes the structured JSON payload to uipath/CampusFindAutomation/queue/.
    3. Invokes UiRobot.exe if installed on the system.
    4. Records/executes the SMTP email notification and logs the outcome.
    """
    match_id = match_info["match_id"]
    score = float(match_info.get("matching_score", 0.0))
    if score <= 0.50:
        msg = f"Skipped email notification for match {match_id}: score {score:.1%} is not above 50%."
        logger.info(msg)
        return False, msg

    if has_notification_been_sent(match_id):
        msg = f"Duplicate prevented: Email notification already sent for match {match_id}."
        logger.info(msg)
        return True, msg

    json_path = write_match_payload(match_info)
    main_xaml = UIPATH_DIR / "Main.xaml"
    uirobot = find_uirobot_executable()
    subject, body, html_body, reply_target = _build_match_email(match_info)
    recipient_email = match_info.get("owner_email", "")

    if uirobot and main_xaml.exists():
        input_args = json.dumps({"in_MatchJsonPath": str(json_path)})
        cmd = [
            uirobot,
            "execute",
            "--file",
            str(main_xaml),
            "--input",
            input_args,
        ]
        try:
            logger.info(f"Triggering UiPath Robot: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode == 0:
                record_notification(match_id, recipient_email, body, "Sent")
                logger.info(
                    f"UiPath email workflow succeeded for match {match_id}."
                )
                return True, f"UiPath email workflow executed for match {match_id}."
            else:
                logger.error(
                    f"UiPath workflow failed (code {result.returncode}): {result.stderr}"
                )
        except Exception as exc:
            logger.error(f"Error invoking UiRobot.exe: {exc}")

    # If UiRobot.exe is not installed in this environment, log the queued payload
    # and execute the Email notification helper so delivery & DB status are updated.
    logger.info(
        f"UiRobot.exe not detected; queued payload at {json_path} and running Email notification."
    )
    email_ok, email_msg = send_email_notification(
        match_id=match_id,
        recipient_email=recipient_email,
        subject=subject,
        body=body,
        html_body=html_body,
        reply_to=reply_target,
    )
    return email_ok, f"Queued for UiPath ({json_path.name}). {email_msg}"
