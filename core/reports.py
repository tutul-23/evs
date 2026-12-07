"""PII-free CSV and formatted PDF report generators."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from fpdf import FPDF
import pandas as pd

from core.baseline import ImpactResult

TEAM_CREDITS = "Ayush Kushwaha, Saksham Mishra, Vibhuti Gaur, Nikhita V."


def _latin1_safe(text: object) -> str:
    """Ensure text renders cleanly with built-in Helvetica PDF fonts."""
    return str(text).encode("latin-1", errors="replace").decode("latin-1")


def build_csv_export(entries_df: pd.DataFrame) -> bytes:
    """Export filtered entries to UTF-8 CSV without any personal identity columns."""
    export_cols = [
        "entry_date",
        "point_name",
        "custom_location",
        "plastic_type",
        "item_count",
        "weight_kg",
        "notes",
    ]
    if entries_df.empty:
        empty_df = pd.DataFrame(columns=export_cols)
        return empty_df.to_csv(index=False).encode("utf-8")

    safe_df = entries_df[[c for c in export_cols if c in entries_df.columns]].copy()
    return safe_df.to_csv(index=False).encode("utf-8")


class _ImpactReportPDF(FPDF):
    """Styled A4 PDF report with campus header and team footer."""

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(
            0,
            6,
            _latin1_safe(
                f"BMSIT&M, Dept. of CSE | Team: {TEAM_CREDITS} | Page {self.page_no()}"
            ),
            align="C",
        )


def _draw_baseline_chart(pdf: FPDF, impact: ImpactResult) -> None:
    """Draw a vector horizontal comparison chart for baseline vs current daily average."""
    if impact.status == "no_baseline":
        return

    chart_x = 15.0
    chart_y = pdf.get_y() + 2
    bar_area_w = 115.0
    label_w = 48.0
    bar_x = chart_x + label_w

    max_val = max(
        impact.baseline_daily_avg,
        impact.current_daily_avg,
        1.0,
    ) * 1.15

    pdf.set_fill_color(248, 250, 252)
    pdf.set_draw_color(203, 213, 225)
    pdf.rect(chart_x, chart_y, 180.0, 34.0, style="DF")

    pdf.set_xy(chart_x + 3, chart_y + 2)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 5, "Daily Average Comparison (Estimated kg/day)")

    rows = [
        ("Baseline Daily Avg", impact.baseline_daily_avg, (100, 116, 139)),
        (
            "Current Daily Avg",
            impact.current_daily_avg,
            (15, 118, 110) if impact.target_met else (2, 132, 199),
        ),
    ]

    for idx, (label, value, color) in enumerate(rows):
        y = chart_y + 10 + idx * 10
        pdf.set_xy(chart_x + 3, y)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(label_w - 4, 6, _latin1_safe(label))

        width = (value / max_val) * bar_area_w if max_val > 0 else 0.0
        pdf.set_fill_color(*color)
        pdf.rect(bar_x, y + 1, max(width, 1.5), 5.0, style="F")

        pdf.set_xy(bar_x + max(width, 1.5) + 2, y)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(25, 6, f"{value:.2f} kg/day")

    target_avg = impact.baseline_daily_avg * (1.0 - impact.target_pct / 100.0)
    if target_avg > 0 and max_val > 0:
        marker_x = bar_x + (target_avg / max_val) * bar_area_w
        pdf.set_draw_color(220, 38, 38)
        pdf.line(marker_x, chart_y + 9, marker_x, chart_y + 27)
        pdf.set_xy(marker_x - 16, chart_y + 27)
        pdf.set_font("Helvetica", "I", 7)
        pdf.set_text_color(185, 28, 28)
        pdf.cell(35, 4, f"Target <= {target_avg:.2f}", align="C")

    pdf.set_y(chart_y + 37)


def _draw_table(
    pdf: FPDF,
    title: str,
    headers: list[str],
    rows: Iterable[list[str]],
    col_widths: list[float],
) -> None:
    """Render a clean bordered table on the PDF."""
    row_list = list(rows)
    if pdf.get_y() > 245:
        pdf.add_page()

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 118, 110)
    pdf.cell(0, 7, _latin1_safe(title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_fill_color(15, 118, 110)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    for header, width in zip(headers, col_widths):
        pdf.cell(width, 7, _latin1_safe(header), border=1, fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(15, 23, 42)
    if not row_list:
        pdf.cell(sum(col_widths), 7, "No records in selected filter.", border=1)
        pdf.ln(9)
        return

    for idx, row in enumerate(row_list):
        if pdf.get_y() > 265:
            pdf.add_page()
        pdf.set_fill_color(240, 253, 250) if idx % 2 == 0 else pdf.set_fill_color(255, 255, 255)
        for cell_val, width in zip(row, col_widths):
            pdf.cell(width, 6.5, _latin1_safe(cell_val), border=1, fill=True)
        pdf.ln()
    pdf.ln(4)


def build_pdf_report(
    *,
    project_title: str,
    filter_summary: str,
    kpis: dict[str, object],
    point_df: pd.DataFrame,
    manual_df: pd.DataFrame,
    plastic_df: pd.DataFrame,
    campus_impact: ImpactResult,
) -> bytes:
    """Generate a formatted A4 PDF summary report with KPIs, tables, and baseline chart."""
    pdf = _ImpactReportPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    pdf.set_fill_color(15, 118, 110)
    pdf.rect(0, 0, 210, 28, style="F")
    pdf.set_xy(14, 6)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 7, _latin1_safe(project_title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(14)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(
        0,
        5,
        _latin1_safe(
            f"BMSIT&M, Dept. of CSE | SDG 12 & SDG 14 | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.set_y(33)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(71, 85, 105)
    pdf.multi_cell(0, 5, _latin1_safe(f"Active Filters: {filter_summary}"))
    pdf.ln(2)

    kpi_items = [
        ("Items Reported", f"{int(kpis.get('total_items', 0)):,}"),
        ("Estimated Weight", f"{float(kpis.get('total_kg', 0.0)):.2f} kg"),
        ("Active Locations", f"{int(kpis.get('active_points', 0))}"),
        ("Top Waste Type", str(kpis.get("top_plastic_type", "N/A"))[:18]),
    ]
    start_x = 15.0
    card_w = 43.0
    gap = 2.6
    y_top = pdf.get_y()
    for idx, (label, val) in enumerate(kpi_items):
        x = start_x + idx * (card_w + gap)
        pdf.set_fill_color(236, 253, 245)
        pdf.set_draw_color(167, 243, 208)
        pdf.rect(x, y_top, card_w, 18, style="DF")
        pdf.set_xy(x + 2, y_top + 3)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(71, 85, 105)
        pdf.cell(card_w - 4, 4, _latin1_safe(label))
        pdf.set_xy(x + 2, y_top + 9)
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(15, 118, 110)
        pdf.cell(card_w - 4, 6, _latin1_safe(val))

    pdf.set_y(y_top + 23)

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 118, 110)
    pdf.cell(0, 7, "Baseline vs Current Impact", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(15, 23, 42)
    red_str = (
        f"{campus_impact.reduction_pct:.1f}%"
        if campus_impact.reduction_pct is not None
        else "N/A"
    )
    badge = "TARGET MET" if campus_impact.target_met else "BELOW TARGET"
    if campus_impact.status == "increase":
        badge = "INCREASE VS BASELINE"
    elif campus_impact.status in ("no_baseline", "no_data"):
        badge = campus_impact.status.upper()

    pdf.multi_cell(
        0,
        5,
        _latin1_safe(
            f"Status: [{badge}]  |  Baseline Avg: {campus_impact.baseline_daily_avg:.2f} kg/day  |  "
            f"Current Avg: {campus_impact.current_daily_avg:.2f} kg/day  |  Reduction: {red_str} "
            f"(Target: {campus_impact.target_pct:.0f}%)\n{campus_impact.message}"
        ),
    )
    _draw_baseline_chart(pdf, campus_impact)

    point_rows = [
        [
            str(r["point_label"]),
            str(int(r.get("total_items", 0))),
            f"{float(r['total_kg']):.2f}",
            str(int(r["entry_count"])),
        ]
        for _, r in point_df.iterrows()
    ]
    _draw_table(
        pdf,
        "Reports by Location (Manual entries rolled up into 'Other')",
        ["Collection Point", "Items", "Est. Weight (kg)", "Reports"],
        point_rows,
        [85.0, 30.0, 35.0, 30.0],
    )

    if not manual_df.empty:
        manual_rows = [
            [
                str(r["custom_location"]),
                str(int(r.get("total_items", 0))),
                f"{float(r['total_kg']):.2f}",
                str(int(r["entry_count"])),
            ]
            for _, r in manual_df.iterrows()
        ]
        _draw_table(
            pdf,
            "Manual Locations Breakdown ('Other')",
            ["Specified Location", "Items", "Est. Weight (kg)", "Reports"],
            manual_rows,
            [85.0, 30.0, 35.0, 30.0],
        )

    plastic_rows = [
        [
            str(r["plastic_type"]),
            str(int(r.get("total_items", 0))),
            f"{float(r['total_kg']):.2f}",
            f"{float(r['share_pct']):.1f}%",
        ]
        for _, r in plastic_df.iterrows()
    ]
    _draw_table(
        pdf,
        "Reports by Waste Type",
        ["Waste Type", "Items", "Est. Weight (kg)", "Share (%)"],
        plastic_rows,
        [80.0, 32.0, 38.0, 30.0],
    )

    return bytes(pdf.output())
