"""Pure aggregation helpers for dashboard KPIs, trends, locations, and map data."""

from __future__ import annotations

from typing import Any, Literal

import pandas as pd

from core.auth import normalise_custom_location


def _ensure_item_count(df: pd.DataFrame) -> pd.DataFrame:
    if "item_count" in df.columns:
        return df
    out = df.copy()
    out["item_count"] = 1
    return out


def compute_kpis(entries_df: pd.DataFrame) -> dict[str, Any]:
    """Compute top-level KPI summary values from filtered public entries."""
    if entries_df.empty:
        return {
            "total_kg": 0.0,
            "total_items": 0,
            "entry_count": 0,
            "active_points": 0,
            "top_plastic_type": "N/A",
        }

    df = _ensure_item_count(entries_df)
    total_kg = float(df["weight_kg"].sum())
    total_items = int(df["item_count"].sum())
    entry_count = int(len(df))

    fixed_points = df.loc[df["is_other"] == 0, "point_id"].nunique()
    has_other = int((df["is_other"] == 1).any())
    active_points = int(fixed_points) + has_other

    by_type = (
        df.groupby("plastic_type", as_index=False)["item_count"]
        .sum()
        .sort_values(by=["item_count", "plastic_type"], ascending=[False, True])
    )
    top_plastic_type = str(by_type.iloc[0]["plastic_type"]) if not by_type.empty else "N/A"

    return {
        "total_kg": round(total_kg, 2),
        "total_items": total_items,
        "entry_count": entry_count,
        "active_points": active_points,
        "top_plastic_type": top_plastic_type,
    }


def aggregate_trends(
    entries_df: pd.DataFrame,
    granularity: Literal["daily", "weekly"] = "daily",
) -> pd.DataFrame:
    """Aggregate estimated weight (kg) and items by day or ISO week (Monday start)."""
    columns = ["period", "total_kg", "total_items", "entry_count"]
    if entries_df.empty:
        return pd.DataFrame(columns=columns)

    df = _ensure_item_count(entries_df).copy()
    dates = pd.to_datetime(df["entry_date"], errors="coerce")
    df = df.loc[dates.notna()].copy()
    if df.empty:
        return pd.DataFrame(columns=columns)

    parsed = pd.to_datetime(df["entry_date"])
    if granularity == "weekly":
        df["period"] = (parsed - pd.to_timedelta(parsed.dt.weekday, unit="D")).dt.date
    elif granularity == "daily":
        df["period"] = parsed.dt.date
    else:
        raise ValueError("granularity must be 'daily' or 'weekly'")

    grouped = (
        df.groupby("period", as_index=False)
        .agg(
            total_kg=("weight_kg", "sum"),
            total_items=("item_count", "sum"),
            entry_count=("weight_kg", "count"),
        )
        .sort_values("period", ascending=True)
        .reset_index(drop=True)
    )
    grouped["total_kg"] = grouped["total_kg"].round(2)
    grouped["total_items"] = grouped["total_items"].astype(int)
    return grouped


def aggregate_by_point(entries_df: pd.DataFrame) -> pd.DataFrame:
    """Sum items & estimated kg by collection point, rolling manual entries into 'Other'."""
    columns = ["point_label", "is_other", "total_kg", "total_items", "entry_count"]
    if entries_df.empty:
        return pd.DataFrame(columns=columns)

    df = _ensure_item_count(entries_df).copy()
    df["point_label"] = df.apply(
        lambda row: "Other" if int(row["is_other"]) == 1 else str(row["point_name"]),
        axis=1,
    )
    grouped = (
        df.groupby(["point_label", "is_other"], as_index=False)
        .agg(
            total_kg=("weight_kg", "sum"),
            total_items=("item_count", "sum"),
            entry_count=("weight_kg", "count"),
        )
        .sort_values(by=["total_kg", "point_label"], ascending=[False, True])
        .reset_index(drop=True)
    )
    grouped["total_kg"] = grouped["total_kg"].round(2)
    grouped["total_items"] = grouped["total_items"].astype(int)
    return grouped[columns]


