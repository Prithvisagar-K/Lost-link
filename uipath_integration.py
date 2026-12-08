"""
UiPath RPA integration module for CampusFind.
Writes structured match payloads for UiPath Studio / Robot and triggers
the UiPath automation workflow when UiRobot.exe is available.
"""

import json
import logging
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config import (
    AUTOMATION_LOG_PATH,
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


def _build_match_email(match_info: Dict[str, Any]) -> Tuple[str, str]:
    lost_item_name = match_info.get("lost_item_name", "your item")
    found_item_name = match_info.get("found_item_name", "Found Item")
    found_location = match_info.get("found_location", "Campus")
    found_date = match_info.get("found_date", "N/A")
    owner_name = match_info.get("owner_name", "Student")
    finder_name = match_info.get("finder_name", "a student")
    finder_mobile = match_info.get("finder_mobile", "N/A")
    score = match_info.get("matching_score", 0.0)
    subject = f"CampusFind Alert: Possible Match Found for '{lost_item_name}'"
    body = (
        f"Hello {owner_name},\n\n"
        f"A possible match has been identified for your missing item on CampusFind "
        f"(Match ID: {match_info['match_id']}, Similarity Score: {score:.1%}).\n\n"
        f"Item & Match Details:\n"
        f"- Missing Item Name: {lost_item_name}\n"
        f"- Found Item Name: {found_item_name}\n"
        f"- Found Location: {found_location}\n"
        f"- Found Date: {found_date}\n\n"
        f"Finder Contact Details:\n"
        f"- Finder's Name: {finder_name}\n"
        f"- Finder's Mobile Number: {finder_mobile}\n\n"
        f"Please log in to CampusFind or contact the finder to verify ownership.\n\n"
        f"Regards,\nCampusFind Team"
    )
    return subject, body


def write_match_payload(match_info: Dict[str, Any]) -> Path:
    """Write a structured JSON file for UiPath to consume."""
    subject, body = _build_match_email(match_info)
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
    if has_notification_been_sent(match_id):
        msg = f"Duplicate prevented: Email notification already sent for match {match_id}."
        logger.info(msg)
        return True, msg

    json_path = write_match_payload(match_info)
    main_xaml = UIPATH_DIR / "Main.xaml"
    uirobot = find_uirobot_executable()
    subject, body = _build_match_email(match_info)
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
    )
    return email_ok, f"Queued for UiPath ({json_path.name}). {email_msg}"
