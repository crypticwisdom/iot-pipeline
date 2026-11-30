import pandas as pd
import numpy as np


def compute_hourly_aggregates(readings_df: pd.DataFrame) -> pd.DataFrame:
    """
    Produce one row per (device_id, hour_utc) with:
    - samples_count, value_avg, value_min, value_max
    - delivered_units (trapezoidal integration)
    - active_seconds (banker's rounding, clamped to [0, 3600])
    """
    print("Computing hourly aggregates...")

    # Step 1: Add an hour_utc column
    # date_trunc('hour') in SQL = .dt.floor("h") in pandas
    # Example: 2026-04-01T10:47:23Z → 2026-04-01T10:00:00Z
    readings_df = readings_df.copy()
    readings_df["hour_utc"] = readings_df["ts"].dt.floor("h")

    # Step 2: Compute simple aggregates using groupby
    # groupby groups rows with the same (device_id, hour_utc) together
    # then we compute min/avg/max/count on each group
    simple_aggs = (
        readings_df
        .groupby(["device_id", "site_id", "device_type", "hour_utc"])
        .agg(
            samples_count=("value", "count"),
            value_avg=("value", "mean"),
            value_min=("value", "min"),
            value_max=("value", "max"),
        )
        .reset_index()
    )

    # Step 3: Compute trapezoid and active_seconds per (device_id, hour_utc)
    # These require looking at pairs of consecutive readings, so we
    # can't do it with a simple groupby — we need a custom function
    trapezoid_results = []

    for (device_id, hour_utc), group in readings_df.groupby(["device_id", "hour_utc"]):
        # Sort by (ts, batch_id) — canonical order, so integration is deterministic
        group = group.sort_values(by=["ts", "batch_id"]).reset_index(drop=True)

        delivered_units = 0.0
        active_seconds_float = 0.0

        # Loop through consecutive PAIRS of readings
        # range(len-1) gives us pairs: (0,1), (1,2), (2,3)...
        for i in range(len(group) - 1):
            r_i   = group.iloc[i]      # current reading
            r_i1  = group.iloc[i + 1]  # next reading

            # Duration in seconds between the two readings
            duration_seconds = (
                r_i1["ts"] - r_i["ts"]
            ).total_seconds()

            # Trapezoid: average rate × duration
            delivered_units += (
                0.5 * (r_i["rate"] + r_i1["rate"]) * duration_seconds
            )

            # Active seconds: only count if EARLIER reading was ACTIVE
            if r_i["state"] == "ACTIVE":
                active_seconds_float += duration_seconds

        # Banker's rounding (Python's built-in round() does this)
        # then clamp to [0, 3600]
        active_seconds = round(active_seconds_float)
        active_seconds = max(0, min(3600, active_seconds))

        trapezoid_results.append({
            "device_id":      device_id,
            "hour_utc":       hour_utc,
            "delivered_units": delivered_units,
            "active_seconds":  active_seconds,
        })

    trapezoid_df = pd.DataFrame(trapezoid_results)

    # Step 4: Merge simple aggregates with trapezoid results
    # merge joins two DataFrames on matching columns — like SQL JOIN
    result = simple_aggs.merge(
        trapezoid_df,
        on=["device_id", "hour_utc"],
        how="left"
    )

    # Fill any nulls in delivered_units/active_seconds with 0
    # (happens for single-reading hours — trapezoid = 0 by definition)
    result["delivered_units"] = result["delivered_units"].fillna(0.0)
    result["active_seconds"]  = result["active_seconds"].fillna(0).astype(int)

    # Apply canonical sort order: (device_id, hour_utc) ascending
    result = result.sort_values(
        by=["device_id", "hour_utc"]
    ).reset_index(drop=True)

    print(f"  hourly_aggregates rows: {len(result)}")
    return result

