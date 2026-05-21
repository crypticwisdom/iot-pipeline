import pandas as pd
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pipeline.quality import detect_r1_value_out_of_range


def test_r1_flags_out_of_range_values():
    """
    R1 should flag readings where value < 0 or value > 1000.
    Valid readings (0 <= value <= 1000) should NOT be flagged.
    
    We use 4 readings:
    - value=500   → valid, no anomaly
    - value=-1    → invalid (< 0), should be flagged
    - value=1001  → invalid (> 1000), should be flagged
    - value=0     → valid (boundary, exactly 0 is fine)
    """
    fake_readings = pd.DataFrame([
        {
            "batch_id":  "batch-001",
            "device_id": "dev-001",
            "site_id":   "site-01",
            "ts":        pd.Timestamp("2026-04-01T10:00:00Z"),
            "value":     500.0,    # valid
            "rate":      0.1,
            "state":     "ACTIVE",
        },
        {
            "batch_id":  "batch-002",
            "device_id": "dev-001",
            "site_id":   "site-01",
            "ts":        pd.Timestamp("2026-04-01T10:01:00Z"),
            "value":     -1.0,     # invalid — below 0
            "rate":      0.1,
            "state":     "ACTIVE",
        },
        {
            "batch_id":  "batch-003",
            "device_id": "dev-001",
            "site_id":   "site-01",
            "ts":        pd.Timestamp("2026-04-01T10:02:00Z"),
            "value":     1001.0,   # invalid — above 1000
            "rate":      0.1,
            "state":     "ACTIVE",
        },
        {
            "batch_id":  "batch-004",
            "device_id": "dev-001",
            "site_id":   "site-01",
            "ts":        pd.Timestamp("2026-04-01T10:03:00Z"),
            "value":     0.0,      # valid — boundary value
            "rate":      0.1,
            "state":     "ACTIVE",
        },
    ])

    result = detect_r1_value_out_of_range(fake_readings)

    # Should flag exactly 2 readings (-1.0 and 1001.0)
    assert len(result) == 2, f"Expected 2 anomalies, got {len(result)}"

    # All flagged rows should have rule_id = R1
    assert (result["rule_id"] == "R1").all(), "All anomalies should have rule_id=R1"

    # All flagged rows should have severity = error
    assert (result["severity"] == "error").all(), "R1 anomalies should have severity=error"

    # The flagged values should be -1.0 and 1001.0
    flagged_values = set(result["details"].values)
    assert "-1.0" in flagged_values, "Value -1.0 should be flagged"
    assert "1001.0" in flagged_values, "Value 1001.0 should be flagged"

    print("✅ test_r1_flags_out_of_range_values passed")