"""
SQLite database module for CampusFind.
Manages Users, Lost_Items, Found_Items, Matches, and Notifications tables.
"""

import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import DB_PATH


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with row_factory enabled."""
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Initialize all required SQLite tables if they do not exist."""
    conn = get_connection()
    try:
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Users (
                user_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                mobile_number TEXT NOT NULL,
                email TEXT DEFAULT ''
            );
            """
        )

        user_cols = [r[1] for r in cursor.execute("PRAGMA table_info(Users)").fetchall()]
        if "email" not in user_cols:
            cursor.execute("ALTER TABLE Users ADD COLUMN email TEXT DEFAULT '';")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Lost_Items (
                item_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT NOT NULL,
                lost_date TEXT NOT NULL,
                image_path TEXT,
                status TEXT NOT NULL DEFAULT 'Active',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES Users(user_id)
            );
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Found_Items (
                item_id TEXT PRIMARY KEY,
                finder_name TEXT NOT NULL,
                finder_mobile TEXT DEFAULT '',
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                found_location TEXT NOT NULL,
                found_date TEXT NOT NULL,
                image_path TEXT,
                status TEXT NOT NULL DEFAULT 'Active',
                created_at TEXT NOT NULL
            );
            """
        )

        # Ensure finder_mobile and finder_email columns exist on older databases
        cols = [r[1] for r in cursor.execute("PRAGMA table_info(Found_Items)").fetchall()]
        if "finder_mobile" not in cols:
            cursor.execute("ALTER TABLE Found_Items ADD COLUMN finder_mobile TEXT DEFAULT '';")
        if "finder_email" not in cols:
            cursor.execute("ALTER TABLE Found_Items ADD COLUMN finder_email TEXT DEFAULT '';")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Matches (
                match_id TEXT PRIMARY KEY,
                lost_item_id TEXT NOT NULL,
                found_item_id TEXT NOT NULL,
                matching_score REAL NOT NULL,
                match_status TEXT NOT NULL DEFAULT 'Pending Verification',
                created_at TEXT NOT NULL,
                FOREIGN KEY (lost_item_id) REFERENCES Lost_Items(item_id),
                FOREIGN KEY (found_item_id) REFERENCES Found_Items(item_id)
            );
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Notifications (
                notification_id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL,
                mobile_number TEXT NOT NULL,
                message TEXT NOT NULL,
                notification_status TEXT NOT NULL DEFAULT 'Pending',
                sent_at TEXT,
                FOREIGN KEY (match_id) REFERENCES Matches(match_id)
            );
            """
        )

        conn.commit()
    finally:
        conn.close()


def _generate_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def get_or_create_user(name: str, mobile_number: str, email: str = "") -> str:
    """Find an existing user by mobile number or create a new one."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id FROM Users WHERE mobile_number = ?",
            (mobile_number.strip(),),
        )
        row = cur.fetchone()
        if row:
            if email.strip():
                cur.execute(
                    "UPDATE Users SET email = ? WHERE user_id = ?",
                    (email.strip(), row["user_id"]),
                )
                conn.commit()
            return row["user_id"]

        user_id = _generate_id("USR")
        cur.execute(
            "INSERT INTO Users (user_id, name, mobile_number, email) VALUES (?, ?, ?, ?)",
            (user_id, name.strip(), mobile_number.strip(), email.strip()),
        )
        conn.commit()
        return user_id
    finally:
        conn.close()


def find_active_duplicate_lost_item(mobile_number: str, item_name: str) -> Optional[str]:
    """Return existing active lost item_id if the same user already reported this item."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT l.item_id
            FROM Lost_Items l
            JOIN Users u ON l.user_id = u.user_id
            WHERE u.mobile_number = ? AND LOWER(TRIM(l.item_name)) = LOWER(TRIM(?))
              AND l.status = 'Active'
            LIMIT 1
            """,
            (mobile_number.strip(), item_name.strip()),
        ).fetchone()
        return row["item_id"] if row else None
    finally:
        conn.close()


