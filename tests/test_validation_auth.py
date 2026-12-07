"""Unit tests for public entry validation, item counts, photos, location normalisation, and PII isolation."""

from io import BytesIO
from pathlib import Path
import sqlite3

from PIL import Image
import pytest

from core.auth import (
    normalise_custom_location,
    validate_photo_bytes,
    validate_public_entry_input,
)
from core.db import (
    create_public_entry,
    fetch_public_entries,
    init_db,
    upsert_area,
    upsert_collection_point,
    wipe_demo_data,
)
from core.reports import build_csv_export


def _make_sample_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=(15, 118, 110)).save(buf, format="PNG")
    return buf.getvalue()


def _setup_test_db(tmp_path: Path) -> tuple[sqlite3.Connection, dict[str, int]]:
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)

    area_id = upsert_area(conn, "BMSIT&M Campus", "campus")
    fixed_id = upsert_collection_point(
        conn,
        area_id=area_id,
        name="Canteen (Lab Block, 1st Floor)",
        latitude=13.1342,
        longitude=77.5681,
        is_other=0,
    )
    other_id = upsert_collection_point(
        conn,
        area_id=area_id,
        name="Other (enter manually)",
        latitude=None,
        longitude=None,
        is_other=1,
    )
    return conn, {"area_id": area_id, "fixed_id": fixed_id, "other_id": other_id}


def test_item_count_and_required_field_validation():
    sample_img = _make_sample_png_bytes()

    with pytest.raises(ValueError, match="between 1 and"):
        validate_public_entry_input(
            point_id=1,
            is_other=False,
            plastic_type_id=1,
            item_count=0,
            entry_date="2026-10-10",
            photo_bytes=sample_img,
        )

    with pytest.raises(ValueError, match="between 1 and"):
        validate_public_entry_input(
            point_id=1,
            is_other=False,
            plastic_type_id=1,
            item_count=-3,
            entry_date="2026-10-10",
            photo_bytes=sample_img,
        )

    with pytest.raises(ValueError, match="valid location"):
        validate_public_entry_input(
            point_id=None,
            is_other=False,
            plastic_type_id=1,
            item_count=5,
            entry_date="2026-10-10",
            photo_bytes=sample_img,
        )


def test_photo_required_and_must_be_valid_image():
    with pytest.raises(ValueError, match="click or upload a photo"):
        validate_photo_bytes(None)

    with pytest.raises(ValueError, match="not a valid image"):
        validate_photo_bytes(b"not-an-image")

    assert validate_photo_bytes(_make_sample_png_bytes()) == ".png"


def test_custom_location_required_only_for_other_and_normalised():
    sample_img = _make_sample_png_bytes()

    fixed = validate_public_entry_input(
        point_id=1,
        is_other=False,
        plastic_type_id=4,
        item_count=2,
        entry_date="2026-10-10",
        custom_location="Should be cleared",
        photo_bytes=sample_img,
    )
    assert fixed.custom_location is None

    with pytest.raises(ValueError, match="specify the location"):
        validate_public_entry_input(
            point_id=6,
            is_other=True,
            plastic_type_id=1,
            item_count=3,
            entry_date="2026-10-10",
            custom_location="   ",
            photo_bytes=sample_img,
        )

    with pytest.raises(ValueError, match="between 3 and 60"):
        validate_public_entry_input(
            point_id=6,
            is_other=True,
            plastic_type_id=1,
            item_count=3,
            entry_date="2026-10-10",
            custom_location="AB",
            photo_bytes=sample_img,
        )

    assert normalise_custom_location("seminar hall") == "Seminar Hall"
    assert normalise_custom_location(" Seminar  Hall ") == "Seminar Hall"

    other_entry = validate_public_entry_input(
        point_id=6,
        is_other=True,
        plastic_type_id=2,
        item_count=6,
        entry_date="2026-10-10",
        custom_location="  seminar   hall ",
        photo_bytes=sample_img,
    )
    assert other_entry.custom_location == "Seminar Hall"


def test_public_entry_with_photo_saves_and_excludes_pii(tmp_path: Path):
    conn, ids = _setup_test_db(tmp_path)
    uploads = tmp_path / "uploads"
    sample_img = _make_sample_png_bytes()
    try:
        # Public submission without photo must fail
        with pytest.raises(ValueError, match="click or upload a photo"):
            create_public_entry(
                conn,
                point_id=ids["fixed_id"],
                plastic_type_id=1,
                item_count=4,
                entry_date="2026-10-10",
                photo_bytes=None,
                uploads_dir=uploads,
                require_photo=True,
            )

        # Public submission with valid photo succeeds (recorded_by is NULL)
        create_public_entry(
            conn,
            point_id=ids["fixed_id"],
            plastic_type_id=4,  # Glass Bottles (0.250 kg each)
            item_count=4,
            entry_date="2026-10-10",
            custom_location="Ignored text",
            photo_bytes=sample_img,
            uploads_dir=uploads,
            require_photo=True,
            is_demo=True,
        )
        create_public_entry(
            conn,
            point_id=ids["other_id"],
            plastic_type_id=2,  # Polythene & Wrappers (0.008 kg each)
            item_count=10,
            entry_date="2026-10-11",
            custom_location="  seminar   hall ",
            photo_bytes=sample_img,
            uploads_dir=uploads,
            require_photo=True,
            is_demo=False,
        )

        public_df = fetch_public_entries(conn)
        assert "username" not in public_df.columns
        assert "recorded_by" not in public_df.columns
        assert len(public_df) == 2

        fixed_row = public_df.loc[public_df["point_id"] == ids["fixed_id"]].iloc[0]
        assert fixed_row["custom_location"] is None
        assert fixed_row["item_count"] == 4
        assert fixed_row["weight_kg"] == pytest.approx(1.0)
        assert len(list(uploads.glob("*.png"))) == 2

        other_row = public_df.loc[public_df["point_id"] == ids["other_id"]].iloc[0]
        assert other_row["custom_location"] == "Seminar Hall"
        assert other_row["plastic_type"] == "Polythene & Wrappers"

        csv_text = build_csv_export(public_df).decode("utf-8")
        assert "item_count" in csv_text
        assert "recorded_by" not in csv_text

        wiped = wipe_demo_data(conn)
        assert wiped["entries_deleted"] == 1
        assert len(fetch_public_entries(conn)) == 1
    finally:
        conn.close()
