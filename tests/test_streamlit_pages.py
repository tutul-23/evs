"""End-to-end tests for open public Streamlit pages and PDF report generation."""

from io import BytesIO
from pathlib import Path

from PIL import Image
from streamlit.testing.v1 import AppTest

from core import PROJECT_ROOT
from core.aggregation import (
    aggregate_by_plastic_type,
    aggregate_by_point,
    aggregate_manual_locations,
    compute_kpis,
)
from core.baseline import calculate_campus_and_point_impacts
from core.db import fetch_baselines, fetch_public_entries, get_connection, init_db
from core.reports import build_pdf_report
from scripts.seed import load_setup_data, seed_demo_entries


def _prepare_temp_db(tmp_path: Path, monkeypatch) -> Path:
    db_path = tmp_path / "apptest.db"
    monkeypatch.setenv("PLASTIC_MONITOR_DB", str(db_path))
    conn = get_connection(db_path)
    try:
        init_db(conn)
        load_setup_data(conn)
        seed_demo_entries(conn, days=15)
    finally:
        conn.close()
    return db_path


def test_pdf_report_generation_bytes(tmp_path: Path, monkeypatch):
    db_path = _prepare_temp_db(tmp_path, monkeypatch)
    conn = get_connection(db_path)
    try:
        entries_df = fetch_public_entries(conn)
        baselines_df = fetch_baselines(conn)
    finally:
        conn.close()

    kpis = compute_kpis(entries_df)
    point_df = aggregate_by_point(entries_df)
    manual_df = aggregate_manual_locations(entries_df)
    plastic_df = aggregate_by_plastic_type(entries_df)
    campus_impact, _ = calculate_campus_and_point_impacts(
        entries_df,
        baselines_df,
        current_start="2026-10-01",
        current_end="2026-10-15",
        target_pct=20.0,
    )

    pdf_bytes = build_pdf_report(
        project_title="Community Plastic Waste Collection, Reduction & Impact Monitoring System",
        filter_summary="Test filter",
        kpis=kpis,
        point_df=point_df,
        manual_df=manual_df,
        plastic_df=plastic_df,
        campus_impact=campus_impact,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1500


def test_public_dashboard_renders_everyday_categories_and_no_pii(tmp_path: Path, monkeypatch):
    _prepare_temp_db(tmp_path, monkeypatch)
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()

    assert not at.exception
    markdown_text = "\n".join(el.value for el in at.markdown)
    warning_text = "\n".join(el.value for el in at.warning)
    assert "DEMO MODE" in warning_text
    assert "Ayush Kushwaha, Saksham Mishra, Vibhuti Gaur, Nikhita V." in markdown_text
    assert "volunteer1" not in markdown_text


def test_open_public_qr_entry_page_preselects_and_requires_photo(tmp_path: Path, monkeypatch):
    _prepare_temp_db(tmp_path, monkeypatch)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()
    at.switch_page("pages/1_Add_Entry.py")
    at.query_params["point"] = "4"
    at.run()
    assert not at.exception

    # Open directly to the entry form (NO login screen) with point 4 ("Hostel") pre-selected
    assert not any("Sign In" in s.value for s in at.subheader)
    assert at.selectbox[0].value == "Hostel"

    # Friendly everyday options are shown
    cat_options = list(at.selectbox[1].options)
    assert any("Glass Bottles" in opt for opt in cat_options)
    assert any("Cold Drink Cans / Metal" in opt for opt in cat_options)
    assert any("Polythene & Wrappers" in opt for opt in cat_options)
    assert any("Dust / Dry Sweepings" in opt for opt in cat_options)

    # Submitting without a photo shows a friendly validation error
    submit_btn = next(b for b in at.button if b.label == "Submit Waste Report")
    submit_btn.click()
    at.run()
    assert not at.exception
    assert any("photo" in err.value.lower() for err in at.error)

    # Selecting "Other (enter manually)" reveals "Specify location *"
    at.selectbox[0].set_value("Other (enter manually)")
    at.run()
    assert not at.exception
    assert any("Specify location" in t.label for t in at.text_input)


def test_auto_seed_runs_on_fresh_empty_db(tmp_path: Path, monkeypatch):
    fresh_db = tmp_path / "fresh_cloud.db"
    monkeypatch.setenv("PLASTIC_MONITOR_DB", str(fresh_db))

    at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "1_Add_Entry.py"), default_timeout=20)
    at.query_params["point"] = "1"
    at.run()
    assert not at.exception
    assert at.selectbox[0].value == "Canteen (Lab Block, 1st Floor)"
    assert fresh_db.exists()
