"""Seed setup CSV data and 45-day demo dataset into SQLite.

Usage:
    python scripts/seed.py              # Load setup CSVs and create demo data if absent
    python scripts/seed.py --wipe-demo  # Remove demo entries so real pilot starts clean
    python scripts/seed.py --reseed     # Wipe demo entries and regenerate them
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path
import random
import sqlite3
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.db import (
    create_public_entry,
    get_connection,
    has_demo_data,
    init_db,
    load_setup_csvs,
    wipe_demo_data,
)

SETUP_DIR = PROJECT_ROOT / "data" / "setup"


def load_setup_data(conn: sqlite3.Connection, setup_dir: Path = SETUP_DIR) -> dict[str, int]:
    """Load areas, collection points, baselines, and volunteers from CSV files."""
    return load_setup_csvs(conn, setup_dir=setup_dir)


def seed_demo_entries(
    conn: sqlite3.Connection,
    *,
    days: int = 45,
    end_date: date | None = None,
    seed: int = 42,
) -> int:
    """Create ~45 days of realistic demo entries using everyday waste items & counts."""
    if has_demo_data(conn):
        return 0

    rng = random.Random(seed)
    ref_end = end_date or date.today()
    start_day = ref_end - timedelta(days=days - 1)

    points = conn.execute(
        "SELECT id, name, is_other FROM collection_points WHERE active = 1 ORDER BY id ASC"
    ).fetchall()
    fixed_points = [dict(p) for p in points if int(p["is_other"]) == 0]
    other_points = [dict(p) for p in points if int(p["is_other"]) == 1]

    # (min_items, max_items, category_ids): heavier at Canteen & Hostel, lighter at Parking
    item_profiles: dict[str, tuple[int, int, list[int]]] = {
        "Canteen (Lab Block, 1st Floor)": (25, 85, [1, 2, 3, 4, 5, 6]),
        "Hostel": (20, 65, [1, 2, 3, 4, 6, 7]),
        "Library": (6, 22, [1, 2, 6, 7]),
        "Bike Parking": (4, 15, [1, 2, 5, 7]),
        "Car Parking": (3, 14, [1, 2, 5, 7]),
    }

    created_count = 0
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        iso_day = day.isoformat()
        trend_factor = 1.12 - 0.20 * (offset / max(days - 1, 1))
        is_weekend = day.weekday() >= 5

        for pt in fixed_points:
            name = str(pt["name"])
            if is_weekend and name in ("Library", "Bike Parking", "Car Parking") and rng.random() < 0.55:
                continue

            low, high, cat_choices = item_profiles.get(name, (5, 20, [1, 2, 6]))
            count = max(1, int(round(rng.randint(low, high) * trend_factor)))
            cat_id = rng.choice(cat_choices)
            notes = "Weekend campus bin report" if is_weekend else "Daily campus waste report"
            create_public_entry(
                conn,
                point_id=int(pt["id"]),
                plastic_type_id=cat_id,
                item_count=count,
                entry_date=iso_day,
                custom_location=None,
                notes=notes,
                photo_bytes=None,
                require_photo=False,
                is_demo=True,
            )
            created_count += 1

    if other_points:
        other_point_id = int(other_points[0]["id"])
        manual_events = [
            (4, "Seminar Hall", 1, 45, "Tech talk water bottles"),
            (9, "Sports Ground", 5, 35, "Inter-department cricket cold drink cans"),
            (14, "Seminar Hall", 3, 40, "Workshop food containers"),
            (20, "Auditorium Foyer", 2, 60, "Cultural fest polythene wrappers"),
            (26, "Sports Ground", 1, 50, "Athletics practice bottles"),
            (33, "Main Gate", 7, 15, "Morning sweeping dust"),
            (39, "Seminar Hall", 4, 8, "Guest event glass bottles"),
            (43, "Sports Ground", 6, 30, "Evening cleanup mixed litter"),
        ]
        for day_offset, loc, cat_id, count, note in manual_events:
            if day_offset >= days:
                continue
            event_day = (start_day + timedelta(days=day_offset)).isoformat()
            create_public_entry(
                conn,
                point_id=other_point_id,
                plastic_type_id=cat_id,
                item_count=count,
                entry_date=event_day,
                custom_location=loc,
                notes=note,
                photo_bytes=None,
                require_photo=False,
                is_demo=True,
            )
            created_count += 1

    return created_count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed BMSIT&M waste monitoring setup and demo data."
    )
    parser.add_argument(
        "--wipe-demo",
        action="store_true",
        help="Delete only demo entries so real pilot data starts clean.",
    )
    parser.add_argument(
        "--reseed",
        action="store_true",
        help="Wipe existing demo entries and generate a fresh 45-day demo dataset.",
    )
    args = parser.parse_args()

    conn = get_connection()
    try:
        init_db(conn)
        summary = load_setup_data(conn)

        if args.wipe_demo:
            wiped = wipe_demo_data(conn)
            print(
                f"Demo data wiped: {wiped['entries_deleted']} demo entries removed. "
                f"Setup tables preserved ({summary['areas']} area, {summary['points']} points)."
            )
            return

        if args.reseed:
            wipe_demo_data(conn)

        created = seed_demo_entries(conn)
        if created > 0:
            print(
                f"Seed complete: {summary['areas']} area, {summary['points']} points, "
                f"and {created} demo entries created."
            )
        else:
            print(
                f"Setup refreshed ({summary['areas']} area, {summary['points']} points). "
                "Demo data already present; use --wipe-demo or --reseed to change."
            )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
