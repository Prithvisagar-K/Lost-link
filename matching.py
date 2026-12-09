"""
Automatic Item Matching Engine for CampusFind.
Combines OpenCV image similarity, TF-IDF/SequenceMatcher text similarity,
and metadata (category, colour, location) similarity.
"""

import difflib
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import cv2
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config import (
    IMAGE_WEIGHT,
    MATCH_THRESHOLD,
    METADATA_WEIGHT,
    TEXT_WEIGHT,
)
from database import (
    create_match,
    get_active_lost_items,
    get_found_item_by_id,
)

COMMON_COLORS: Set[str] = {
    "black", "white", "red", "blue", "green", "yellow", "orange",
    "purple", "pink", "brown", "grey", "gray", "silver", "gold",
    "navy", "maroon", "beige", "tan", "cyan", "teal",
}


def compute_image_similarity(img_path1: Optional[str], img_path2: Optional[str]) -> float:
    """
    Compare two images using OpenCV HSV histogram correlation and ORB keypoint matching.
    Returns a similarity score between 0.0 and 1.0.
    """
    if not img_path1 or not img_path2:
        return 0.0
    if not os.path.exists(img_path1) or not os.path.exists(img_path2):
        return 0.0

    img1 = cv2.imread(img_path1)
    img2 = cv2.imread(img_path2)
    if img1 is None or img2 is None:
        return 0.0

    # Resize to standard dimensions for consistent comparison
    size = (256, 256)
    img1_resized = cv2.resize(img1, size)
    img2_resized = cv2.resize(img2, size)

    # 1. HSV Color Histogram Similarity
    hsv1 = cv2.cvtColor(img1_resized, cv2.COLOR_BGR2HSV)
    hsv2 = cv2.cvtColor(img2_resized, cv2.COLOR_BGR2HSV)

    hist1 = cv2.calcHist([hsv1], [0, 1], None, [50, 60], [0, 180, 0, 256])
    hist2 = cv2.calcHist([hsv2], [0, 1], None, [50, 60], [0, 180, 0, 256])
    cv2.normalize(hist1, hist1, 0, 1, cv2.NORM_MINMAX)
    cv2.normalize(hist2, hist2, 0, 1, cv2.NORM_MINMAX)

    hist_corr = cv2.compareHist(hist1, hist2, cv2.HISTCMP_CORREL)
    hist_score = max(0.0, min(1.0, (hist_corr + 1.0) / 2.0))

    # 2. ORB Structural Keypoint Similarity
    gray1 = cv2.cvtColor(img1_resized, cv2.COLOR_BGR2GRAY)
    gray2 = cv2.cvtColor(img2_resized, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(nfeatures=500)
    kp1, des1 = orb.detectAndCompute(gray1, None)
    kp2, des2 = orb.detectAndCompute(gray2, None)

    orb_score = 0.0
    if des1 is not None and des2 is not None and len(kp1) > 0 and len(kp2) > 0:
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = bf.match(des1, des2)
        good_matches = [m for m in matches if m.distance < 55]
        denom = max(1, min(len(kp1), len(kp2)))
        orb_score = min(1.0, len(good_matches) / (denom * 0.4))

    return round(0.65 * hist_score + 0.35 * orb_score, 4)


def compute_text_similarity(text1: str, text2: str) -> float:
    """
    Compare two text strings using TF-IDF cosine similarity and SequenceMatcher.
    Returns a score between 0.0 and 1.0.
    """
    t1 = (text1 or "").strip().lower()
    t2 = (text2 or "").strip().lower()
    if not t1 or not t2:
        return 0.0

    seq_score = difflib.SequenceMatcher(None, t1, t2).ratio()

    tfidf_score = 0.0
    try:
        vectorizer = TfidfVectorizer(stop_words="english")
        tfidf = vectorizer.fit_transform([t1, t2])
        tfidf_score = float(cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0])
    except ValueError:
        # Happens if both texts contain only stop words
        tfidf_score = seq_score

    return round(0.6 * tfidf_score + 0.4 * seq_score, 4)


def _extract_colors(text: str) -> Set[str]:
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    return words.intersection(COMMON_COLORS)