def add_lost_item(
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
    """Insert a new missing item report and return its unique item_id."""
    user_id = get_or_create_user(student_name, mobile_number, student_email)
    item_id = _generate_id("LOST")
    now = datetime.now().isoformat(timespec="seconds")

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO Lost_Items (
                item_id, user_id, item_name, category, description,
                location, lost_date, image_path, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?)
            """,
            (
                item_id,
                user_id,
                item_name.strip(),
                category.strip(),
                description.strip(),
                location.strip(),
                lost_date.strip(),
                image_path,
                now,
            ),
        )
        conn.commit()
        return item_id
    finally:
        conn.close()


def add_found_item(
    finder_name: str,
    finder_mobile: str,
    item_name: str,
    category: str,
    description: str,
    found_location: str,
    found_date: str,
    image_path: Optional[str],
    finder_email: str = "",
) -> str:
    """Insert a new found item report and return its unique item_id."""
    item_id = _generate_id("FOUND")
    now = datetime.now().isoformat(timespec="seconds")

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO Found_Items (
                item_id, finder_name, finder_mobile, finder_email, item_name, category, description,
                found_location, found_date, image_path, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?)
            """,
            (
                item_id,
                finder_name.strip(),
                finder_mobile.strip(),
                finder_email.strip(),
                item_name.strip(),
                category.strip(),
                description.strip(),
                found_location.strip(),
                found_date.strip(),
                image_path,
                now,
            ),
        )
        conn.commit()
        return item_id
    finally:
        conn.close()


def get_active_lost_items() -> List[Dict[str, Any]]:
    """Return all active lost items joined with user info."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT l.*, u.name AS student_name, u.mobile_number, u.email AS student_email
            FROM Lost_Items l
            JOIN Users u ON l.user_id = u.user_id
            WHERE l.status = 'Active'
            ORDER BY l.created_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_found_item_by_id(item_id: str) -> Optional[Dict[str, Any]]:
    """Return a single found item by ID."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM Found_Items WHERE item_id = ?", (item_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_recent_lost_items(limit: int = 10) -> List[Dict[str, Any]]:
    """Return recent active lost items (without exposing mobile numbers)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT l.item_id, u.name AS student_name, l.item_name, l.category,
                   l.location, l.lost_date, l.status, l.created_at
            FROM Lost_Items l
            JOIN Users u ON l.user_id = u.user_id
            WHERE l.status = 'Active'
            ORDER BY l.created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_found_items(limit: int = 10) -> List[Dict[str, Any]]:
    """Return recent active found items."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT item_id, finder_name, item_name, category,
                   found_location, found_date, status, created_at
            FROM Found_Items
            WHERE status IN ('Active', 'Available')
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_match(
    lost_item_id: str, found_item_id: str, matching_score: float
) -> str:
    """Create a potential match record if one does not already exist for this pair."""
    conn = get_connection()
    try:
        existing = conn.execute(
            """
            SELECT match_id FROM Matches
            WHERE lost_item_id = ? AND found_item_id = ?
            """,
            (lost_item_id, found_item_id),
        ).fetchone()
        if existing:
            return existing["match_id"]

        match_id = _generate_id("MATCH")
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO Matches (
                match_id, lost_item_id, found_item_id,
                matching_score, match_status, created_at
            ) VALUES (?, ?, ?, ?, 'Pending Verification', ?)
            """,
            (match_id, lost_item_id, found_item_id, round(matching_score, 4), now),
        )
        conn.commit()
        return match_id
    finally:
        conn.close()


def get_all_matches() -> List[Dict[str, Any]]:
    """Return all potential matches with lost and found item details (no mobile numbers)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                m.match_id,
                m.lost_item_id,
                m.found_item_id,
                m.matching_score,
                m.match_status,
                m.created_at,
                l.item_name AS lost_item_name,
                l.description AS lost_description,
                l.location AS lost_location,
                l.lost_date,
                l.image_path AS lost_image_path,
                l.category AS lost_category,
                u.name AS owner_name,
                f.item_name AS found_item_name,
                f.description AS found_description,
                f.found_location,
                f.found_date,
                f.image_path AS found_image_path,
                f.category AS found_category,
                f.finder_name
            FROM Matches m
            JOIN Lost_Items l ON m.lost_item_id = l.item_id
            JOIN Users u ON l.user_id = u.user_id
            JOIN Found_Items f ON m.found_item_id = f.item_id
            ORDER BY m.matching_score DESC, m.created_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_match_status(match_id: str, new_status: str) -> bool:
    """Update match_status (e.g., 'Verified', 'Rejected', 'Pending Verification')."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "UPDATE Matches SET match_status = ? WHERE match_id = ?",
            (new_status, match_id),
        )
        if new_status == "Verified":
            row = conn.execute(
                "SELECT lost_item_id, found_item_id FROM Matches WHERE match_id = ?",
                (match_id,),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE Lost_Items SET status = 'Matched' WHERE item_id = ?",
                    (row["lost_item_id"],),
                )
                conn.execute(
                    "UPDATE Found_Items SET status = 'Matched' WHERE item_id = ?",
                    (row["found_item_id"],),
                )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def has_notification_been_sent(match_id: str) -> bool:
    """Check if an SMS notification has already been sent for this match_id."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT notification_id FROM Notifications
            WHERE match_id = ? AND notification_status = 'Sent'
            """,
            (match_id,),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def record_notification(
    match_id: str,
    mobile_number: str,
    message: str,
    status: str,
) -> str:
    """Insert a notification record in the Notifications table."""
    notification_id = _generate_id("NOTIF")
    now = datetime.now().isoformat(timespec="seconds") if status == "Sent" else None
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO Notifications (
                notification_id, match_id, mobile_number,
                message, notification_status, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (notification_id, match_id, mobile_number, message, status, now),
        )
        conn.commit()
        return notification_id
    finally:
        conn.close()


def delete_match_and_items(match_id: str) -> bool:
    """Delete the lost item request, found item posting, and related match/notifications."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT lost_item_id, found_item_id FROM Matches WHERE match_id = ?",
            (match_id,),
        ).fetchone()
        if not row:
            return False
        lost_id = row["lost_item_id"]
        found_id = row["found_item_id"]

        related_matches = [
            r[0]
            for r in conn.execute(
                "SELECT match_id FROM Matches WHERE lost_item_id = ? OR found_item_id = ?",
                (lost_id, found_id),
            ).fetchall()
        ]
        for mid in related_matches:
            conn.execute("DELETE FROM Notifications WHERE match_id = ?", (mid,))
        conn.execute(
            "DELETE FROM Matches WHERE lost_item_id = ? OR found_item_id = ?",
            (lost_id, found_id),
        )
        conn.execute("DELETE FROM Lost_Items WHERE item_id = ?", (lost_id,))
        conn.execute("DELETE FROM Found_Items WHERE item_id = ?", (found_id,))
        conn.commit()
        return True
    finally:
        conn.close()


