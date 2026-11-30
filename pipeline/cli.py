# from __future__ import annotations

# import sys
# from pathlib import Path

# # Allow running this file directly (e.g., `python pipeline/test_run.py`) by
# # ensuring the package root (the directory containing `pipeline/`) is on sys.path.
# _pkg_root = Path(__file__).resolve().parents[1]
# if str(_pkg_root) not in sys.path:
#     sys.path.insert(0, str(_pkg_root))



import argparse
import json
import os
import time
import pandas as pd

from pipeline.ingest    import run_ingestion, load_devices
from pipeline.quality   import run_quality_checks
from pipeline.aggregate import compute_hourly_aggregates
from pipeline.billing   import compute_hourly_billing


def save_parquet(df: pd.DataFrame, out_dir: str, filename: str) -> None:
    """
    Save a DataFrame as a Parquet file in out_dir.
    Parquet is a compressed, efficient file format — much smaller than CSV
    and faster to read back. pyarrow handles the actual writing.
    """
    path = os.path.join(out_dir, filename)
    df.to_parquet(path, index=False)
    print(f"  Saved {filename} ({len(df)} rows)")


def run_pipeline(data_dir: str, out_dir: str) -> None:
    """
    Master function — runs all pipeline stages in order.
    This is what gets called when you run:
        python -m pipeline run --data-dir ./data --out-dir ./out
    """
    # Record start time so we can report duration_seconds at the end
    start_time = time.time()

    # Create out_dir if it doesn't exist
    # exist_ok=True means don't crash if it already exists
    os.makedirs(out_dir, exist_ok=True)

    # ----------------------------------------------------------------
    # Stage 1: Ingestion
    # ----------------------------------------------------------------
    readings_curated, deduped_batches, summary_counts = run_ingestion(
        data_dir
    )

    # ----------------------------------------------------------------
    # Stage 2: Data Quality
    # ----------------------------------------------------------------
    devices_df = load_devices(data_dir)
    dq_anomalies = run_quality_checks(readings_curated, devices_df)

    # Count anomalies by rule and severity for the summary
    anomalies_by_rule = {
        "R1": int((dq_anomalies["rule_id"] == "R1").sum()),
        "R2": int((dq_anomalies["rule_id"] == "R2").sum()),
        "R3": int((dq_anomalies["rule_id"] == "R3").sum()),
        "R4": int((dq_anomalies["rule_id"] == "R4").sum()),
    }
    anomalies_by_severity = {
        "error":   int((dq_anomalies["severity"] == "error").sum()),
        "warning": int((dq_anomalies["severity"] == "warning").sum()),
    }

    # ----------------------------------------------------------------
    # Stage 3: Hourly Aggregates
    # ----------------------------------------------------------------
    hourly_aggregates = compute_hourly_aggregates(readings_curated)

    # ----------------------------------------------------------------
    # Stage 4: Billing
    # ----------------------------------------------------------------
    rate_card_df = pd.read_csv(os.path.join(data_dir, "rate_card.csv"))
    hourly_billing = compute_hourly_billing(hourly_aggregates, rate_card_df)

    # ----------------------------------------------------------------
    # Stage 5: Save all outputs to out_dir
    # ----------------------------------------------------------------
    print("\nSaving output files...")
    save_parquet(readings_curated, out_dir, "readings_curated.parquet")
    save_parquet(dq_anomalies,     out_dir, "dq_anomalies.parquet")
    save_parquet(hourly_aggregates, out_dir, "hourly_aggregates.parquet")
    save_parquet(hourly_billing,   out_dir, "hourly_billing.parquet")

    # ----------------------------------------------------------------
    # Stage 6: Build and save dq_summary.json
    # ----------------------------------------------------------------
    duration_seconds = round(time.time() - start_time, 3)

    dq_summary = {
        # Ingestion counts
        "files_read":                  summary_counts["files_read"],
        "batches_total":               summary_counts["batches_total"],
        "batches_unique":              summary_counts["batches_unique"],
        "batches_duplicate_discarded": summary_counts["batches_duplicate_discarded"],
        "empty_batches":               summary_counts["empty_batches"],
        "readings_total":              summary_counts["readings_total"],
        "pre_commissioning_dropped":   summary_counts["pre_commissioning_dropped"],
        "readings_kept":               summary_counts["readings_kept"],
        # Anomaly counts
        "anomalies_by_rule":           anomalies_by_rule,
        "anomalies_by_severity":       anomalies_by_severity,
        # Wall clock duration
        "duration_seconds":            duration_seconds,
    }

    # Save to file
    summary_path = os.path.join(out_dir, "dq_summary.json")
    with open(summary_path, "w") as f:
        # indent=2 makes it human-readable with nice formatting
        json.dump(dq_summary, f, indent=2)

    # Also print to stdout so the run summary shows up in logs / CI
    print("\n--- dq_summary.json ---")
    print(json.dumps(dq_summary, indent=2))
    print(f"\nSaved dq_summary.json")
    print(f"\nPipeline completed in {duration_seconds}s")


def main():
    """
    Parses command line arguments and runs the pipeline.
    This is what allows you to run:
        python -m pipeline run --data-dir ./data --out-dir ./out
    """
    # argparse handles command line arguments
    # Think of it like reading inputs the user types after the command
    parser = argparse.ArgumentParser(
        description="IoT telemetry pipeline"
    )
    subparsers = parser.add_subparsers(dest="command")

    # Define the "run" subcommand
    run_parser = subparsers.add_parser(
        "run",
        help="Run the full pipeline"
    )
    run_parser.add_argument(
        "--data-dir",
        required=True,
        help="Path to the data directory (contains raw/, devices.csv, rate_card.csv)"
    )
    run_parser.add_argument(
        "--out-dir",
        required=True,
        help="Path to write output files to"
    )

    args = parser.parse_args()

    if args.command == "run":
        run_pipeline(args.data_dir, args.out_dir)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()