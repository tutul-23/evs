"""SQLite persistence layer with everyday waste categories, photos, and auto-setup."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Sequence
import uuid

import pandas as pd

from core import PROJECT_ROOT, load_config
from core.auth import hash_password, validate_public_entry_input

# Everyday user-friendly categories: (id, name, examples, is_plastic, avg_item_kg)
WASTE_CATEGORIES: tuple[tuple[int, str, str, int, float], ...] = (
    (1, "Plastic Bottles", "Water bottles, cold drink PET bottles", 1, 0.025),
    (2, "Polythene & Wrappers", "Carry bags, snack packets, milk pouches", 1, 0.008),
    (3, "Plastic Cups & Containers", "Food boxes, disposable cups, straws", 1, 0.018),
    (4, "Glass Bottles", "Juice bottles, soda glass bottles, jars", 0, 0.250),
    (5, "Cold Drink Cans / Metal", "Aluminium soda cans, tin cans", 0, 0.015),
    (6, "General Garbage / Mixed Litter", "Paper cups, mixed trash, wrappers", 0, 0.050),
    (7, "Dust / Dry Sweepings", "Floor dust, dry leaves, swept dirt", 0, 0.120),
    (8, "Other Waste", "Any other waste item not listed above", 0, 0.040),
)


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the SQLite database path relative to project root if needed."""
    if db_path is not None:
        candidate = Path(db_path)
    elif os.environ.get("PLASTIC_MONITOR_DB"):
        candidate = Path(os.environ["PLASTIC_MONITOR_DB"])
    else:
        cfg = load_config()
        candidate = Path(cfg["database"]["path"])
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return candidate


