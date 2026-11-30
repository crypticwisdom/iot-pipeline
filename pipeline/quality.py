import pandas as pd
import numpy as np


def detect_r1_value_out_of_range(readings_df: pd.DataFrame) -> pd.DataFrame:
    """
    R1: Flag readings where value < 0 or value > 1000.
    Severity: error
    """
    # Find rows where value is outside valid range
    mask = (readings_df["value"] < 0) | (readings_df["value"] > 1000)
    bad_rows = readings_df[mask].copy()

    if bad_rows.empty:
        return pd.DataFrame(columns=["rule_id","device_id","site_id","ts","severity","batch_id","details"])

    anomalies = pd.DataFrame({
        "rule_id":   "R1",
        "device_id": bad_rows["device_id"].values,
        "site_id":   bad_rows["site_id"].values,
        "ts":        bad_rows["ts"].values,
        "severity":  "error",
        "batch_id":  bad_rows["batch_id"].values,
        # details = the offending value as a string
        "details":   bad_rows["value"].astype(str).values,
    })

    return anomalies

def detect_r2_fault_state(readings_df: pd.DataFrame) -> pd.DataFrame:
    """
    R2: Flag readings where state == "FAULT".
    Severity: warning
    """
    mask = readings_df["state"] == "FAULT"
    bad_rows = readings_df[mask].copy()

    if bad_rows.empty:
        return pd.DataFrame(columns=["rule_id","device_id","site_id","ts","severity","batch_id","details"])

    anomalies = pd.DataFrame({
        "rule_id":   "R2",
        "device_id": bad_rows["device_id"].values,
        "site_id":   bad_rows["site_id"].values,
        "ts":        bad_rows["ts"].values,
        "severity":  "warning",
        "batch_id":  bad_rows["batch_id"].values,
        "details":   "FAULT",  # literal state value, kept for easy filtering
    })

    return anomalies


def detect_r3_value_spike(readings_df: pd.DataFrame) -> pd.DataFrame:
    """
    R3: Per device, for each reading at position >= 30, compute mean and
    std of the previous 30 readings. Flag if |value - mean| > 5 * std.
    Severity: warning
    """
    anomaly_rows = []

    # Process each device separately
    # groupby("device_id") splits the DataFrame into groups — one per device
    for device_id, device_df in readings_df.groupby("device_id"):

        # Sort by (ts, batch_id) — canonical order, so the rolling window is deterministic
        device_df = device_df.sort_values(
            by=["ts", "batch_id"]
        ).reset_index(drop=True)

        values = device_df["value"].to_numpy()  # convert to numpy array for speed

        # Loop through readings starting at position 30 (index 30)
        for i in range(30, len(values)):
            # The window is the 30 readings BEFORE position i
            window = values[i - 30 : i]  # positions i-30 to i-1

            mu = window.mean()           # average of the 30 values
            sigma = window.std(ddof=0)   # population std deviation

            # Only check for spike if sigma > 0
            # (if all 30 values are identical, sigma=0, skip)
            if sigma > 0:
                z_score = (values[i] - mu) / sigma
                if abs(z_score) > 5:
                    row = device_df.iloc[i]
                    anomaly_rows.append({
                        "rule_id":   "R3",
                        "device_id": row["device_id"],
                        "site_id":   row["site_id"],
                        "ts":        row["ts"],
                        "severity":  "warning",
                        "batch_id":  row["batch_id"],
                        # z-score rounded to 2 decimal places as a string
                        "details":   str(round(z_score, 2)),
                    })

    if not anomaly_rows:
        return pd.DataFrame(columns=["rule_id","device_id","site_id","ts","severity","batch_id","details"])

    return pd.DataFrame(anomaly_rows)



