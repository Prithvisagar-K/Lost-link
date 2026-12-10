"""
CampusFind – Smart College Lost & Found Management System
Main Gradio Web Application.
"""

import shutil
import uuid
from datetime import date
from pathlib import Path
from typing import Any, List, Optional, Tuple

import gradio as gr
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from PIL import Image

from config import (
    FOUND_UPLOADS_DIR,
    GRADIO_SERVER_NAME,
    GRADIO_SERVER_PORT,
    ITEM_CATEGORIES,
    LOST_UPLOADS_DIR,
)
from database import (
    add_found_item,
    add_lost_item,
    delete_match_and_items,
    find_active_duplicate_lost_item,
    get_all_matches,
    get_dashboard_stats,
    get_recent_found_items,
    get_recent_lost_items,
    init_db,
    reject_match_and_keep_items,
    update_match_status,
)
from matching import find_matches_for_found_item
from uipath_integration import trigger_uipath_workflow, verify_decision_token

# Ensure SQLite tables exist on startup
init_db()


def _save_uploaded_image(image_path: Optional[str], target_dir: Path, prefix: str) -> Optional[str]:
    """Validate and copy an uploaded image to the designated uploads directory."""
    if not image_path:
        return None
    src = Path(image_path)
    if not src.exists():
        return None
    # Verify it is a valid image
    with Image.open(src) as img:
        img.verify()
    ext = src.suffix.lower() or ".jpg"
    dest = target_dir / f"{prefix}_{uuid.uuid4().hex[:8]}{ext}"
    shutil.copy2(src, dest)
    return str(dest)


def _format_dashboard_data() -> Tuple[int, int, int, List[List[Any]], List[List[Any]]]:
    stats = get_dashboard_stats()
    lost_rows = [
        [
            r["item_id"],
            r["student_name"],
            r["item_name"],
            r["category"],
            r["location"],
            r["lost_date"],
            r["status"],
        ]
        for r in get_recent_lost_items(10)
    ]
    found_rows = [
        [
            r["item_id"],
            r["finder_name"],
            r["item_name"],
            r["category"],
            r["found_location"],
            r["found_date"],
            r["status"],
        ]
        for r in get_recent_found_items(10)
    ]
    return (
        stats["total_lost"],
        stats["total_found"],
        stats["total_matches"],
        lost_rows,
        found_rows,
    )


def submit_lost_item(
    student_name: str,
    mobile_number: str,
    student_email: str,
    item_name: str,
    category: str,
    description: str,
    location: str,
    lost_date: str,
    image_path: Optional[str],
) -> str:
    """Validate and store a missing-item report."""
    if not all([student_name.strip(), mobile_number.strip(), student_email.strip(), item_name.strip(), description.strip(), location.strip()]):
        return "Error: Please fill in all required fields."

    if "@" not in student_email:
        return "Error: Please enter a valid email address."

    digits = "".join(c for c in mobile_number if c.isdigit() or c == "+")
    if len(digits) < 10:
        return "Error: Please enter a valid mobile number (at least 10 digits, e.g. +919876543210)."

    existing_id = find_active_duplicate_lost_item(digits, item_name)
    if existing_id:
        return (
            f"Duplicate Report Blocked: You already have an active missing report for "
            f"**{item_name.strip()}** (ID: **{existing_id}**). Only one active report per item is allowed at a time."
        )

    try:
        saved_img = _save_uploaded_image(image_path, LOST_UPLOADS_DIR, "lost")
    except Exception as exc:
        return f"Error: Invalid image file ({exc})."

    item_id = add_lost_item(
        student_name=student_name,
        mobile_number=digits,
        student_email=student_email,
        item_name=item_name,
        category=category,
        description=description,
        location=location,
        lost_date=lost_date or str(date.today()),
        image_path=saved_img,
    )
    return f"Success! Missing item reported with ID: **{item_id}**. You will receive an email alert with the finder's details if a potential match is found."


def submit_found_item(
    finder_name: str,
    finder_mobile: str,
    finder_email: str,
    item_name: str,
    category: str,
    description: str,
    found_location: str,
    found_date: str,
    image_path: Optional[str],
) -> str:
    """Validate, store a found-item report, run matching, and trigger UiPath."""
    if not all([finder_name.strip(), finder_mobile.strip(), item_name.strip(), description.strip(), found_location.strip()]):
        return "Error: Please fill in all required fields."

    digits = "".join(c for c in finder_mobile if c.isdigit() or c == "+")
    if len(digits) < 10:
        return "Error: Please enter a valid finder mobile number (at least 10 digits, e.g. +919876543210)."

    try:
        saved_img = _save_uploaded_image(image_path, FOUND_UPLOADS_DIR, "found")
    except Exception as exc:
        return f"Error: Invalid image file ({exc})."

    item_id = add_found_item(
        finder_name=finder_name,
        finder_mobile=digits,
        item_name=item_name,
        category=category,
        description=description,
        found_location=found_location,
        found_date=found_date or str(date.today()),
        image_path=saved_img,
        finder_email=finder_email,
    )

    matches = find_matches_for_found_item(item_id)
    if not matches:
        return f"Success! Found item reported with ID: **{item_id}**. No potential matches exceeded the similarity threshold yet."

    uipath_msgs = []
    for m in matches:
        _, msg = trigger_uipath_workflow(m)
        uipath_msgs.append(f"- Match `{m['match_id']}` (Score: {m['matching_score']:.2%}): {msg}")

    return (
        f"Success! Found item reported with ID: **{item_id}**.\n\n"
        f"**{len(matches)} Potential Match(es) Detected:**\n" + "\n".join(uipath_msgs)
    )


