"""Unit tests for pure aggregation functions."""

import pandas as pd

from core.aggregation import (
    aggregate_by_plastic_type,
    aggregate_by_point,
    aggregate_manual_locations,
    aggregate_map_points,
    aggregate_trends,
    compute_kpis,
)


def _sample_entries() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "id": 1,
                "point_id": 1,
                "point_name": "Canteen (Lab Block, 1st Floor)",
                "is_other": 0,
                "plastic_type_id": 1,
                "plastic_type": "PET",
                "weight_kg": 4.5,
                "entry_date": "2026-10-05",
                "custom_location": None,
            },
            {
                "id": 2,
                "point_id": 4,
                "point_name": "Hostel",
                "is_other": 0,
                "plastic_type_id": 2,
                "plastic_type": "HDPE",
                "weight_kg": 3.0,
                "entry_date": "2026-10-05",
                "custom_location": None,
            },
            {
                "id": 3,
                "point_id": 6,
                "point_name": "Other (enter manually)",
                "is_other": 1,
                "plastic_type_id": 1,
                "plastic_type": "PET",
                "weight_kg": 2.0,
                "entry_date": "2026-10-06",
                "custom_location": "Seminar Hall",
            },
            {
                "id": 4,
                "point_id": 6,
                "point_name": "Other (enter manually)",
                "is_other": 1,
                "plastic_type_id": 5,
                "plastic_type": "PP",
                "weight_kg": 1.5,
                "entry_date": "2026-10-12",
                "custom_location": "Sports Ground",
            },
        ]
    )


def test_compute_kpis_and_plastic_aggregation():
    df = _sample_entries()
    kpis = compute_kpis(df)
    assert kpis["total_kg"] == 11.0
    assert kpis["entry_count"] == 4
    assert kpis["active_points"] == 3  # Canteen, Hostel, and rolled-up Other
    assert kpis["top_plastic_type"] == "PET"

    plastic_df = aggregate_by_plastic_type(df)
    assert plastic_df.iloc[0]["plastic_type"] == "PET"
    assert plastic_df.iloc[0]["total_kg"] == 6.5


def test_aggregate_trends_daily_and_weekly():
    df = _sample_entries()
    daily = aggregate_trends(df, granularity="daily")
    assert len(daily) == 3
    assert daily.iloc[0]["total_kg"] == 7.5

    weekly = aggregate_trends(df, granularity="weekly")
    # 2026-10-05 (Mon) and 2026-10-06 (Tue) share the same week; 2026-10-12 (Mon) is next week
    assert len(weekly) == 2
    assert weekly.iloc[0]["total_kg"] == 9.5
    assert weekly.iloc[1]["total_kg"] == 1.5


def test_manual_locations_roll_up_into_other_and_break_out_in_table():
    df = _sample_entries()
    by_point = aggregate_by_point(df)
    labels = list(by_point["point_label"])
    assert "Other" in labels
    other_row = by_point.loc[by_point["point_label"] == "Other"].iloc[0]
    assert other_row["total_kg"] == 3.5
    assert other_row["entry_count"] == 2

    manual = aggregate_manual_locations(df)
    assert list(manual["custom_location"]) == ["Seminar Hall", "Sports Ground"]
    assert list(manual["total_kg"]) == [2.0, 1.5]


def test_map_points_excludes_points_without_coordinates_and_is_other():
    df = _sample_entries()
    points_df = pd.DataFrame(
        [
            {"id": 1, "name": "Canteen (Lab Block, 1st Floor)", "latitude": 13.1342, "longitude": 77.5681, "is_other": 0},
            {"id": 4, "name": "Hostel", "latitude": 13.1349, "longitude": 77.5688, "is_other": 0},
            {"id": 5, "name": "Library", "latitude": None, "longitude": None, "is_other": 0},
            {"id": 6, "name": "Other (enter manually)", "latitude": None, "longitude": None, "is_other": 1},
        ]
    )
    map_df = aggregate_map_points(df, points_df)
    assert set(map_df["name"]) == {"Canteen (Lab Block, 1st Floor)", "Hostel"}
    assert "Other (enter manually)" not in set(map_df["name"])
    assert "Library" not in set(map_df["name"])