def detect_r4_device_silence(
    readings_df: pd.DataFrame,
    devices_df: pd.DataFrame
) -> pd.DataFrame:
    """
    R4: For devices with expected_interval_s <= 300, find every UTC hour
    between first_hour and last_hour where the device has zero readings.
    Severity: error
    """
    anomaly_rows = []

    # Only check devices with expected_interval_s <= 300 (5 minutes or less)
    frequent_devices = devices_df[
        devices_df["expected_interval_s"] <= 300
    ].copy()

    # Convert commissioned_at to datetime
    frequent_devices["commissioned_at"] = pd.to_datetime(
        frequent_devices["commissioned_at"], utc=True
    )

    for _, device in frequent_devices.iterrows():
        device_id = device["device_id"]
        commissioned_at = device["commissioned_at"]

        # Get this device's readings
        device_readings = readings_df[readings_df["device_id"] == device_id]

        # If device has no readings at all, skip
        if device_readings.empty:
            continue

        # first_hour = smallest UTC hour boundary >= commissioned_at
        # Example: commissioned_at = 2026-04-01T06:30:00Z
        #          first_hour       = 2026-04-01T07:00:00Z
        # ceil means "round UP to the nearest hour"
        first_hour = commissioned_at.ceil("h")

        # last_hour = floor of the device's latest reading timestamp
        # Example: device_max_ts = 2026-04-30T14:47:00Z
        #          last_hour     = 2026-04-30T14:00:00Z
        device_max_ts = device_readings["ts"].max()
        last_hour = device_max_ts.floor("h")

        # If first_hour > last_hour, no range to check
        if first_hour > last_hour:
            continue

        # Generate every UTC hour boundary from first_hour to last_hour
        # Example: first_hour=10:00, last_hour=13:00
        #          → [10:00, 11:00, 12:00, 13:00]
        all_hours = pd.date_range(
            start=first_hour,
            end=last_hour,
            freq="h",
            tz="UTC"
        )

        # For each hour, check if device has any readings in [H, H+1h)
        for H in all_hours:
            H_end = H + pd.Timedelta(hours=1)

            # Count readings in this hour window
            readings_in_hour = device_readings[
                (device_readings["ts"] >= H) &
                (device_readings["ts"] < H_end)
            ]

            # If zero readings → silence anomaly
            if len(readings_in_hour) == 0:
                anomaly_rows.append({
                    "rule_id":   "R4",
                    "device_id": device_id,
                    "site_id":   device["site_id"],
                    "ts":        H,
                    "severity":  "error",
                    "batch_id":  None,  # R4 has no specific reading
                    # details = ISO-8601 string with millisecond precision
                    "details":   H.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                })

    if not anomaly_rows:
        return pd.DataFrame(columns=["rule_id","device_id","site_id","ts","severity","batch_id","details"])

    return pd.DataFrame(anomaly_rows)


def run_quality_checks(
    readings_df: pd.DataFrame,
    devices_df: pd.DataFrame
) -> pd.DataFrame:
    """
    Run all 4 anomaly rules and combine results into one dq_anomalies table.
    Handles natural key deduplication: (rule_id, device_id, ts) must be unique.
    """
    print("Running quality checks...")

    r1 = detect_r1_value_out_of_range(readings_df)
    print(f"  R1 (value_out_of_range): {len(r1)} anomalies")

    r2 = detect_r2_fault_state(readings_df)
    print(f"  R2 (fault_state):        {len(r2)} anomalies")

    r3 = detect_r3_value_spike(readings_df)
    print(f"  R3 (value_spike):        {len(r3)} anomalies")

    r4 = detect_r4_device_silence(readings_df, devices_df)
    print(f"  R4 (device_silence):     {len(r4)} anomalies")

    # Combine all anomalies into one DataFrame
    # pd.concat stacks DataFrames on top of each other (like UNION ALL in SQL)
    all_anomalies = pd.concat([r1, r2, r3, r4], ignore_index=True)

    # Fix: ensure all timestamps are UTC-aware after concat
    # This resolves any tz-naive vs tz-aware mismatch from empty DataFrames
    all_anomalies["ts"] = pd.to_datetime(all_anomalies["ts"], utc=True)

    # Natural key deduplication: (rule_id, device_id, ts) must be unique
    # If two readings share same ts and trigger same rule,
    # keep the one with lexicographically smallest batch_id
    all_anomalies = all_anomalies.sort_values(
        by=["rule_id", "device_id", "ts", "batch_id"],
        ascending=True,
        na_position="last"  # nulls (R4 batch_id) go last
    )
    all_anomalies = all_anomalies.drop_duplicates(
        subset=["rule_id", "device_id", "ts"],
        keep="first"
    )

    # Apply canonical sort order: (rule_id, device_id, ts)
    all_anomalies = all_anomalies.sort_values(
        by=["rule_id", "device_id", "ts"]
    ).reset_index(drop=True)

    print(f"  Total anomalies: {len(all_anomalies)}")
    return all_anomalies