def load_matches_table() -> Tuple[List[List[Any]], gr.update]:
    """Load all potential matches for the Potential Matches tab."""
    matches = get_all_matches()
    rows = [
        [
            m["match_id"],
            m["lost_item_name"],
            m["found_item_name"],
            f"{m['matching_score']:.1%}",
            m["lost_location"],
            m["found_location"],
            m["match_status"],
        ]
        for m in matches
    ]
    choices = [m["match_id"] for m in matches]
    return rows, gr.update(choices=choices, value=choices[0] if choices else None)


def inspect_match(match_id: str) -> str:
    """Return details for a selected match_id."""
    if not match_id:
        return "Select a Match ID to inspect."
    for m in get_all_matches():
        if m["match_id"] == match_id:
            details = (
                f"**Match ID:** {m['match_id']} | **Score:** {m['matching_score']:.1%} | **Status:** {m['match_status']}\n\n"
                f"**Lost Item ({m['lost_item_id']}):** {m['lost_item_name']} ({m['lost_category']})\n"
                f"- Description: {m['lost_description']}\n"
                f"- Last Seen: {m['lost_location']} on {m['lost_date']}\n\n"
                f"**Found Item ({m['found_item_id']}):** {m['found_item_name']} ({m['found_category']})\n"
                f"- Description: {m['found_description']}\n"
                f"- Found At: {m['found_location']} on {m['found_date']}"
            )
            return details
    return "Match not found."


def verify_or_reject_match(match_id: str, new_status: str) -> Tuple[str, List[List[Any]], gr.update]:
    """Update match status to Verified or Rejected."""
    if not match_id:
        rows, dd = load_matches_table()
        return "Please select a Match ID first.", rows, dd
    ok = update_match_status(match_id, new_status)
    rows, dd = load_matches_table()
    if ok:
        return f"Match **{match_id}** marked as **{new_status}**.", rows, dd
    return f"Could not update match {match_id}.", rows, dd


