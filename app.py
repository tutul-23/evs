"""Public view-only Dashboard for Community Plastic Waste Monitoring (BMSIT&M)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import folium
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

from core import PROJECT_ROOT, load_config
from core.aggregation import (
    aggregate_by_plastic_type,
    aggregate_by_point,
    aggregate_manual_locations,
    aggregate_map_points,
    aggregate_trends,
    compute_kpis,
)
from core.baseline import ImpactResult, calculate_campus_and_point_impacts
from core.db import (
    ensure_setup_seeded,
    fetch_baselines,
    fetch_entry_date_bounds,
    fetch_plastic_types,
    fetch_points,
    fetch_public_entries,
    get_connection,
    has_demo_data,
)
from core.reports import TEAM_CREDITS, build_csv_export, build_pdf_report

st.set_page_config(
    page_title="Campus Waste & Plastic Monitor | BMSIT&M",
    page_icon="♻️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_styles() -> None:
    """Apply clean green/blue responsive styling for desktop and mobile viewports."""
    st.markdown(
        """
        <style>
        .hero-card {
            background: linear-gradient(135deg, #0F766E 0%, #0284C7 100%);
            color: #FFFFFF;
            padding: 1.15rem 1.35rem;
            border-radius: 14px;
            margin-bottom: 1rem;
            box-shadow: 0 4px 14px rgba(15, 118, 110, 0.16);
        }
        .hero-card h1 {
            font-size: 1.45rem;
            margin: 0 0 0.25rem 0;
            color: #FFFFFF;
            line-height: 1.25;
        }
        .hero-sub {
            font-size: 0.92rem;
            color: #E0F2FE;
            margin: 0;
        }
        .sdg-pill {
            display: inline-block;
            background: rgba(255, 255, 255, 0.18);
            border: 1px solid rgba(255, 255, 255, 0.35);
            color: #FFFFFF;
            font-size: 0.78rem;
            font-weight: 600;
            padding: 0.18rem 0.6rem;
            border-radius: 999px;
            margin-top: 0.5rem;
            margin-right: 0.4rem;
        }
        .kpi-card {
            background: #FFFFFF;
            border: 1px solid #D1FAE5;
            border-left: 4px solid #0F766E;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.05);
            margin-bottom: 0.5rem;
        }
        .kpi-label {
            font-size: 0.8rem;
            color: #475569;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.03em;
        }
        .kpi-value {
            font-size: 1.45rem;
            color: #0F766E;
            font-weight: 700;
            margin-top: 0.2rem;
        }
        .badge-met {
            display: inline-block;
            background: #DCFCE7;
            color: #166534;
            border: 1px solid #86EFAC;
            font-weight: 700;
            padding: 0.35rem 0.85rem;
            border-radius: 999px;
            font-size: 0.9rem;
        }
        .badge-miss {
            display: inline-block;
            background: #FEE2E2;
            color: #991B1B;
            border: 1px solid #FCA5A5;
            font-weight: 700;
            padding: 0.35rem 0.85rem;
            border-radius: 999px;
            font-size: 0.9rem;
        }
        .app-footer {
            margin-top: 2.2rem;
            padding-top: 0.9rem;
            border-top: 1px solid #CBD5E1;
            color: #475569;
            font-size: 0.85rem;
            text-align: center;
        }
        @media (max-width: 640px) {
            .hero-card h1 { font-size: 1.18rem; }
            .kpi-value { font-size: 1.22rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _load_reference_data() -> dict[str, Any]:
    """Load points, everyday waste categories, baselines, date bounds, and demo status."""
    conn = get_connection()
    try:
        ensure_setup_seeded(conn)
        points_df = fetch_points(conn, active_only=True)
        plastics_df = fetch_plastic_types(conn)
        baselines_df = fetch_baselines(conn)
        min_date, max_date = fetch_entry_date_bounds(conn)
        demo_active = has_demo_data(conn)
    finally:
        conn.close()
    return {
        "points": points_df,
        "plastics": plastics_df,
        "baselines": baselines_df,
        "min_date": min_date,
        "max_date": max_date,
        "demo_active": demo_active,
    }


@st.cache_data(show_spinner=False)
def _load_filtered_entries(
    start_date: str,
    end_date: str,
    point_ids: tuple[int, ...],
    plastic_type_ids: tuple[int, ...],
) -> pd.DataFrame:
    """Load public-safe filtered entries without personal data."""
    conn = get_connection()
    try:
        ensure_setup_seeded(conn)
        return fetch_public_entries(
            conn,
            start_date=start_date,
            end_date=end_date,
            point_ids=point_ids,
            plastic_type_ids=plastic_type_ids,
        )
    finally:
        conn.close()


def _render_kpi_card(label: str, value: str) -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_impact_badge(impact: ImpactResult) -> None:
    if impact.target_met:
        st.markdown(
            f'<span class="badge-met">TARGET MET (&ge; {impact.target_pct:.0f}% reduction)</span>',
            unsafe_allow_html=True,
        )
    else:
        label = (
            "INCREASE VS BASELINE"
            if impact.status == "increase"
            else f"TARGET NOT YET MET (Target: {impact.target_pct:.0f}%)"
        )
        st.markdown(
            f'<span class="badge-miss">{label}</span>',
            unsafe_allow_html=True,
        )


def _render_footer(project_title: str) -> None:
    st.markdown(
        f"""
        <div class="app-footer">
            <strong>{project_title}</strong> &middot; BMSIT&amp;M, Dept. of CSE<br/>
            Team: {TEAM_CREDITS}
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    _inject_styles()

    try:
        cfg = load_config()
        project_title = str(cfg["project"]["title"])
        institution = str(cfg["project"]["institution"])
        target_pct = float(cfg["impact"]["reduction_target_pct"])
        ref = _load_reference_data()
    except Exception:
        st.error(
            "Unable to load monitoring data right now. Please refresh or check setup."
        )
        return

    points_df: pd.DataFrame = ref["points"]
    plastics_df: pd.DataFrame = ref["plastics"]
    baselines_df: pd.DataFrame = ref["baselines"]

    st.markdown(
        f"""
        <div class="hero-card">
            <h1>♻️ {project_title}</h1>
            <p class="hero-sub">{institution} &middot; Public Campus Impact Dashboard</p>
            <span class="sdg-pill">SDG 12: Responsible Consumption &amp; Production</span>
            <span class="sdg-pill">SDG 14: Life Below Water</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if ref["demo_active"]:
        st.warning(
            "**DEMO MODE:** Sample 45-day data is currently displayed. "
            "Run `python scripts/seed.py --wipe-demo` to clear demo entries before starting the live campus pilot."
        )

    with st.sidebar:
        st.header("Dashboard Filters")

        today = date.today()
        default_start = (
            date.fromisoformat(ref["min_date"])
            if ref["min_date"]
            else today - timedelta(days=44)
        )
        default_end = (
            date.fromisoformat(ref["max_date"])
            if ref["max_date"]
            else today
        )
        if default_start > default_end:
            default_start, default_end = default_end, default_start

        date_selection = st.date_input(
            "Date range",
            value=(default_start, default_end),
            help="Filter all dashboard charts, map totals, baseline comparison, and downloads.",
        )
        if isinstance(date_selection, tuple) and len(date_selection) == 2:
            start_date, end_date = date_selection
        elif isinstance(date_selection, tuple) and len(date_selection) == 1:
            start_date = end_date = date_selection[0]
        else:
            start_date = end_date = date_selection

        if start_date > end_date:
            st.warning("Start date was after end date; adjusted automatically.")
            start_date, end_date = end_date, start_date

        location_map: dict[str, list[int]] = {}
        for _, row in points_df.iterrows():
            label = "Other (manual)" if int(row["is_other"]) == 1 else str(row["name"])
            location_map.setdefault(label, []).append(int(row["id"]))

        location_options = list(location_map.keys())
        selected_locations = st.multiselect(
            "Locations",
            options=location_options,
            default=location_options,
        )
        selected_point_ids = tuple(
            pid for loc in selected_locations for pid in location_map.get(loc, [])
        )

        plastic_map = {
            str(row["name"]): int(row["id"]) for _, row in plastics_df.iterrows()
        }
        plastic_options = list(plastic_map.keys())
        selected_plastics = st.multiselect(
            "Waste categories",
            options=plastic_options,
            default=plastic_options,
        )
        selected_plastic_ids = tuple(
            plastic_map[name] for name in selected_plastics if name in plastic_map
        )

        st.divider()
        st.page_link(
            "pages/1_Add_Entry.py",
            label="Report waste / Add entry",
            icon="📸",
        )

    try:
        entries_df = _load_filtered_entries(
            start_date.isoformat(),
            end_date.isoformat(),
            selected_point_ids,
            selected_plastic_ids,
        )
    except Exception:
        st.error("Could not query collection records. Please refresh the page.")
        return

    kpis = compute_kpis(entries_df)
    point_df = aggregate_by_point(entries_df)
    manual_df = aggregate_manual_locations(entries_df)
    plastic_df = aggregate_by_plastic_type(entries_df)
    campus_impact, point_impacts = calculate_campus_and_point_impacts(
        entries_df,
        baselines_df,
        current_start=start_date,
        current_end=end_date,
        target_pct=target_pct,
    )

    tab_overview, tab_trends, tab_locations, tab_map, tab_impact, tab_download = st.tabs(
        [
            "Overview",
            "Trends",
            "Locations and Types",
            "Map",
            "Impact vs Baseline",
            "Download",
        ]
    )

    # 1. Overview Tab
    with tab_overview:
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            _render_kpi_card("Items Reported", f"{kpis['total_items']:,}")
        with c2:
            _render_kpi_card("Estimated Weight", f"{kpis['total_kg']:.2f} kg")
        with c3:
            _render_kpi_card("Active Locations", f"{kpis['active_points']}")
        with c4:
            _render_kpi_card("Top Waste Type", str(kpis["top_plastic_type"]))

        if entries_df.empty:
            st.info("No waste reports yet for the selected filters. Scan a QR code or open 'Report waste / Add entry' in the sidebar.")
        else:
            st.markdown("#### Campus Snapshot")
            col_a, col_b = st.columns([1.3, 1.0])
            with col_a:
                st.write(
                    f"Between **{start_date.isoformat()}** and **{end_date.isoformat()}**, "
                    f"**{kpis['entry_count']}** public reports logged **{kpis['total_items']:,} items** "
                    f"(estimated **{kpis['total_kg']:.2f} kg**) across **{kpis['active_points']}** active locations."
                )
                if campus_impact.reduction_pct is not None:
                    st.write(
                        f"Estimated daily rate is **{campus_impact.current_daily_avg:.2f} kg/day** "
                        f"against the baseline of **{campus_impact.baseline_daily_avg:.2f} kg/day** "
                        f"({campus_impact.message})"
                    )
            with col_b:
                st.info(
                    "**Why this matters:** Easy QR reporting lets anyone on campus log plastic bottles, "
                    "polythene, cans, glass, or litter with a photo—helping reduce waste at hotspots (SDG 12 & SDG 14)."
                )

            if "photo_path" in entries_df.columns:
                photo_rows = entries_df.loc[entries_df["photo_path"].notna()].head(4)
                existing_photos = []
                for _, row in photo_rows.iterrows():
                    img_path = Path(str(row["photo_path"]))
                    if not img_path.is_absolute():
                        img_path = PROJECT_ROOT / img_path
                    if img_path.exists():
                        existing_photos.append((img_path, row))
                if existing_photos:
                    st.markdown("#### Recent Submitted Waste Photos")
                    cols = st.columns(len(existing_photos))
                    for col, (img_path, row) in zip(cols, existing_photos):
                        loc = row["custom_location"] or row["point_name"]
                        col.image(
                            str(img_path),
                            caption=f"{row['plastic_type']} ({int(row['item_count'])}) — {loc}",
                            use_container_width=True,
                        )

    # 2. Trends Tab
    with tab_trends:
        granularity_label = st.radio(
            "Time grouping",
            options=["Daily", "Weekly"],
            horizontal=True,
        )
        trends_df = aggregate_trends(
            entries_df,
            granularity="daily" if granularity_label == "Daily" else "weekly",
        )
        if trends_df.empty:
            st.info("No data available to plot trends for the current filter selection.")
        else:
            metric_choice = st.radio(
                "Chart metric",
                options=["Estimated Weight (kg)", "Items Reported"],
                horizontal=True,
            )
            y_col = "total_kg" if metric_choice == "Estimated Weight (kg)" else "total_items"
            fig_trend = px.line(
                trends_df,
                x="period",
                y=y_col,
                markers=True,
                title=f"{granularity_label} Waste Trend — {metric_choice}",
                labels={"period": "Date", y_col: metric_choice},
                color_discrete_sequence=["#0F766E"],
            )
            fig_trend.update_traces(line=dict(width=3), marker=dict(size=7))
            fig_trend.update_layout(
                hovermode="x unified",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=10, r=10, t=45, b=10),
            )
            st.plotly_chart(fig_trend, use_container_width=True)

    # 3. Locations and Types Tab
    with tab_locations:
        if entries_df.empty:
            st.info("No collection records match the selected filters.")
        else:
            col_loc, col_type = st.columns(2)
            with col_loc:
                fig_loc = px.bar(
                    point_df,
                    x="point_label",
                    y="total_kg",
                    text="total_kg",
                    title="Estimated Weight by Location (kg)",
                    labels={"point_label": "Collection Point", "total_kg": "Est. Weight (kg)"},
                    color="point_label",
                    color_discrete_sequence=[
                        "#0F766E",
                        "#0284C7",
                        "#14B8A6",
                        "#0EA5E9",
                        "#0D9488",
                        "#64748B",
                    ],
                )
                fig_loc.update_traces(texttemplate="%{text:.2f}", textposition="outside")
                fig_loc.update_layout(
                    showlegend=False,
                    plot_bgcolor="rgba(0,0,0,0)",
                    margin=dict(l=10, r=10, t=45, b=10),
                )
                st.plotly_chart(fig_loc, use_container_width=True)

            with col_type:
                fig_donut = px.pie(
                    plastic_df,
                    names="plastic_type",
                    values="total_items",
                    hole=0.52,
                    title="Waste Categories (by Item Count)",
                    color_discrete_sequence=[
                        "#0F766E",
                        "#0284C7",
                        "#10B981",
                        "#38BDF8",
                        "#0D9488",
                        "#6366F1",
                        "#F59E0B",
                        "#94A3B8",
                    ],
                )
                fig_donut.update_traces(textposition="inside", textinfo="percent+label")
                fig_donut.update_layout(margin=dict(l=10, r=10, t=45, b=10))
                st.plotly_chart(fig_donut, use_container_width=True)

            st.markdown("#### Top Collection Points")
            top_display = point_df[["point_label", "total_items", "total_kg", "entry_count"]].rename(
                columns={
                    "point_label": "Collection Point",
                    "total_items": "Items",
                    "total_kg": "Est. Weight (kg)",
                    "entry_count": "Reports",
                }
            )
            st.dataframe(top_display, use_container_width=True, hide_index=True)

            st.markdown("#### Manual Locations ('Other') Breakdown")
            if manual_df.empty:
                st.caption("No manually entered ('Other') locations in the selected filter range.")
            else:
                manual_display = manual_df.rename(
                    columns={
                        "custom_location": "Specified Location",
                        "total_items": "Items",
                        "total_kg": "Est. Weight (kg)",
                        "entry_count": "Reports",
                    }
                )
                st.dataframe(manual_display, use_container_width=True, hide_index=True)

    # 4. Map Tab
    with tab_map:
        st.info("Entries from manually entered locations are not shown on the map.")
        map_df = aggregate_map_points(entries_df, points_df)
        if map_df.empty:
            st.warning("No fixed collection points with GPS coordinates are available.")
        else:
            center_lat = float(map_df["latitude"].mean())
            center_lon = float(map_df["longitude"].mean())
            fmap = folium.Map(location=[center_lat, center_lon], zoom_start=17, tiles="OpenStreetMap")

            max_kg = float(map_df["total_kg"].max()) if float(map_df["total_kg"].max()) > 0 else 1.0
            for _, row in map_df.iterrows():
                kg = float(row["total_kg"])
                items = int(row["total_items"])
                count = int(row["entry_count"])
                radius = 9 + (kg / max_kg) * 16 if kg > 0 else 8
                color = "#0F766E" if kg >= max_kg * 0.5 else ("#0284C7" if kg > 0 else "#64748B")
                popup_html = (
                    f"<div style='min-width:170px'>"
                    f"<strong>{row['name']}</strong><br/>"
                    f"Items reported: <b>{items:,}</b><br/>"
                    f"Est. weight: <b>{kg:.2f} kg</b><br/>"
                    f"Reports: {count}"
                    f"</div>"
                )
                folium.CircleMarker(
                    location=[float(row["latitude"]), float(row["longitude"])],
                    radius=radius,
                    color=color,
                    fill=True,
                    fill_color=color,
                    fill_opacity=0.72,
                    popup=folium.Popup(popup_html, max_width=240),
                    tooltip=f"{row['name']}: {items} items ({kg:.2f} kg)",
                ).add_to(fmap)

            st_folium(
                fmap,
                use_container_width=True,
                height=460,
                returned_objects=[],
            )

    # 5. Impact vs Baseline Tab
    with tab_impact:
        st.markdown("#### Campus-Level Impact vs Baseline Survey")
        _render_impact_badge(campus_impact)
        st.write("")

        m1, m2, m3 = st.columns(3)
        with m1:
            _render_kpi_card(
                "Baseline Daily Avg",
                f"{campus_impact.baseline_daily_avg:.2f} kg/day",
            )
        with m2:
            _render_kpi_card(
                "Current Est. Daily Avg",
                f"{campus_impact.current_daily_avg:.2f} kg/day",
            )
        with m3:
            red_display = (
                f"{campus_impact.reduction_pct:.1f}%"
                if campus_impact.reduction_pct is not None
                else "N/A"
            )
            _render_kpi_card("Reduction %", red_display)

        if campus_impact.status == "no_baseline":
            st.warning(campus_impact.message)
        elif campus_impact.status == "no_data":
            st.info(campus_impact.message)
        elif campus_impact.status == "increase":
            st.error(campus_impact.message)
        elif campus_impact.target_met:
            st.success(campus_impact.message)
        else:
            st.warning(campus_impact.message)

        if campus_impact.status not in ("no_baseline", "no_data"):
            target_avg = campus_impact.baseline_daily_avg * (1.0 - target_pct / 100.0)
            comp_df = pd.DataFrame(
                [
                    {
                        "Period": "Baseline Survey",
                        "Daily Avg (kg/day)": campus_impact.baseline_daily_avg,
                    },
                    {
                        "Period": "Current Selected Period",
                        "Daily Avg (kg/day)": campus_impact.current_daily_avg,
                    },
                ]
            )
            fig_base = go.Figure()
            fig_base.add_trace(
                go.Bar(
                    x=comp_df["Period"],
                    y=comp_df["Daily Avg (kg/day)"],
                    text=[f"{v:.2f} kg/day" for v in comp_df["Daily Avg (kg/day)"]],
                    textposition="outside",
                    marker_color=[
                        "#64748B",
                        "#0F766E" if campus_impact.target_met else "#DC2626",
                    ],
                )
            )
            fig_base.add_hline(
                y=target_avg,
                line_dash="dash",
                line_color="#0284C7",
                annotation_text=f"Target ({target_pct:.0f}% reduction: {target_avg:.2f} kg/day)",
                annotation_position="top right",
            )
            fig_base.update_layout(
                title="Campus Daily Average Waste: Baseline vs Current (Estimated kg/day)",
                yaxis_title="kg / day",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=10, r=10, t=45, b=10),
                yaxis_range=[
                    0,
                    max(
                        campus_impact.baseline_daily_avg,
                        campus_impact.current_daily_avg,
                    )
                    * 1.25,
                ],
            )
            st.plotly_chart(fig_base, use_container_width=True)

        if point_impacts:
            st.markdown("#### Per-Point Baseline Breakdown")
            rows = []
            for item in point_impacts:
                rows.append(
                    {
                        "Collection Point": item.scope_name,
                        "Baseline Avg (kg/day)": round(item.baseline_daily_avg, 2),
                        "Current Avg (kg/day)": round(item.current_daily_avg, 2),
                        "Reduction (%)": f"{item.reduction_pct:.1f}%"
                        if item.reduction_pct is not None
                        else "N/A",
                        "Target Met": "Yes" if item.target_met else "No",
                        "Status": item.message,
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # 6. Download Tab
    with tab_download:
        st.markdown("#### Export Filtered Data & Impact Report")
        st.caption(
            "Exports contain collection totals, item counts, locations, waste categories, "
            "and baseline metrics only. No personal data is included."
        )

        filter_desc = (
            f"{start_date.isoformat()} to {end_date.isoformat()} | "
            f"Locations: {', '.join(selected_locations) if selected_locations else 'None'} | "
            f"Categories: {', '.join(selected_plastics) if selected_plastics else 'None'}"
        )

        csv_bytes = build_csv_export(entries_df)
        pdf_bytes = build_pdf_report(
            project_title=project_title,
            filter_summary=filter_desc,
            kpis=kpis,
            point_df=point_df,
            manual_df=manual_df,
            plastic_df=plastic_df,
            campus_impact=campus_impact,
        )

        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                label="Download Filtered CSV",
                data=csv_bytes,
                file_name=f"waste_reports_{start_date.isoformat()}_to_{end_date.isoformat()}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with dl2:
            st.download_button(
                label="Download Formatted PDF Report",
                data=pdf_bytes,
                file_name=f"waste_impact_report_{end_date.isoformat()}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )

    _render_footer(project_title)


if __name__ == "__main__":
    main()
