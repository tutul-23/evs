"""Pure baseline comparison and plastic waste reduction algorithms."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import pandas as pd

ImpactStatus = Literal["target_met", "below_target", "increase", "no_baseline", "no_data"]


@dataclass(frozen=True)
class ImpactResult:
    """Result of comparing current collection rate against a baseline survey."""

    scope_name: str
    baseline_total_kg: float
    baseline_days: int
    baseline_daily_avg: float
    current_total_kg: float
    current_days: int
    current_daily_avg: float
    reduction_pct: float | None
    target_pct: float
    target_met: bool
    status: ImpactStatus
    message: str


def _to_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def days_inclusive(start_date: date | str, end_date: date | str) -> int:
    """Return inclusive calendar day count between two dates (0 if end < start)."""
    start = _to_date(start_date)
    end = _to_date(end_date)
    if end < start:
        return 0
    return (end - start).days + 1


def calculate_impact(
    *,
    scope_name: str,
    baseline_total_kg: float,
    baseline_start: date | str,
    baseline_end: date | str,
    current_total_kg: float,
    current_start: date | str,
    current_end: date | str,
    entry_count: int = 0,
    target_pct: float = 20.0,
) -> ImpactResult:
    """Calculate baseline vs. current daily average plastic waste and reduction %."""
    baseline_days = days_inclusive(baseline_start, baseline_end)
    current_days = days_inclusive(current_start, current_end)

    if baseline_days <= 0 or baseline_total_kg <= 0:
        return ImpactResult(
            scope_name=scope_name,
            baseline_total_kg=max(0.0, float(baseline_total_kg)),
            baseline_days=baseline_days,
            baseline_daily_avg=0.0,
            current_total_kg=round(float(current_total_kg), 2),
            current_days=current_days,
            current_daily_avg=0.0,
            reduction_pct=None,
            target_pct=float(target_pct),
            target_met=False,
            status="no_baseline",
            message="Baseline survey total must be greater than 0 kg to compute reduction %.",
        )

    baseline_daily_avg = float(baseline_total_kg) / baseline_days

    if entry_count <= 0 or current_days <= 0:
        return ImpactResult(
            scope_name=scope_name,
            baseline_total_kg=round(float(baseline_total_kg), 2),
            baseline_days=baseline_days,
            baseline_daily_avg=round(baseline_daily_avg, 2),
            current_total_kg=0.0,
            current_days=current_days,
            current_daily_avg=0.0,
            reduction_pct=None,
            target_pct=float(target_pct),
            target_met=False,
            status="no_data",
            message="No collection entries found in the selected date range.",
        )

    current_daily_avg = float(current_total_kg) / current_days
    reduction_pct = ((baseline_daily_avg - current_daily_avg) / baseline_daily_avg) * 100.0

    rounded_reduction = round(reduction_pct, 2)
    rounded_baseline_avg = round(baseline_daily_avg, 2)
    rounded_current_avg = round(current_daily_avg, 2)

    if reduction_pct < 0:
        increase_pct = abs(rounded_reduction)
        return ImpactResult(
            scope_name=scope_name,
            baseline_total_kg=round(float(baseline_total_kg), 2),
            baseline_days=baseline_days,
            baseline_daily_avg=rounded_baseline_avg,
            current_total_kg=round(float(current_total_kg), 2),
            current_days=current_days,
            current_daily_avg=rounded_current_avg,
            reduction_pct=rounded_reduction,
            target_pct=float(target_pct),
            target_met=False,
            status="increase",
            message=(
                f"Waste increased by {increase_pct:.1f}% compared to the baseline "
                f"daily average ({rounded_current_avg:.2f} vs {rounded_baseline_avg:.2f} kg/day)."
            ),
        )

    if reduction_pct >= target_pct:
        return ImpactResult(
            scope_name=scope_name,
            baseline_total_kg=round(float(baseline_total_kg), 2),
            baseline_days=baseline_days,
            baseline_daily_avg=rounded_baseline_avg,
            current_total_kg=round(float(current_total_kg), 2),
            current_days=current_days,
            current_daily_avg=rounded_current_avg,
            reduction_pct=rounded_reduction,
            target_pct=float(target_pct),
            target_met=True,
            status="target_met",
            message=(
                f"Target met: {rounded_reduction:.1f}% reduction achieved "
                f"(target: {target_pct:.0f}%)."
            ),
        )

    return ImpactResult(
        scope_name=scope_name,
        baseline_total_kg=round(float(baseline_total_kg), 2),
        baseline_days=baseline_days,
        baseline_daily_avg=rounded_baseline_avg,
        current_total_kg=round(float(current_total_kg), 2),
        current_days=current_days,
        current_daily_avg=rounded_current_avg,
        reduction_pct=rounded_reduction,
        target_pct=float(target_pct),
        target_met=False,
        status="below_target",
        message=(
            f"{rounded_reduction:.1f}% reduction achieved — below the "
            f"{target_pct:.0f}% target."
        ),
    )


def calculate_campus_and_point_impacts(
    entries_df: pd.DataFrame,
    baselines_df: pd.DataFrame,
    *,
    current_start: date | str,
    current_end: date | str,
    target_pct: float = 20.0,
) -> tuple[ImpactResult, list[ImpactResult]]:
    """Compute campus-level impact plus per-point impacts where baselines exist."""
    campus_rows = baselines_df.loc[baselines_df["point_id"].isna()]
    if campus_rows.empty:
        campus_impact = ImpactResult(
            scope_name="BMSIT&M Campus",
            baseline_total_kg=0.0,
            baseline_days=0,
            baseline_daily_avg=0.0,
            current_total_kg=round(float(entries_df["weight_kg"].sum()), 2)
            if not entries_df.empty
            else 0.0,
            current_days=days_inclusive(current_start, current_end),
            current_daily_avg=0.0,
            reduction_pct=None,
            target_pct=float(target_pct),
            target_met=False,
            status="no_baseline",
            message="No campus baseline survey has been loaded.",
        )
    else:
        campus_row = campus_rows.iloc[0]
        campus_impact = calculate_impact(
            scope_name=str(campus_row.get("area_name") or "BMSIT&M Campus"),
            baseline_total_kg=float(campus_row["total_kg"]),
            baseline_start=str(campus_row["start_date"]),
            baseline_end=str(campus_row["end_date"]),
            current_total_kg=float(entries_df["weight_kg"].sum())
            if not entries_df.empty
            else 0.0,
            current_start=current_start,
            current_end=current_end,
            entry_count=int(len(entries_df)),
            target_pct=target_pct,
        )

    point_impacts: list[ImpactResult] = []
    point_rows = baselines_df.loc[baselines_df["point_id"].notna()]
    for _, row in point_rows.iterrows():
        pid = int(row["point_id"])
        point_name = str(row.get("point_name") or f"Point {pid}")
        if entries_df.empty:
            subset = entries_df
        else:
            subset = entries_df.loc[entries_df["point_id"] == pid]
        point_impacts.append(
            calculate_impact(
                scope_name=point_name,
                baseline_total_kg=float(row["total_kg"]),
                baseline_start=str(row["start_date"]),
                baseline_end=str(row["end_date"]),
                current_total_kg=float(subset["weight_kg"].sum())
                if not subset.empty
                else 0.0,
                current_start=current_start,
                current_end=current_end,
                entry_count=int(len(subset)),
                target_pct=target_pct,
            )
        )

    return campus_impact, point_impacts
