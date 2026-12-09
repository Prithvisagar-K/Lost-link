"""
Configuration module for CampusFind – Smart College Lost & Found Management System.
Loads environment variables and defines application paths and matching thresholds.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory
BASE_DIR = Path(__file__).resolve().parent

# Load .env file if present
load_dotenv(BASE_DIR / ".env")

# Directory paths
DATABASE_DIR = BASE_DIR / "database"
DB_PATH = DATABASE_DIR / "campusfind.db"

UPLOADS_DIR = BASE_DIR / "uploads"
LOST_UPLOADS_DIR = UPLOADS_DIR / "lost"
FOUND_UPLOADS_DIR = UPLOADS_DIR / "found"

LOGS_DIR = BASE_DIR / "logs"
AUTOMATION_LOG_PATH = LOGS_DIR / "automation.log"

UIPATH_DIR = BASE_DIR / "uipath" / "CampusFindAutomation"
UIPATH_QUEUE_DIR = UIPATH_DIR / "queue"
UIPATH_PROJECT_PATH = os.getenv(
    "UIPATH_PROJECT_PATH", str(UIPATH_DIR / "project.json")
)
UIPATH_ROBOT_PATH = os.getenv("UIPATH_ROBOT_PATH", "")

# Ensure required directories exist
for _dir in (DATABASE_DIR, LOST_UPLOADS_DIR, FOUND_UPLOADS_DIR, LOGS_DIR, UIPATH_DIR, UIPATH_QUEUE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# SMTP Email Configuration (from environment variables only)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", SMTP_USER)

# Matching Engine Thresholds
MATCH_THRESHOLD = float(os.getenv("MATCH_THRESHOLD", "0.55"))
IMAGE_WEIGHT = float(os.getenv("IMAGE_WEIGHT", "0.45"))
TEXT_WEIGHT = float(os.getenv("TEXT_WEIGHT", "0.35"))
METADATA_WEIGHT = float(os.getenv("METADATA_WEIGHT", "0.20"))

# Gradio Server Configuration
GRADIO_SERVER_NAME = os.getenv("GRADIO_SERVER_NAME", "127.0.0.1")
GRADIO_SERVER_PORT = int(os.getenv("GRADIO_SERVER_PORT", "7860"))
APP_URL = os.getenv("APP_URL", f"http://{GRADIO_SERVER_NAME}:{GRADIO_SERVER_PORT}")

# Item Categories
ITEM_CATEGORIES = [
    "Electronics",
    "Watches & Jewelry",
    "Wallets & Bags",
    "Keys & ID Cards",
    "Books & Stationery",
    "Clothing & Accessories",
    "Water Bottles & Gear",
    "Other",
]

DEFAULT_SMS_MESSAGE = (
    "CampusFind Alert: A possible match has been found for your missing item. "
    "Please log in to CampusFind to view the details and verify your item."
)