def compute_metadata_similarity(lost_item: Dict[str, Any], found_item: Dict[str, Any]) -> float:
    """
    Compare category, extracted colours, and campus locations.
    Returns a score between 0.0 and 1.0.
    """
    # Category match
    cat_lost = (lost_item.get("category") or "").strip().lower()
    cat_found = (found_item.get("category") or "").strip().lower()
    cat_score = 1.0 if cat_lost == cat_found else 0.0

    # Colour overlap
    lost_text = f"{lost_item.get('item_name', '')} {lost_item.get('description', '')}"
    found_text = f"{found_item.get('item_name', '')} {found_item.get('description', '')}"
    colors_lost = _extract_colors(lost_text)
    colors_found = _extract_colors(found_text)
    if colors_lost and colors_found:
        color_score = len(colors_lost & colors_found) / len(colors_lost | colors_found)
    elif not colors_lost and not colors_found:
        color_score = 0.5
    else:
        color_score = 0.0

    # Location similarity
    loc_lost = (lost_item.get("location") or "").strip().lower()
    loc_found = (found_item.get("found_location") or "").strip().lower()
    loc_score = difflib.SequenceMatcher(None, loc_lost, loc_found).ratio()

    return round(0.45 * cat_score + 0.30 * color_score + 0.25 * loc_score, 4)


def compute_overall_match_score(
    lost_item: Dict[str, Any], found_item: Dict[str, Any]
) -> Tuple[float, Dict[str, float]]:
    """
    Compute the weighted overall similarity score between a lost item and a found item.
    Returns (overall_score, breakdown_dict).
    """
    img_score = compute_image_similarity(
        lost_item.get("image_path"), found_item.get("image_path")
    )

    lost_full_text = f"{lost_item.get('item_name', '')} {lost_item.get('description', '')}"
    found_full_text = f"{found_item.get('item_name', '')} {found_item.get('description', '')}"
    text_score = compute_text_similarity(lost_full_text, found_full_text)

    meta_score = compute_metadata_similarity(lost_item, found_item)

    # If neither item has an image, redistribute image weight to text & metadata
    if not lost_item.get("image_path") or not found_item.get("image_path"):
        overall = 0.65 * text_score + 0.35 * meta_score
    else:
        overall = (
            IMAGE_WEIGHT * img_score
            + TEXT_WEIGHT * text_score
            + METADATA_WEIGHT * meta_score
        )

    breakdown = {
        "image_score": img_score,
        "text_score": text_score,
        "metadata_score": meta_score,
        "overall_score": round(overall, 4),
    }
    return round(overall, 4), breakdown


def find_matches_for_found_item(
    found_item_id: str, threshold: float = MATCH_THRESHOLD
) -> List[Dict[str, Any]]:
    """
    Compare a newly reported found item against all active lost items.
    Creates Match records in SQLite for pairs meeting the threshold.
    """
    found_item = get_found_item_by_id(found_item_id)
    if not found_item:
        return []

    active_lost = get_active_lost_items()
    detected_matches: List[Dict[str, Any]] = []

    for lost_item in active_lost:
        score, breakdown = compute_overall_match_score(lost_item, found_item)
        if score >= threshold:
            match_id = create_match(lost_item["item_id"], found_item_id, score)
            detected_matches.append(
                {
                    "match_id": match_id,
                    "lost_item_id": lost_item["item_id"],
                    "found_item_id": found_item_id,
                    "matching_score": score,
                    "breakdown": breakdown,
                    "owner_name": lost_item["student_name"],
                    "mobile_number": lost_item["mobile_number"],
                    "owner_email": lost_item.get("student_email", ""),
                    "lost_item_name": lost_item["item_name"],
                    "found_item_name": found_item["item_name"],
                    "found_description": found_item.get("description", ""),
                    "found_location": found_item.get("found_location", ""),
                    "found_date": found_item.get("found_date", ""),
                    "finder_name": found_item.get("finder_name", "Unknown"),
                    "finder_mobile": found_item.get("finder_mobile", "N/A"),
                    "finder_email": found_item.get("finder_email", ""),
                }
            )

    detected_matches.sort(key=lambda x: x["matching_score"], reverse=True)
    return detected_matches
