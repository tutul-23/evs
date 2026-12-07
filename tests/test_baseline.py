"""Unit tests for baseline comparison and reduction % edge cases."""

import pandas as pd

from core.baseline import calculate_campus_and_point_impacts, calculate_impact


def test_reduction_target_met():
    # Baseline: 300 kg over 30 days = 10.0 kg/day
    # Current: 150 kg over 20 days = 7.5 kg/day -> 25% reduction (>= 20% target)
    res = calculate_impact(
        scope_name="BMSIT&M Campus",
        baseline_total_kg=300.0,
        baseline_start="2026-09-01",
        baseline_end="2026-09-30",
        current_total_kg=150.0,
        current_start="2026-10-01",
        current_end="2026-10-20",
        entry_count=20,
        target_pct=20.0,
    )
    assert res.baseline_daily_avg == 10.0
    assert res.current_daily_avg == 7.5
    assert res.reduction_pct == 25.0
    assert res.target_met is True
    assert res.status == "target_met"


def test_reduction_below_target():
    # Baseline: 10.0 kg/day; Current: 9.0 kg/day -> 10% reduction (< 20% target)
    res = calculate_impact(
        scope_name="BMSIT&M Campus",
        baseline_total_kg=300.0,
        baseline_start="2026-09-01",
        baseline_end="2026-09-30",
        current_total_kg=90.0,
        current_start="2026-10-01",
        current_end="2026-10-10",
        entry_count=10,
        target_pct=20.0,
    )
    assert res.reduction_pct == 10.0
    assert res.target_met is False
    assert res.status == "below_target"


def test_baseline_zero_handled_gracefully():
    res = calculate_impact(
        scope_name="BMSIT&M Campus",
        baseline_total_kg=0.0,
        baseline_start="2026-09-01",
        baseline_end="2026-09-30",
        current_total_kg=50.0,
        current_start="2026-10-01",
        current_end="2026-10-10",
        entry_count=5,
        target_pct=20.0,
    )
    assert res.status == "no_baseline"
    assert res.reduction_pct is None
    assert res.target_met is False
    assert "greater than 0" in res.message


def test_no_data_handled_gracefully():
    res = calculate_impact(
        scope_name="BMSIT&M Campus",
        baseline_total_kg=300.0,
        baseline_start="2026-09-01",
        baseline_end="2026-09-30",
        current_total_kg=0.0,
        current_start="2026-10-01",
        current_end="2026-10-10",
        entry_count=0,
        target_pct=20.0,
    )
    assert res.status == "no_data"
    assert res.reduction_pct is None
    assert res.target_met is False


def test_negative_reduction_increase_handled_gracefully():
    # Baseline: 10.0 kg/day; Current: 12.5 kg/day -> -25% reduction (increase)
    res = calculate_impact(
        scope_name="BMSIT&M Campus",
        baseline_total_kg=300.0,
        baseline_start="2026-09-01",
        baseline_end="2026-09-30",
        current_total_kg=125.0,
        current_start="2026-10-01",
        current_end="2026-10-10",
        entry_count=10,
        target_pct=20.0,
    )
    assert res.status == "increase"
    assert res.reduction_pct == -25.0
    assert res.target_met is False
    assert "increased by 25.0%" in res.message


def test_campus_and_per_point_impacts():
    entries_df = pd.DataFrame(
        [
            {"point_id": 1, "weight_kg": 40.0},
            {"point_id": 4, "weight_kg": 30.0},
        ]
    )
    baselines_df = pd.DataFrame(
        [
            {
                "area_name": "BMSIT&M Campus",
                "point_id": None,
                "point_name": None,
                "start_date": "2026-09-01",
                "end_date": "2026-09-10",
                "total_kg": 100.0,  # 10 kg/day
            },
            {
                "area_name": "BMSIT&M Campus",
                "point_id": 1,
                "point_name": "Canteen (Lab Block, 1st Floor)",
                "start_date": "2026-09-01",
                "end_date": "2026-09-10",
                "total_kg": 60.0,  # 6 kg/day
            },
        ]
    )
    campus, per_point = calculate_campus_and_point_impacts(
        entries_df,
        baselines_df,
        current_start="2026-10-01",
        current_end="2026-10-10",
        target_pct=20.0,
    )
    assert campus.reduction_pct == 30.0
    assert campus.target_met is True
    assert len(per_point) == 1
    assert per_point[0].scope_name == "Canteen (Lab Block, 1st Floor)"
    assert per_point[0].current_daily_avg == 4.0
