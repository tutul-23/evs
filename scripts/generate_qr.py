"""Generate permanent labelled QR code PNGs and an A4 printable PDF sheet.

Usage:
    python scripts/generate_qr.py
    python scripts/generate_qr.py --base-url https://your-app.streamlit.app
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import sys

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont
import qrcode

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core import load_config
from core.db import ensure_setup_seeded, get_connection


@dataclass(frozen=True)
class QRPoint:
    """Collection point eligible for a QR sticker."""

    id: int
    name: str
    url: str


def build_entry_url(base_url: str, point_id: int) -> str:
    """Build the QR target URL for pre-selecting a fixed collection point."""
    clean_base = base_url.rstrip("/")
    return f"{clean_base}/Add_Entry?point={int(point_id)}"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug or "point"


def load_qr_points(
    *,
    points_csv: Path,
    base_url: str,
    conn: sqlite3.Connection | None = None,
) -> list[QRPoint]:
    """Read points.csv, resolve point IDs, and exclude is_other == 1 points."""
    lines: list[str] = []
    with points_csv.open("r", encoding="utf-8", newline="") as fh:
        for line in fh:
            if line.lstrip().startswith("#"):
                continue
            lines.append(line)

    db_id_map: dict[tuple[str, str], int] = {}
    if conn is not None:
        rows = conn.execute(
            """
            SELECT cp.id, a.name AS area_name, cp.name AS point_name
            FROM collection_points cp
            JOIN areas a ON a.id = cp.area_id
            """
        ).fetchall()
        db_id_map = {
            (str(r["area_name"]).strip(), str(r["point_name"]).strip()): int(r["id"])
            for r in rows
        }

    qr_points: list[QRPoint] = []
    for idx, row in enumerate(csv.DictReader(lines), start=1):
        is_other = int(row.get("is_other", "0") or 0)
        active = int(row.get("active", "1") or 1)
        if is_other == 1 or active != 1:
            continue

        area_name = row["area_name"].strip()
        point_name = row["name"].strip()
        point_id = db_id_map.get((area_name, point_name), idx)
        qr_points.append(
            QRPoint(
                id=point_id,
                name=point_name,
                url=build_entry_url(base_url, point_id),
            )
        )
    return qr_points


def render_labelled_qr_png(point: QRPoint, output_path: Path) -> Path:
    """Create a labelled QR sticker PNG for one collection point."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(point.url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0F766E", back_color="white").convert("RGB")

    width, qr_height = qr_img.size
    header_h = 46
    footer_h = 54
    canvas = Image.new("RGB", (width, header_h + qr_height + footer_h), "white")
    draw = ImageDraw.Draw(canvas)

    font_title = ImageFont.load_default()
    draw.rectangle([(0, 0), (width, header_h)], fill="#0F766E")
    draw.text((14, 15), "BMSIT&M Campus Waste Monitor", fill="white", font=font_title)

    canvas.paste(qr_img, (0, header_h))

    draw.text((14, header_h + qr_height + 10), f"Point #{point.id}: {point.name}", fill="#0F172A", font=font_title)
    draw.text((14, header_h + qr_height + 28), "Scan to report waste (No login)", fill="#0284C7", font=font_title)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path)
    return output_path


def render_qr_pdf_sheet(
    points: list[QRPoint],
    png_paths: list[Path],
    pdf_path: Path,
) -> Path:
    """Compile all labelled QR PNGs into a printable A4 PDF sheet."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    pdf.set_fill_color(15, 118, 110)
    pdf.rect(0, 0, 210, 22, style="F")
    pdf.set_xy(12, 5)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 6, "BMSIT&M Campus - Permanent Collection Point QR Codes", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(12)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(0, 5, "Scan any code to report waste & upload a photo (No login required). ('Other' has no QR code.)")

    card_w = 86.0
    card_h = 80.0
    margin_x = 14.0
    gap_x = 10.0
    start_y = 28.0
    gap_y = 7.0

    for idx, (point, png_path) in enumerate(zip(points, png_paths)):
        slot = idx % 6
        if idx > 0 and slot == 0:
            pdf.add_page()
        col = slot % 2
        row = slot // 2
        x = margin_x + col * (card_w + gap_x)
        y = start_y + row * (card_h + gap_y)

        pdf.set_draw_color(148, 163, 184)
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x, y, card_w, card_h, style="DF")

        img_size = 54.0
        img_x = x + (card_w - img_size) / 2
        pdf.image(str(png_path), x=img_x, y=y + 3, w=img_size, h=img_size)

        pdf.set_xy(x + 3, y + 59)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(15, 23, 42)
        label = point.name.encode("latin-1", errors="replace").decode("latin-1")
        pdf.multi_cell(card_w - 6, 4.5, f"{point.id}. {label}", align="C")

        pdf.set_xy(x + 3, y + 71)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(2, 132, 199)
        url_text = point.url.encode("latin-1", errors="replace").decode("latin-1")
        pdf.cell(card_w - 6, 4, url_text, align="C")

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(pdf_path))
    return pdf_path


def generate_all_qrs(
    *,
    points_csv: Path | None = None,
    base_url: str | None = None,
    output_dir: Path | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, object]:
    """Generate PNG stickers for all non-is_other points plus an A4 PDF sheet."""
    cfg = load_config()
    resolved_csv = points_csv or (PROJECT_ROOT / "data" / "setup" / "points.csv")
    resolved_base_url = base_url or str(cfg["qr"]["BASE_URL"])
    resolved_out = output_dir or (PROJECT_ROOT / str(cfg["qr"].get("output_dir", "data/qr")))
    resolved_out.mkdir(parents=True, exist_ok=True)

    points = load_qr_points(
        points_csv=resolved_csv,
        base_url=resolved_base_url,
        conn=conn,
    )

    png_paths: list[Path] = []
    for pt in points:
        filename = f"qr_point_{pt.id}_{_slugify(pt.name)}.png"
        png_paths.append(render_labelled_qr_png(pt, resolved_out / filename))

    pdf_path = render_qr_pdf_sheet(points, png_paths, resolved_out / "campus_qr_sheet.pdf")
    return {
        "points": points,
        "png_paths": png_paths,
        "pdf_path": pdf_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate permanent QR code stickers for campus collection points."
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="Override BASE_URL from config.toml (e.g. https://your-app.streamlit.app)",
    )
    args = parser.parse_args()

    conn = get_connection()
    try:
        ensure_setup_seeded(conn)
        result = generate_all_qrs(base_url=args.base_url, conn=conn)
    finally:
        conn.close()

    print(f"Generated {len(result['png_paths'])} QR PNGs and PDF sheet at {result['pdf_path']}")
    for pt in result["points"]:
        print(f"  - [{pt.id}] {pt.name} -> {pt.url}")


if __name__ == "__main__":
    main()
