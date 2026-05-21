from __future__ import annotations

import sys
from pathlib import Path

# Allow running this file directly (e.g., `python pipeline/test_run.py`) by
# ensuring the package root (the directory containing `pipeline/`) is on sys.path.
_pkg_root = Path(__file__).resolve().parents[1]
if str(_pkg_root) not in sys.path:
    sys.path.insert(0, str(_pkg_root))

from pipeline.ingest import run_ingestion

# ------------------------------------------------------
# Point this at your data folder
counts = run_ingestion("./data")

print("\n--- VERIFICATION AGAINST GROUND TRUTH ---")

expected = {
    "files_read":                  720,
    "batches_total":               17247,
    "batches_unique":              16119,
    "batches_duplicate_discarded": 1128,
    "empty_batches":               40,
    "readings_total":              321115,
    "pre_commissioning_dropped":   16,
    "readings_kept":               321099,
}

# run_ingestion returns (readings_curated, deduped_batches, summary_counts)
# unpack correctly

readings_curated, deduped, summary_counts = counts

print(readings_curated, "\n\n\n\n\n\n\n")
all_passed = True
for key, expected_val in expected.items():
    actual_val = summary_counts[key]
    status = "PASS" if actual_val == expected_val else "FAIL"
    if actual_val != expected_val:
        all_passed = False
    print(f"{status}  {key}: got {actual_val}, expected {expected_val}")

print()
if all_passed:
    print("All ingestion checks passed! Ready to move on.")
else:
    print("Some checks failed. Let's fix before moving on.")

# ------------------------------------------------------




from pipeline.ingest import run_ingestion
from pipeline.quality import run_quality_checks
import pandas as pd

readings_curated, deduped, summary_counts = run_ingestion("./data")

# Load devices for R4
devices_df = pd.read_csv("./data/devices.csv")

anomalies = run_quality_checks(readings_curated, devices_df)

print("\n--- ANOMALY VERIFICATION ---")
expected_anomalies = {
    "R1": 198,
    "R2": 148,
    "R3": (373, 377),   # range allowed
    "R4": 80,
}

for rule, expected in expected_anomalies.items():
    actual = len(anomalies[anomalies["rule_id"] == rule])
    if isinstance(expected, tuple):
        status = "✅ PASS" if expected[0] <= actual <= expected[1] else "❌ FAIL"
        print(f"{status}  {rule}: got {actual}, expected {expected[0]}–{expected[1]}")
    else:
        status = "✅ PASS" if actual == expected else "❌ FAIL"
        print(f"{status}  {rule}: got {actual}, expected {expected}")


# -----------------------------------------------------------------------






from pipeline.aggregate import compute_hourly_aggregates

hourly_aggs = compute_hourly_aggregates(readings_curated)

print("\n--- AGGREGATE VERIFICATION ---")

row_count = len(hourly_aggs)
sum_delivered = hourly_aggs["delivered_units"].sum()
sum_active    = hourly_aggs["active_seconds"].sum()

expected_rows      = 8368
expected_delivered = 1431672.4692
expected_active    = 25175114

# Row count must be exact
status = "✅ PASS" if row_count == expected_rows else "❌ FAIL"
print(f"{status}  row_count: got {row_count}, expected {expected_rows}")

# delivered_units allowed tiny float difference
diff_delivered = abs(sum_delivered - expected_delivered)
status = "✅ PASS" if diff_delivered < 0.01 else "❌ FAIL"
print(f"{status}  sum delivered_units: got {sum_delivered:.4f}, expected {expected_delivered} (diff={diff_delivered:.6f})")

# active_seconds allowed difference of <= 10
diff_active = abs(sum_active - expected_active)
status = "✅ PASS" if diff_active <= 10 else "❌ FAIL"
print(f"{status}  sum active_seconds: got {sum_active}, expected {expected_active} (diff={diff_active})")




# ------------------------------- Billing 


from pipeline.billing import compute_hourly_billing

rate_card_df = pd.read_csv("./data/rate_card.csv")
billing = compute_hourly_billing(hourly_aggs, rate_card_df)

print("\n--- BILLING VERIFICATION ---")

row_count     = len(billing)
sum_amount    = billing["amount"].sum()

expected_rows   = 5744
expected_amount = 692003.7815

status = "✅ PASS" if row_count == expected_rows else "❌ FAIL"
print(f"{status}  row_count: got {row_count}, expected {expected_rows}")

diff_amount = abs(sum_amount - expected_amount)
status = "✅ PASS" if diff_amount < 0.01 else "❌ FAIL"
print(f"{status}  sum amount: got {sum_amount:.4f}, expected {expected_amount} (diff={diff_amount:.6f})")

# Check all rows have currency = EUR
all_eur = (billing["currency"] == "EUR").all()
status = "✅ PASS" if all_eur else "❌ FAIL"
print(f"{status}  all currency = EUR: {all_eur}")