def resolve_uploads_dir(uploads_dir: str | Path | None = None) -> Path:
    """Resolve the photo uploads directory relative to project root."""
    if uploads_dir is not None:
        candidate = Path(uploads_dir)
    else:
        cfg = load_config()
        candidate = Path(cfg.get("uploads", {}).get("dir", "data/uploads"))
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign-key enforcement."""
    resolved = resolve_db_path(db_path)
    conn = sqlite3.connect(str(resolved), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(r["name"]) for r in rows}


def init_db(conn: sqlite3.Connection) -> None:
    """Create schema tables, indexes, and everyday waste categories if missing."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS areas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('colony','campus','market','school','office','village','other'))
        );

        CREATE TABLE IF NOT EXISTS collection_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            area_id INTEGER NOT NULL REFERENCES areas(id),
            name TEXT NOT NULL,
            latitude REAL NULL,
            longitude REAL NULL,
            is_other INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            UNIQUE(area_id, name)
        );

        CREATE TABLE IF NOT EXISTS plastic_types (
            id INTEGER PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            examples TEXT NOT NULL DEFAULT '',
            is_plastic INTEGER NOT NULL DEFAULT 1,
            avg_item_kg REAL NOT NULL DEFAULT 0.05
        );

        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            point_id INTEGER NOT NULL REFERENCES collection_points(id),
            plastic_type_id INTEGER NOT NULL REFERENCES plastic_types(id),
            item_count INTEGER NOT NULL DEFAULT 1 CHECK(item_count > 0),
            weight_kg REAL NOT NULL CHECK(weight_kg > 0),
            entry_date TEXT NOT NULL,
            custom_location TEXT NULL,
            photo_path TEXT NULL,
            recorded_by INTEGER NULL REFERENCES users(id),
            notes TEXT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseline_surveys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            area_id INTEGER NOT NULL REFERENCES areas(id),
            point_id INTEGER NULL REFERENCES collection_points(id),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            total_kg REAL NOT NULL CHECK(total_kg >= 0),
            notes TEXT NULL
        );

        CREATE TABLE IF NOT EXISTS demo_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_type TEXT NOT NULL CHECK(record_type IN ('entry', 'baseline')),
            record_id INTEGER NOT NULL,
            UNIQUE(record_type, record_id)
        );

        CREATE INDEX IF NOT EXISTS idx_entries_entry_date ON entries(entry_date);
        CREATE INDEX IF NOT EXISTS idx_entries_point_id ON entries(point_id);
        CREATE INDEX IF NOT EXISTS idx_entries_plastic_type_id ON entries(plastic_type_id);
        """
    )

    # Lightweight column migrations for older local DBs
    pt_cols = _table_columns(conn, "plastic_types")
    if "examples" not in pt_cols:
        conn.execute("ALTER TABLE plastic_types ADD COLUMN examples TEXT NOT NULL DEFAULT ''")
    if "is_plastic" not in pt_cols:
        conn.execute("ALTER TABLE plastic_types ADD COLUMN is_plastic INTEGER NOT NULL DEFAULT 1")
    if "avg_item_kg" not in pt_cols:
        conn.execute("ALTER TABLE plastic_types ADD COLUMN avg_item_kg REAL NOT NULL DEFAULT 0.05")

    entry_cols = _table_columns(conn, "entries")
    if "item_count" not in entry_cols:
        conn.execute("ALTER TABLE entries ADD COLUMN item_count INTEGER NOT NULL DEFAULT 1")
    if "photo_path" not in entry_cols:
        conn.execute("ALTER TABLE entries ADD COLUMN photo_path TEXT NULL")

    # Ensure recorded_by is nullable when migrating from earlier login-gated schema
    entry_info = conn.execute("PRAGMA table_info(entries)").fetchall()
    recorded_by_notnull = any(
        str(r["name"]) == "recorded_by" and int(r["notnull"]) == 1 for r in entry_info
    )
    if recorded_by_notnull:
        conn.executescript(
            """
            PRAGMA foreign_keys = OFF;
            CREATE TABLE entries_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                point_id INTEGER NOT NULL REFERENCES collection_points(id),
                plastic_type_id INTEGER NOT NULL REFERENCES plastic_types(id),
                item_count INTEGER NOT NULL DEFAULT 1 CHECK(item_count > 0),
                weight_kg REAL NOT NULL CHECK(weight_kg > 0),
                entry_date TEXT NOT NULL,
                custom_location TEXT NULL,
                photo_path TEXT NULL,
                recorded_by INTEGER NULL REFERENCES users(id),
                notes TEXT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO entries_new (
                id, point_id, plastic_type_id, item_count, weight_kg,
                entry_date, custom_location, photo_path, recorded_by, notes, created_at
            )
            SELECT
                id, point_id, plastic_type_id, item_count, weight_kg,
                entry_date, custom_location, photo_path, recorded_by, notes, created_at
            FROM entries;
            DROP TABLE entries;
            ALTER TABLE entries_new RENAME TO entries;
            CREATE INDEX IF NOT EXISTS idx_entries_entry_date ON entries(entry_date);
            CREATE INDEX IF NOT EXISTS idx_entries_point_id ON entries(point_id);
            CREATE INDEX IF NOT EXISTS idx_entries_plastic_type_id ON entries(plastic_type_id);
            PRAGMA foreign_keys = ON;
            """
        )

    # Upsert everyday categories cleanly
    for cat_id, name, examples, is_plastic, avg_kg in WASTE_CATEGORIES:
        conn.execute(
            """
            INSERT INTO plastic_types (id, name, examples, is_plastic, avg_item_kg)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                examples = excluded.examples,
                is_plastic = excluded.is_plastic,
                avg_item_kg = excluded.avg_item_kg
            """,
            (cat_id, name, examples, is_plastic, avg_kg),
        )
    conn.commit()


def _read_csv_skip_comments(path: Path) -> list[dict[str, str]]:
    lines: list[str] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for line in fh:
            if line.lstrip().startswith("#"):
                continue
            lines.append(line)
    return [row for row in csv.DictReader(lines)]


def load_setup_csvs(conn: sqlite3.Connection, setup_dir: Path | None = None) -> dict[str, int]:
    """Load areas, collection points, baselines, and optional volunteers from setup CSVs."""
    resolved_dir = setup_dir or (PROJECT_ROOT / "data" / "setup")

    area_ids: dict[str, int] = {}
    for row in _read_csv_skip_comments(resolved_dir / "areas.csv"):
        area_id = upsert_area(conn, row["name"], row["type"])
        area_ids[row["name"].strip()] = area_id

    point_ids: dict[tuple[str, str], int] = {}
    for row in _read_csv_skip_comments(resolved_dir / "points.csv"):
        area_name = row["area_name"].strip()
        area_id = area_ids[area_name]
        lat = float(row["latitude"]) if row["latitude"].strip() else None
        lon = float(row["longitude"]) if row["longitude"].strip() else None
        is_other = int(row.get("is_other", "0") or 0)
        active = int(row.get("active", "1") or 1)
        pid = upsert_collection_point(
            conn,
            area_id=area_id,
            name=row["name"],
            latitude=lat,
            longitude=lon,
            is_other=is_other,
            active=active,
        )
        point_ids[(area_name, row["name"].strip())] = pid

    for row in _read_csv_skip_comments(resolved_dir / "baselines.csv"):
        area_name = row["area_name"].strip()
        area_id = area_ids[area_name]
        point_name = row["point_name"].strip()
        point_id = point_ids[(area_name, point_name)] if point_name else None
        start_date = row["start_date"].strip()
        end_date = row["end_date"].strip()
        total_kg = float(row["total_kg"])
        notes = row.get("notes", "").strip() or None

        existing = conn.execute(
            """
            SELECT id FROM baseline_surveys
            WHERE area_id = ?
              AND ((point_id IS NULL AND ? IS NULL) OR point_id = ?)
              AND start_date = ?
              AND end_date = ?
            """,
            (area_id, point_id, point_id, start_date, end_date),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO baseline_surveys (area_id, point_id, start_date, end_date, total_kg, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (area_id, point_id, start_date, end_date, total_kg, notes),
            )
        else:
            conn.execute(
                "UPDATE baseline_surveys SET total_kg = ?, notes = ? WHERE id = ?",
                (total_kg, notes, int(existing["id"])),
            )
    conn.commit()

    volunteer_count = 0
    volunteers_csv = resolved_dir / "volunteers.csv"
    if volunteers_csv.exists():
        for row in _read_csv_skip_comments(volunteers_csv):
            upsert_volunteer(
                conn,
                username=row["username"],
                password_hash=hash_password(row["password"]),
            )
            volunteer_count += 1

    return {
        "areas": len(area_ids),
        "points": len(point_ids),
        "volunteers": volunteer_count,
    }


def ensure_setup_seeded(conn: sqlite3.Connection, setup_dir: Path | None = None) -> None:
    """Auto-initialize schema and setup CSVs on fresh deployments (e.g. Streamlit Cloud)."""
    init_db(conn)
    row = conn.execute("SELECT COUNT(*) AS cnt FROM collection_points").fetchone()
    if row is None or int(row["cnt"]) == 0:
        load_setup_csvs(conn, setup_dir=setup_dir)


def create_public_entry(
    conn: sqlite3.Connection,
    *,
    point_id: int | None,
    plastic_type_id: int | None,
    item_count: int | None,
    entry_date: date | datetime | str | None,
    custom_location: str | None = None,
    notes: str | None = None,
    photo_bytes: bytes | None = None,
    uploads_dir: str | Path | None = None,
    require_photo: bool = True,
    is_demo: bool = False,
) -> int:
    """Validate and save a public waste report with item count and required photo."""
    if not isinstance(point_id, int) or isinstance(point_id, bool) or point_id <= 0:
        raise ValueError("Please select a valid location.")

    point_row = conn.execute(
        "SELECT id, is_other, active FROM collection_points WHERE id = ?",
        (point_id,),
    ).fetchone()
    if point_row is None or int(point_row["active"]) != 1:
        raise ValueError("Selected collection point does not exist or is inactive.")

    validated = validate_public_entry_input(
        point_id=point_id,
        is_other=bool(point_row["is_other"]),
        plastic_type_id=plastic_type_id,
        item_count=item_count,
        entry_date=entry_date,
        custom_location=custom_location,
        notes=notes,
        photo_bytes=photo_bytes,
        require_photo=require_photo,
    )

    cat_row = conn.execute(
        "SELECT id, avg_item_kg FROM plastic_types WHERE id = ?",
        (validated.plastic_type_id,),
    ).fetchone()
    if cat_row is None:
        raise ValueError("Selected waste category does not exist.")

    estimated_kg = round(validated.item_count * float(cat_row["avg_item_kg"]), 4)

    stored_photo_rel: str | None = None
    if photo_bytes and validated.photo_ext:
        target_dir = resolve_uploads_dir(uploads_dir)
        filename = f"{validated.entry_date}_{uuid.uuid4().hex[:12]}{validated.photo_ext}"
        file_path = target_dir / filename
        file_path.write_bytes(photo_bytes)
        try:
            stored_photo_rel = str(file_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        except ValueError:
            stored_photo_rel = str(file_path)

    now_iso = datetime.now(timezone.utc).isoformat()
    cursor = conn.execute(
        """
        INSERT INTO entries (
            point_id, plastic_type_id, item_count, weight_kg, entry_date,
            custom_location, photo_path, recorded_by, notes, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
        """,
        (
            validated.point_id,
            validated.plastic_type_id,
            validated.item_count,
            estimated_kg,
            validated.entry_date,
            validated.custom_location,
            stored_photo_rel,
            validated.notes,
            now_iso,
        ),
    )
    entry_id = int(cursor.lastrowid)

    if is_demo:
        conn.execute(
            "INSERT OR IGNORE INTO demo_records (record_type, record_id) VALUES (?, ?)",
            ("entry", entry_id),
        )

    conn.commit()
    return entry_id


def fetch_points(conn: sqlite3.Connection, active_only: bool = True) -> pd.DataFrame:
    """Fetch collection points ordered with fixed points first and 'Other' last."""
    where_clause = "WHERE cp.active = 1" if active_only else ""
    query = f"""
        SELECT
            cp.id,
            cp.area_id,
            a.name AS area_name,
            cp.name,
            cp.latitude,
            cp.longitude,
            cp.is_other,
            cp.active
        FROM collection_points cp
        JOIN areas a ON a.id = cp.area_id
        {where_clause}
        ORDER BY cp.is_other ASC, cp.id ASC
    """
    return pd.read_sql_query(query, conn)


def fetch_plastic_types(conn: sqlite3.Connection) -> pd.DataFrame:
    """Fetch all everyday waste categories ordered by ID."""
    return pd.read_sql_query(
        "SELECT id, name, examples, is_plastic, avg_item_kg FROM plastic_types ORDER BY id ASC",
        conn,
    )


def fetch_public_entries(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    point_ids: Sequence[int] | None = None,
    plastic_type_ids: Sequence[int] | None = None,
) -> pd.DataFrame:
    """Fetch public-safe waste entries without any personal identity fields."""
    empty_cols = [
        "id",
        "point_id",
        "point_name",
        "is_other",
        "plastic_type_id",
        "plastic_type",
        "is_plastic",
        "item_count",
        "weight_kg",
        "entry_date",
        "custom_location",
        "photo_path",
        "notes",
        "created_at",
    ]
    clauses: list[str] = []
    params: list[object] = []

    if start_date:
        clauses.append("e.entry_date >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("e.entry_date <= ?")
        params.append(end_date)
    if point_ids is not None:
        ids = [int(pid) for pid in point_ids]
        if not ids:
            return pd.DataFrame(columns=empty_cols)
        placeholders = ",".join("?" for _ in ids)
        clauses.append(f"e.point_id IN ({placeholders})")
        params.extend(ids)
    if plastic_type_ids is not None:
        pids = [int(ptid) for ptid in plastic_type_ids]
        if not pids:
            return pd.DataFrame(columns=empty_cols)
        placeholders = ",".join("?" for _ in pids)
        clauses.append(f"e.plastic_type_id IN ({placeholders})")
        params.extend(pids)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT
            e.id,
            e.point_id,
            cp.name AS point_name,
            cp.is_other,
            e.plastic_type_id,
            pt.name AS plastic_type,
            pt.is_plastic,
            e.item_count,
            e.weight_kg,
            e.entry_date,
            e.custom_location,
            e.photo_path,
            e.notes,
            e.created_at
        FROM entries e
        JOIN collection_points cp ON cp.id = e.point_id
        JOIN plastic_types pt ON pt.id = e.plastic_type_id
        {where_sql}
        ORDER BY e.entry_date DESC, e.id DESC
    """
    return pd.read_sql_query(query, conn, params=params)


def fetch_recent_public_entries(conn: sqlite3.Connection, limit: int = 10) -> pd.DataFrame:
    """Return the most recent anonymous public submissions."""
    query = """
        SELECT
            e.id,
            e.entry_date,
            cp.name AS point_name,
            e.custom_location,
            pt.name AS plastic_type,
            e.item_count,
            e.weight_kg,
            e.photo_path,
            e.notes,
            e.created_at
        FROM entries e
        JOIN collection_points cp ON cp.id = e.point_id
        JOIN plastic_types pt ON pt.id = e.plastic_type_id
        ORDER BY e.entry_date DESC, e.id DESC
        LIMIT ?
    """
    return pd.read_sql_query(query, conn, params=(int(limit),))


def fetch_entry_date_bounds(conn: sqlite3.Connection) -> tuple[str | None, str | None]:
    """Return (min_entry_date, max_entry_date) across all entries."""
    row = conn.execute(
        "SELECT MIN(entry_date) AS min_date, MAX(entry_date) AS max_date FROM entries"
    ).fetchone()
    if row is None:
        return None, None
    return row["min_date"], row["max_date"]


def fetch_baselines(conn: sqlite3.Connection) -> pd.DataFrame:
    """Fetch campus-level and per-point baseline survey rows."""
    query = """
        SELECT
            b.id,
            b.area_id,
            a.name AS area_name,
            b.point_id,
            cp.name AS point_name,
            b.start_date,
            b.end_date,
            b.total_kg,
            b.notes
        FROM baseline_surveys b
        JOIN areas a ON a.id = b.area_id
        LEFT JOIN collection_points cp ON cp.id = b.point_id
        ORDER BY CASE WHEN b.point_id IS NULL THEN 0 ELSE 1 END, b.point_id ASC, b.id ASC
    """
    return pd.read_sql_query(query, conn)


def has_demo_data(conn: sqlite3.Connection) -> bool:
    """Return True if any demo entries or demo baselines currently exist."""
    row = conn.execute(
        """
        SELECT 1
        FROM demo_records dr
        WHERE (
            dr.record_type = 'entry'
            AND EXISTS (SELECT 1 FROM entries e WHERE e.id = dr.record_id)
        ) OR (
            dr.record_type = 'baseline'
            AND EXISTS (SELECT 1 FROM baseline_surveys b WHERE b.id = dr.record_id)
        )
        LIMIT 1
        """
    ).fetchone()
    return row is not None


def wipe_demo_data(conn: sqlite3.Connection) -> dict[str, int]:
    """Delete only demo entries/baselines tracked in ``demo_records``."""
    cur_entries = conn.execute(
        """
        DELETE FROM entries
        WHERE id IN (
            SELECT record_id FROM demo_records WHERE record_type = 'entry'
        )
        """
    )
    cur_baselines = conn.execute(
        """
        DELETE FROM baseline_surveys
        WHERE id IN (
            SELECT record_id FROM demo_records WHERE record_type = 'baseline'
        )
        """
    )
    conn.execute("DELETE FROM demo_records")
    conn.commit()
    return {
        "entries_deleted": int(cur_entries.rowcount),
        "baselines_deleted": int(cur_baselines.rowcount),
    }


def upsert_area(conn: sqlite3.Connection, name: str, area_type: str) -> int:
    """Insert or return an area by name."""
    conn.execute(
        "INSERT OR IGNORE INTO areas (name, type) VALUES (?, ?)",
        (name.strip(), area_type.strip()),
    )
    row = conn.execute("SELECT id FROM areas WHERE name = ?", (name.strip(),)).fetchone()
    conn.commit()
    return int(row["id"])


def upsert_collection_point(
    conn: sqlite3.Connection,
    *,
    area_id: int,
    name: str,
    latitude: float | None,
    longitude: float | None,
    is_other: int = 0,
    active: int = 1,
) -> int:
    """Insert or update a collection point by (area_id, name)."""
    clean_name = name.strip()
    existing = conn.execute(
        "SELECT id FROM collection_points WHERE area_id = ? AND name = ?",
        (area_id, clean_name),
    ).fetchone()
    if existing is None:
        cur = conn.execute(
            """
            INSERT INTO collection_points (area_id, name, latitude, longitude, is_other, active)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (area_id, clean_name, latitude, longitude, int(is_other), int(active)),
        )
        conn.commit()
        return int(cur.lastrowid)

    conn.execute(
        """
        UPDATE collection_points
        SET latitude = ?, longitude = ?, is_other = ?, active = ?
        WHERE id = ?
        """,
        (latitude, longitude, int(is_other), int(active), int(existing["id"])),
    )
    conn.commit()
    return int(existing["id"])


def upsert_volunteer(conn: sqlite3.Connection, username: str, password_hash: str) -> int:
    """Insert or update a volunteer user account."""
    clean_username = username.strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = conn.execute(
        "SELECT id FROM users WHERE username = ?",
        (clean_username,),
    ).fetchone()
    if existing is None:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (clean_username, password_hash, now_iso),
        )
        conn.commit()
        return int(cur.lastrowid)

    conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (password_hash, int(existing["id"])),
    )
    conn.commit()
    return int(existing["id"])