def aggregate_manual_locations(entries_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate manual ('Other') entries by normalised custom_location."""
    columns = ["custom_location", "total_kg", "total_items", "entry_count"]
    if entries_df.empty:
        return pd.DataFrame(columns=columns)

    df = _ensure_item_count(entries_df)
    manual = df.loc[df["is_other"] == 1].copy()
    if manual.empty:
        return pd.DataFrame(columns=columns)

    manual["custom_location"] = manual["custom_location"].apply(
        lambda v: normalise_custom_location(v) or "Unspecified"
    )
    grouped = (
        manual.groupby("custom_location", as_index=False)
        .agg(
            total_kg=("weight_kg", "sum"),
            total_items=("item_count", "sum"),
            entry_count=("weight_kg", "count"),
        )
        .sort_values(by=["total_kg", "custom_location"], ascending=[False, True])
        .reset_index(drop=True)
    )
    grouped["total_kg"] = grouped["total_kg"].round(2)
    grouped["total_items"] = grouped["total_items"].astype(int)
    return grouped[columns]


def aggregate_by_plastic_type(entries_df: pd.DataFrame) -> pd.DataFrame:
    """Sum items & estimated kg and compute percentage share by waste category."""
    columns = ["plastic_type", "total_kg", "total_items", "entry_count", "share_pct"]
    if entries_df.empty:
        return pd.DataFrame(columns=columns)

    df = _ensure_item_count(entries_df)
    grouped = (
        df.groupby("plastic_type", as_index=False)
        .agg(
            total_kg=("weight_kg", "sum"),
            total_items=("item_count", "sum"),
            entry_count=("weight_kg", "count"),
        )
        .sort_values(by=["total_items", "plastic_type"], ascending=[False, True])
        .reset_index(drop=True)
    )
    grand_items = float(grouped["total_items"].sum())
    grouped["share_pct"] = (
        (grouped["total_items"] / grand_items * 100.0).round(1) if grand_items > 0 else 0.0
    )
    grouped["total_kg"] = grouped["total_kg"].round(2)
    grouped["total_items"] = grouped["total_items"].astype(int)
    return grouped[columns]


def aggregate_map_points(
    entries_df: pd.DataFrame,
    points_df: pd.DataFrame,
) -> pd.DataFrame:
    """Return fixed points with valid coordinates and their aggregated collection totals.

    Points marked ``is_other == 1`` or lacking latitude/longitude are excluded.
    """
    columns = ["id", "name", "latitude", "longitude", "total_kg", "total_items", "entry_count"]
    if points_df.empty:
        return pd.DataFrame(columns=columns)

    geo_points = points_df.loc[
        (points_df["is_other"] == 0)
        & points_df["latitude"].notna()
        & points_df["longitude"].notna()
    ].copy()
    if geo_points.empty:
        return pd.DataFrame(columns=columns)

    if entries_df.empty:
        geo_points["total_kg"] = 0.0
        geo_points["total_items"] = 0
        geo_points["entry_count"] = 0
        return geo_points[columns].reset_index(drop=True)

    df = _ensure_item_count(entries_df)
    fixed_entries = df.loc[df["is_other"] == 0]
    totals = (
        fixed_entries.groupby("point_id", as_index=False)
        .agg(
            total_kg=("weight_kg", "sum"),
            total_items=("item_count", "sum"),
            entry_count=("weight_kg", "count"),
        )
    )

    merged = geo_points.merge(
        totals,
        left_on="id",
        right_on="point_id",
        how="left",
    )
    merged["total_kg"] = merged["total_kg"].fillna(0.0).round(2)
    merged["total_items"] = merged["total_items"].fillna(0).astype(int)
    merged["entry_count"] = merged["entry_count"].fillna(0).astype(int)
    return merged[columns].sort_values("total_kg", ascending=False).reset_index(drop=True)