def build_app() -> gr.Blocks:
    """Construct the CampusFind Gradio interface."""
    with gr.Blocks(title="CampusFind – Smart College Lost & Found", theme=gr.themes.Soft()) as demo:
        gr.Markdown(
            "# CampusFind – Smart College Lost & Found Management System\n"
            "Report missing or found campus belongings. Automated image & text matching with UiPath + Twilio SMS alerts."
        )

        with gr.Tabs():
            # Module 1: Home / Dashboard
            with gr.Tab("Home / Dashboard"):
                with gr.Row():
                    stat_lost = gr.Number(label="Total Missing Items", value=0, interactive=False)
                    stat_found = gr.Number(label="Total Found Items", value=0, interactive=False)
                    stat_matches = gr.Number(label="Total Potential Matches", value=0, interactive=False)

                refresh_btn = gr.Button("Refresh Dashboard", variant="secondary")

                gr.Markdown("### Recent Missing-Item Reports")
                recent_lost_df = gr.Dataframe(
                    headers=["Item ID", "Student", "Item Name", "Category", "Last Seen", "Date", "Status"],
                    interactive=False,
                )

                gr.Markdown("### Recent Found-Item Reports")
                recent_found_df = gr.Dataframe(
                    headers=["Item ID", "Finder", "Item Name", "Category", "Found At", "Date", "Status"],
                    interactive=False,
                )

                refresh_btn.click(
                    fn=_format_dashboard_data,
                    outputs=[stat_lost, stat_found, stat_matches, recent_lost_df, recent_found_df],
                )
                demo.load(
                    fn=_format_dashboard_data,
                    outputs=[stat_lost, stat_found, stat_matches, recent_lost_df, recent_found_df],
                )

            # Module 2: Report Missing Item
            with gr.Tab("Report Missing Item"):
                gr.Markdown("### Report a Missing Belonging")
                with gr.Row():
                    with gr.Column():
                        l_name = gr.Textbox(label="Student Name *", placeholder="e.g. Aarav Sharma")
                        l_mobile = gr.Textbox(label="Mobile Number *", placeholder="e.g. +919876543210")
                        l_email = gr.Textbox(label="Email Address *", placeholder="e.g. aarav@college.edu")
                        l_item = gr.Textbox(label="Item Name *", placeholder="e.g. Black Wristwatch")
                        l_cat = gr.Dropdown(label="Item Category *", choices=ITEM_CATEGORIES, value=ITEM_CATEGORIES[1])
                    with gr.Column():
                        l_desc = gr.Textbox(label="Item Description *", lines=3, placeholder="Colour, brand, scratches, unique marks...")
                        l_loc = gr.Textbox(label="Location Last Seen *", placeholder="e.g. Central Library 2nd Floor")
                        l_date = gr.Textbox(label="Date Lost (YYYY-MM-DD)", value=str(date.today()))
                        l_img = gr.Image(label="Upload Photograph", type="filepath")

                l_submit = gr.Button("Submit Missing Item Report", variant="primary")
                l_status = gr.Markdown()

                l_submit.click(
                    fn=submit_lost_item,
                    inputs=[l_name, l_mobile, l_email, l_item, l_cat, l_desc, l_loc, l_date, l_img],
                    outputs=[l_status],
                )

            # Module 3: Report Found Item
            with gr.Tab("Report Found Item"):
                gr.Markdown("### Report a Found Belonging")
                with gr.Row():
                    with gr.Column():
                        f_name = gr.Textbox(label="Finder's Name *", placeholder="e.g. Priya Verma")
                        f_mobile = gr.Textbox(label="Finder's Mobile Number *", placeholder="e.g. +919876543210")
                        f_email = gr.Textbox(label="Finder's Email (for owner reply)", placeholder="e.g. priya@college.edu")
                        f_item = gr.Textbox(label="Item Name *", placeholder="e.g. Black Analog Watch")
                        f_cat = gr.Dropdown(label="Item Category *", choices=ITEM_CATEGORIES, value=ITEM_CATEGORIES[1])
                        f_desc = gr.Textbox(label="Item Description *", lines=3, placeholder="Colour, brand, condition...")
                    with gr.Column():
                        f_loc = gr.Textbox(label="Location Found *", placeholder="e.g. Central Library")
                        f_date = gr.Textbox(label="Date Found (YYYY-MM-DD)", value=str(date.today()))
                        f_img = gr.Image(label="Upload Photograph", type="filepath")

                f_submit = gr.Button("Submit Found Item & Run Matching", variant="primary")
                f_status = gr.Markdown()

                f_submit.click(
                    fn=submit_found_item,
                    inputs=[f_name, f_mobile, f_email, f_item, f_cat, f_desc, f_loc, f_date, f_img],
                    outputs=[f_status],
                )

            # Module 5: Potential Matches
            with gr.Tab("Potential Matches"):
                gr.Markdown("### Review & Verify Potential Matches")
                m_refresh = gr.Button("Load / Refresh Matches", variant="secondary")
                matches_df = gr.Dataframe(
                    headers=["Match ID", "Lost Item", "Found Item", "Score", "Lost Location", "Found Location", "Status"],
                    interactive=False,
                )

                with gr.Row():
                    match_selector = gr.Dropdown(label="Select Match ID to Inspect", choices=[])
                    inspect_btn = gr.Button("Inspect Selected Match", variant="secondary")

                m_details = gr.Markdown()

                m_refresh.click(fn=load_matches_table, outputs=[matches_df, match_selector])
                demo.load(fn=load_matches_table, outputs=[matches_df, match_selector])
                inspect_btn.click(
                    fn=inspect_match,
                    inputs=[match_selector],
                    outputs=[m_details],
                )

    return demo


def create_fastapi_app() -> FastAPI:
    """Mount Gradio onto FastAPI and expose /match-response for email Yes/No actions."""
    api = FastAPI(title="CampusFind")

    @api.get("/match-response", response_class=HTMLResponse)
    def match_response(match_id: str = "", decision: str = "", token: str = "") -> str:
        if not match_id or decision not in ("yes", "no") or not verify_decision_token(match_id, token):
            return (
                "<html><body style='font-family:sans-serif;padding:40px;'>"
                "<h2>Invalid or Expired Link</h2>"
                "<p>This CampusFind confirmation link is invalid.</p>"
                "</body></html>"
            )
        if decision == "yes":
            deleted = delete_match_and_items(match_id)
            if deleted:
                return (
                    "<html><body style='font-family:sans-serif;padding:40px;'>"
                    "<h2 style='color:#16a34a;'>Ownership Confirmed!</h2>"
                    "<p>Both your lost item request and the found item posting have been deleted from CampusFind.</p>"
                    "<p><a href='/'>Return to CampusFind</a></p>"
                    "</body></html>"
                )
            return (
                "<html><body style='font-family:sans-serif;padding:40px;'>"
                "<h2>Already Processed</h2>"
                "<p>This match was already confirmed or removed.</p>"
                "<p><a href='/'>Return to CampusFind</a></p>"
                "</body></html>"
            )
        reject_match_and_keep_items(match_id)
        return (
            "<html><body style='font-family:sans-serif;padding:40px;'>"
            "<h2 style='color:#dc2626;'>Match Dismissed</h2>"
            "<p>Thank you for letting us know. Both listings remain active for future matches.</p>"
            "<p><a href='/'>Return to CampusFind</a></p>"
            "</body></html>"
        )

    demo = build_app()
    return gr.mount_gradio_app(api, demo, path="/")


if __name__ == "__main__":
    fastapi_app = create_fastapi_app()
    uvicorn.run(fastapi_app, host=GRADIO_SERVER_NAME, port=GRADIO_SERVER_PORT)
