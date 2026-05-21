import pandas as pd
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pipeline.aggregate import compute_hourly_aggregates


def test_trapezoid_two_readings():
    """
    Single-reading hours contribute delivered_units = 0.
    Two readings: delivered_units = 0.5 * (r1 + r2) * duration_seconds.
    
    We use:
        reading 1: ts=10:00:00, rate=4.0, state=ACTIVE
        reading 2: ts=10:00:10, rate=6.0, state=IDLE
        duration = 10 seconds
    
    Expected delivered_units = 0.5 * (4.0 + 6.0) * 10 = 50.0
    Expected active_seconds  = 10 (reading 1 was ACTIVE)
    """
    fake_readings = pd.DataFrame([
        {
            "batch_id":    "batch-001",
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ts":          pd.Timestamp("2026-04-01T10:00:00Z"),
            "value":       50.0,
            "rate":        4.0,
            "state":       "ACTIVE",
            "temperature": None,
            "ingested_at": pd.Timestamp("2026-04-01T10:00:05Z"),
            "source_file": "raw/readings/2026-04-01T10.ndjson",
        },
        {
            "batch_id":    "batch-002",
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ts":          pd.Timestamp("2026-04-01T10:00:10Z"),
            "value":       52.0,
            "rate":        6.0,
            "state":       "IDLE",
            "temperature": None,
            "ingested_at": pd.Timestamp("2026-04-01T10:00:15Z"),
            "source_file": "raw/readings/2026-04-01T10.ndjson",
        },
    ])

    result = compute_hourly_aggregates(fake_readings)

    # Should produce exactly 1 row (one device, one hour)
    assert len(result) == 1, f"Expected 1 row, got {len(result)}"

    row = result.iloc[0]

    # Check delivered_units: 0.5 * (4.0 + 6.0) * 10 = 50.0
    assert abs(row["delivered_units"] - 50.0) < 0.0001, f"Expected delivered_units=50.0, got {row['delivered_units']}"

    # Check active_seconds: reading 1 was ACTIVE, duration=10s → 10
    assert row["active_seconds"] == 10, f"Expected active_seconds=10, got {row['active_seconds']}"

    # Check samples_count
    assert row["samples_count"] == 2, f"Expected samples_count=2, got {row['samples_count']}"

    print("✅ test_trapezoid_two_readings passed")


def test_trapezoid_single_reading_gives_zero():
    """
    A single reading in an hour should give delivered_units = 0
    because there's no pair to compute a trapezoid with.
    """
    fake_readings = pd.DataFrame([
        {
            "batch_id":    "batch-001",
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ts":          pd.Timestamp("2026-04-01T10:00:00Z"),
            "value":       50.0,
            "rate":        4.0,
            "state":       "ACTIVE",
            "temperature": None,
            "ingested_at": pd.Timestamp("2026-04-01T10:00:05Z"),
            "source_file": "raw/readings/2026-04-01T10.ndjson",
        },
    ])

    result = compute_hourly_aggregates(fake_readings)
    row = result.iloc[0]

    assert row["delivered_units"] == 0.0, f"Single reading should give delivered_units=0, got {row['delivered_units']}"
    assert row["active_seconds"] == 0, f"Single reading should give active_seconds=0, got {row['active_seconds']}"

    print("✅ test_trapezoid_single_reading_gives_zero passed")