def reject_match_and_keep_items(match_id: str) -> bool:
    """Mark match as Rejected and ensure both lost and found items remain Active."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT lost_item_id, found_item_id FROM Matches WHERE match_id = ?",
            (match_id,),
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "UPDATE Matches SET match_status = 'Rejected' WHERE match_id = ?",
            (match_id,),
        )
        conn.execute(
            "UPDATE Lost_Items SET status = 'Active' WHERE item_id = ?",
            (row["lost_item_id"],),
        )
        conn.execute(
            "UPDATE Found_Items SET status = 'Active' WHERE item_id = ?",
            (row["found_item_id"],),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def mark_match_items_resolved(match_id: str) -> None:
    """Mark the lost item, found item, and match as resolved once the owner is emailed."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT lost_item_id, found_item_id FROM Matches WHERE match_id = ?",
            (match_id,),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE Lost_Items SET status = 'Resolved' WHERE item_id = ?",
                (row["lost_item_id"],),
            )
            conn.execute(
                "UPDATE Found_Items SET status = 'Resolved' WHERE item_id = ?",
                (row["found_item_id"],),
            )
            conn.execute(
                "UPDATE Matches SET match_status = 'Notified' WHERE match_id = ?",
                (match_id,),
            )
            conn.commit()
    finally:
        conn.close()


def get_dashboard_stats() -> Dict[str, int]:
    """Return aggregate counts for active listings on the Home/Dashboard."""
    conn = get_connection()
    try:
        lost_count = conn.execute("SELECT COUNT(*) FROM Lost_Items WHERE status = 'Active'").fetchone()[0]
        found_count = conn.execute("SELECT COUNT(*) FROM Found_Items WHERE status IN ('Active', 'Available')").fetchone()[0]
        match_count = conn.execute("SELECT COUNT(*) FROM Matches").fetchone()[0]
        return {
            "total_lost": lost_count,
            "total_found": found_count,
            "total_matches": match_count,
        }
    finally:
        conn.close()
