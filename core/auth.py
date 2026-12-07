"""Validation, location normalisation, photo checking, and optional auth helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
import re
import sqlite3
from typing import Any

import bcrypt
from PIL import Image, UnidentifiedImageError

MIN_CUSTOM_LOCATION_LEN = 3
MAX_CUSTOM_LOCATION_LEN = 60
MAX_ITEM_COUNT = 50000


@dataclass(frozen=True)
class ValidatedPublicEntry:
    """Validated and normalised public waste report ready for persistence."""

    point_id: int
    plastic_type_id: int
    item_count: int
    entry_date: str
    custom_location: str | None
    notes: str | None
    photo_ext: str | None


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt and return a UTF-8 string."""
    if not password:
        raise ValueError("Password cannot be empty.")
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str | bytes) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not password_hash:
        return False
    try:
        hash_bytes = (
            password_hash.encode("utf-8")
            if isinstance(password_hash, str)
            else password_hash
        )
        return bcrypt.checkpw(password.encode("utf-8"), hash_bytes)
    except (ValueError, TypeError):
        return False


def authenticate_user(
    conn: sqlite3.Connection,
    username: str,
    password: str,
) -> dict[str, Any] | None:
    """Authenticate a volunteer by username and password."""
    clean_username = (username or "").strip()
    if not clean_username or not password:
        return None

    row = conn.execute(
        "SELECT id, username, password_hash FROM users WHERE username = ?",
        (clean_username,),
    ).fetchone()
    if row is None:
        return None

    if not verify_password(password, row["password_hash"]):
        return None

    return {"id": int(row["id"]), "username": str(row["username"])}


def normalise_custom_location(value: str | None) -> str | None:
    """Strip, collapse repeated whitespace, and title-case a manual location."""
    if value is None:
        return None
    collapsed = re.sub(r"\s+", " ", value.strip())
    if not collapsed:
        return None
    return collapsed.title()


def _parse_entry_date(entry_date: date | datetime | str | None) -> str:
    """Validate and format an entry date as ISO ``YYYY-MM-DD``."""
    if entry_date is None:
        raise ValueError("Collection date is required.")
    if isinstance(entry_date, datetime):
        return entry_date.date().isoformat()
    if isinstance(entry_date, date):
        return entry_date.isoformat()
    if isinstance(entry_date, str):
        text = entry_date.strip()
        if not text:
            raise ValueError("Collection date is required.")
        return date.fromisoformat(text).isoformat()
    raise ValueError("Collection date must be a valid date.")


def validate_photo_bytes(
    photo_bytes: bytes | None,
    max_mb: int = 10,
) -> str:
    """Verify uploaded or camera-captured photo bytes are a valid image."""
    if not photo_bytes:
        raise ValueError("Please click or upload a photo of the waste item(s) before submitting.")

    max_bytes = max_mb * 1024 * 1024
    if len(photo_bytes) > max_bytes:
        raise ValueError(f"Photo size must be {max_mb} MB or smaller.")

    try:
        with Image.open(BytesIO(photo_bytes)) as img:
            img.verify()
            fmt = (img.format or "JPEG").upper()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("Uploaded file is not a valid image (JPG, PNG, or WEBP).") from exc

    ext_map = {
        "JPEG": ".jpg",
        "JPG": ".jpg",
        "PNG": ".png",
        "WEBP": ".webp",
    }
    return ext_map.get(fmt, ".jpg")


def validate_public_entry_input(
    *,
    point_id: int | None,
    is_other: bool,
    plastic_type_id: int | None,
    item_count: int | None,
    entry_date: date | datetime | str | None,
    custom_location: str | None = None,
    notes: str | None = None,
    photo_bytes: bytes | None = None,
    require_photo: bool = True,
    max_photo_mb: int = 10,
) -> ValidatedPublicEntry:
    """Validate all fields for an open public waste report.

    Enforces ``item_count >= 1``, required location & waste type, conditional
    normalised ``custom_location`` for ``Other``, and required photo capture.
    """
    if point_id is None or isinstance(point_id, bool) or not isinstance(point_id, int) or point_id <= 0:
        raise ValueError("Please select a valid location.")

    if (
        plastic_type_id is None
        or isinstance(plastic_type_id, bool)
        or not isinstance(plastic_type_id, int)
        or plastic_type_id <= 0
    ):
        raise ValueError("Please select what kind of waste you found/dropped.")

    if item_count is None or isinstance(item_count, bool):
        raise ValueError("Approximate item count is required.")
    try:
        numeric_count = int(item_count)
    except (TypeError, ValueError) as exc:
        raise ValueError("Approximate item count must be a whole number.") from exc

    if numeric_count < 1 or numeric_count > MAX_ITEM_COUNT:
        raise ValueError(f"Approximate item count must be between 1 and {MAX_ITEM_COUNT}.")

    iso_date = _parse_entry_date(entry_date)

    if is_other:
        normalised_location = normalise_custom_location(custom_location)
        if not normalised_location:
            raise ValueError("Please specify the location when 'Other (enter manually)' is selected.")
        if (
            len(normalised_location) < MIN_CUSTOM_LOCATION_LEN
            or len(normalised_location) > MAX_CUSTOM_LOCATION_LEN
        ):
            raise ValueError(
                f"Specified location must be between {MIN_CUSTOM_LOCATION_LEN} "
                f"and {MAX_CUSTOM_LOCATION_LEN} characters."
            )
    else:
        normalised_location = None

    photo_ext: str | None = None
    if require_photo:
        photo_ext = validate_photo_bytes(photo_bytes, max_mb=max_photo_mb)
    elif photo_bytes:
        photo_ext = validate_photo_bytes(photo_bytes, max_mb=max_photo_mb)

    clean_notes = (
        re.sub(r"\s+", " ", notes.strip())
        if isinstance(notes, str) and notes.strip()
        else None
    )

    return ValidatedPublicEntry(
        point_id=point_id,
        plastic_type_id=plastic_type_id,
        item_count=numeric_count,
        entry_date=iso_date,
        custom_location=normalised_location,
        notes=clean_notes,
        photo_ext=photo_ext,
    )
