"""Open public mobile-friendly Entry Page for QR-code waste reporting."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import streamlit as st

from core import PROJECT_ROOT, load_config
from core.auth import MAX_CUSTOM_LOCATION_LEN, MIN_CUSTOM_LOCATION_LEN, normalise_custom_location
from core.db import (
    create_public_entry,
    ensure_setup_seeded,
    fetch_plastic_types,
    fetch_points,
    fetch_recent_public_entries,
    get_connection,
)
from core.reports import TEAM_CREDITS

st.set_page_config(
    page_title="Report Campus Waste | BMSIT&M",
    page_icon="📸",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .entry-header {
            background: linear-gradient(135deg, #0F766E 0%, #0284C7 100%);
            color: #FFFFFF;
            padding: 1rem 1.2rem;
            border-radius: 12px;
            margin-bottom: 1rem;
        }
        .entry-header h1 {
            font-size: 1.3rem;
            margin: 0 0 0.2rem 0;
            color: #FFFFFF;
        }
        .entry-header p {
            font-size: 0.88rem;
            margin: 0;
            color: #E0F2FE;
        }
        .app-footer {
            margin-top: 2rem;
            padding-top: 0.8rem;
            border-top: 1px solid #CBD5E1;
            color: #475569;
            font-size: 0.82rem;
            text-align: center;
        }
        div.stButton > button {
            min-height: 2.9rem;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _capture_qr_point_param(fixed_point_ids: set[int]) -> int | None:
    """Capture ?point=<id> if it refers to one of the fixed collection points."""
    raw = st.query_params.get("point")
    if raw is not None:
        try:
            candidate = int(str(raw).strip())
        except ValueError:
            candidate = -1
        if candidate in fixed_point_ids:
            st.session_state["pending_point_id"] = candidate
        else:
            st.session_state.pop("pending_point_id", None)
    return st.session_state.get("pending_point_id")


def main() -> None:
    _inject_styles()

    try:
        cfg = load_config()
        project_title = str(cfg["project"]["title"])
        conn = get_connection()
        try:
            ensure_setup_seeded(conn)
            points_df = fetch_points(conn, active_only=True)
            categories_df = fetch_plastic_types(conn)
        finally:
            conn.close()
    except Exception:
        st.error("Could not load campus collection configuration. Please try again later.")
        return

    with st.sidebar:
        try:
            st.page_link("app.py", label="View Public Dashboard", icon="📊")
        except Exception:
            pass

    st.markdown(
        f"""
        <div class="entry-header">
            <h1>📸 Report Waste &amp; Plastic Collection</h1>
            <p>{project_title} &middot; Open Public Quick Entry (No login required)</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if points_df.empty or categories_df.empty:
        st.error("Collection points are not configured yet.")
        return

    fixed_point_ids = {
        int(row["id"])
        for _, row in points_df.iterrows()
        if int(row["is_other"]) == 0
    }
    preselected_point_id = _capture_qr_point_param(fixed_point_ids)

    point_records = points_df.to_dict(orient="records")
    point_labels = [str(r["name"]) for r in point_records]
    point_by_label = {str(r["name"]): r for r in point_records}

    default_index = 0
    if preselected_point_id is not None:
        for idx, rec in enumerate(point_records):
            if int(rec["id"]) == preselected_point_id:
                default_index = idx
                break

    if preselected_point_id is not None:
        if st.session_state.get("_applied_qr_point_id") != preselected_point_id:
            st.session_state["entry_point_name"] = point_labels[default_index]
            st.session_state["_applied_qr_point_id"] = preselected_point_id
        st.info(f"QR Location Detected: **{point_labels[default_index]}**")

    st.subheader("1. Where did you spot or drop the waste?")
    selected_point_name = st.selectbox(
        "Campus location *",
        options=point_labels,
        index=default_index,
        key="entry_point_name",
    )
    selected_point = point_by_label[selected_point_name]
    is_other = int(selected_point["is_other"]) == 1

    custom_location_val: str | None = None
    if is_other:
        custom_location_val = st.text_input(
            "Specify location *",
            max_chars=MAX_CUSTOM_LOCATION_LEN,
            placeholder="e.g., Seminar Hall, Sports Ground, Main Gate",
            help=f"Required ({MIN_CUSTOM_LOCATION_LEN}-{MAX_CUSTOM_LOCATION_LEN} characters).",
            key="entry_custom_location",
        )

    st.subheader("2. What kind of waste is it?")
    cat_records = categories_df.to_dict(orient="records")
    cat_display_labels = [
        f"{r['name']} — ({r['examples']})" if r.get("examples") else str(r["name"])
        for r in cat_records
    ]
    cat_by_display = {
        label: rec for label, rec in zip(cat_display_labels, cat_records)
    }

    selected_cat_display = st.selectbox(
        "Choose everyday waste item *",
        options=cat_display_labels,
        key="entry_waste_category",
    )
    selected_cat = cat_by_display[selected_cat_display]

    st.subheader("3. Approximately how many items / handfuls?")
    col_count, col_date = st.columns(2)
    with col_count:
        item_count = st.number_input(
            "Approximate count *",
            min_value=1,
            max_value=50000,
            value=3,
            step=1,
            help="Estimate how many bottles, bags, cans, or handfuls of litter/dust.",
            key="entry_item_count",
        )
        est_kg = float(item_count) * float(selected_cat["avg_item_kg"])
        st.caption(f"Estimated weight: ~**{est_kg:.2f} kg**")
    with col_date:
        entry_date = st.date_input(
            "Date *",
            value=date.today(),
            max_value=date.today(),
            key="entry_date",
        )

    st.subheader("4. Click or upload a photo *")
    st.caption(
        "Required: Take a quick picture of the waste or bin. "
        "Please avoid capturing people's faces or personal details."
    )
    photo_mode = st.radio(
        "Photo method",
        options=["Use Camera", "Upload from Gallery / Device"],
        horizontal=True,
        label_visibility="collapsed",
    )
    captured_file = None
    if photo_mode == "Use Camera":
        captured_file = st.camera_input("Take a photo of the waste *", key="entry_camera_photo")
    else:
        captured_file = st.file_uploader(
            "Upload a waste photo (JPG, PNG, WEBP) *",
            type=["jpg", "jpeg", "png", "webp"],
            key="entry_upload_photo",
        )

    notes = st.text_input(
        "Optional note",
        placeholder="e.g., Near staircase dustbin, overflowing bin",
        key="entry_notes",
    )

    if st.button("Submit Waste Report", type="primary", use_container_width=True):
        try:
            photo_bytes = captured_file.getvalue() if captured_file is not None else None
            conn = get_connection()
            try:
                ensure_setup_seeded(conn)
                new_id = create_public_entry(
                    conn,
                    point_id=int(selected_point["id"]),
                    plastic_type_id=int(selected_cat["id"]),
                    item_count=int(item_count),
                    entry_date=entry_date,
                    custom_location=custom_location_val if is_other else None,
                    notes=notes,
                    photo_bytes=photo_bytes,
                    require_photo=True,
                    is_demo=False,
                )
            finally:
                conn.close()

            st.cache_data.clear()
            loc_display = (
                f"Other — {normalise_custom_location(custom_location_val)}"
                if is_other and custom_location_val
                else selected_point_name
            )
            st.success(
                f"Thank you! Report #{new_id} saved: **{int(item_count)} × {selected_cat['name']}** "
                f"(~{est_kg:.2f} kg) at **{loc_display}** on **{entry_date.isoformat()}**."
            )
        except ValueError as exc:
            st.error(str(exc))
        except Exception:
            st.error("Unable to save report right now. Please check your photo and inputs and try again.")

    st.divider()
    st.subheader("Recent Campus Submissions (Last 10)")
    try:
        conn = get_connection()
        try:
            recent_df = fetch_recent_public_entries(conn, limit=10)
        finally:
            conn.close()

        if recent_df.empty:
            st.info("No submissions recorded yet. Be the first to log waste!")
        else:
            display_df = recent_df[
                ["entry_date", "point_name", "custom_location", "plastic_type", "item_count", "weight_kg", "notes"]
            ].rename(
                columns={
                    "entry_date": "Date",
                    "point_name": "Location",
                    "custom_location": "Specified Place",
                    "plastic_type": "Waste Type",
                    "item_count": "Items",
                    "weight_kg": "Est. kg",
                    "notes": "Notes",
                }
            )
            st.dataframe(display_df, use_container_width=True, hide_index=True)

            photo_rows = recent_df.loc[recent_df["photo_path"].notna()].head(3)
            if not photo_rows.empty:
                st.caption("Latest Submitted Photos")
                cols = st.columns(len(photo_rows))
                for col, (_, row) in zip(cols, photo_rows.iterrows()):
                    img_path = Path(str(row["photo_path"]))
                    if not img_path.is_absolute():
                        img_path = PROJECT_ROOT / img_path
                    if img_path.exists():
                        loc = row["custom_location"] or row["point_name"]
                        col.image(
                            str(img_path),
                            caption=f"{row['plastic_type']} ({int(row['item_count'])}) — {loc}",
                            use_container_width=True,
                        )
    except Exception:
        st.error("Unable to load recent submissions.")

    st.markdown(
        f'<div class="app-footer"><strong>{project_title}</strong> &middot; BMSIT&amp;M, Dept. of CSE<br/>Team: {TEAM_CREDITS}</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
