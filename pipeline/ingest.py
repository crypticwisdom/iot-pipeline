import json
import glob
import os
import pandas as pd


def find_ndjson_files(data_dir: str) -> list[str]:
    """
    Find all NDJSON files in data_dir/raw/readings/
    Returns a sorted list of file paths.
    Sorting is important — it makes our dedup rule deterministic.
    """
    pattern = os.path.join(data_dir, "raw", "readings", "*.ndjson")
    files = sorted(glob.glob(pattern))
    return files


def read_all_batches(files: list[str], data_dir: str) -> pd.DataFrame:
    """
    Read every line from every NDJSON file.
    Each line is one batch. We track source_file and line_number
    so we can apply the dedup rule correctly.
    
    Returns a DataFrame where each row is one BATCH (not one reading yet).
    """
    rows = []  # we'll collect all batches here

    for file_path in files:
        # Convert full path to relative path like "raw/readings/2026-04-01T00.ndjson"
        # Stable relative path: used as the deterministic dedup tie-breaker
        source_file = os.path.relpath(file_path, data_dir).replace("\\", "/")

        with open(file_path, "r") as f:
            for line_number, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue  # skip empty lines

                batch = json.loads(line)  # parse the JSON

                rows.append({
                    "batch_id":    batch["batch_id"],
                    "device_id":   batch["device_id"],
                    "site_id":     batch["site_id"],
                    "device_type": batch["device_type"],
                    "ingested_at": batch["ingested_at"],
                    "readings":    batch["readings"],  # still a list for now
                    "source_file": source_file,
                    "line_number": line_number,
                })

    return pd.DataFrame(rows)


def deduplicate_batches(batches_df: pd.DataFrame) -> pd.DataFrame:
    """
    Keep only one occurrence of each batch_id.
    Rule: keep the one with the smallest (source_file, line_number).
    Since files are already sorted alphabetically, sorting by
    (source_file, line_number) and keeping the first is correct.
    """
    # Sort by source_file first, then line_number
    # This puts the "smallest" occurrence first for each batch_id
    batches_df = batches_df.sort_values(
        by=["source_file", "line_number"],
        ascending=[True, True]
    )

    # drop_duplicates keeps the FIRST occurrence of each batch_id
    # Since we sorted above, first = smallest (source_file, line_number)
    deduped = batches_df.drop_duplicates(
        subset=["batch_id"],
        keep="first"
    )

    return deduped.reset_index(drop=True)


def flatten_readings(deduped_batches: pd.DataFrame) -> pd.DataFrame:
    """
    Each batch has a 'readings' column containing a list of readings.
    We need to 'explode' that — turn each reading into its own row.
    
    Also handles:
    - Empty batches (readings = []) → contribute 0 rows
    - Optional temperature field → null when missing
    """
    rows = []

    for _, batch in deduped_batches.iterrows():
        for reading in batch["readings"]:
            rows.append({
                "batch_id":    batch["batch_id"],
                "device_id":   batch["device_id"],
                "site_id":     batch["site_id"],
                "device_type": batch["device_type"],
                "ingested_at": batch["ingested_at"],
                "source_file": batch["source_file"],
                "ts":          reading["ts"],
                "value":       float(reading["value"]),
                "rate":        float(reading["rate"]),
                "state":       reading["state"],
                # temperature is optional — use .get() which returns None if missing
                "temperature": reading.get("temperature", None),
            })

    if not rows:
        # edge case: all batches were empty
        return pd.DataFrame(columns=[
            "batch_id","device_id","site_id","device_type",
            "ingested_at","source_file","ts","value",
            "rate","state","temperature"
        ])

    df = pd.DataFrame(rows)

    # Convert timestamp strings to actual datetime objects
    # utc=True tells pandas these are UTC timestamps
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df["ingested_at"] = pd.to_datetime(df["ingested_at"], utc=True)

    return df


def drop_pre_commissioning(
    readings_df: pd.DataFrame,
    devices_df: pd.DataFrame
) -> tuple[pd.DataFrame, int]:
    """
    Remove readings where ts < commissioned_at for that device.
    Returns the filtered DataFrame AND the count of dropped readings.
    """
    # Merge devices info into readings so we have commissioned_at per row
    # how="left" means keep all readings, just add device info alongside
    merged = readings_df.merge(
        devices_df[["device_id", "commissioned_at"]],
        on="device_id",
        how="left"
    )

    # Convert commissioned_at to datetime
    merged["commissioned_at"] = pd.to_datetime(
        merged["commissioned_at"], utc=True
    )

    # Find rows where reading happened BEFORE device was commissioned
    pre_commission_mask = merged["ts"] < merged["commissioned_at"]
    dropped_count = pre_commission_mask.sum()

    # Keep only valid readings (where ts >= commissioned_at)
    valid = merged[~pre_commission_mask].copy()

    # Drop the commissioned_at column — we don't need it in the output
    valid = valid.drop(columns=["commissioned_at"])

    return valid, int(dropped_count)



def load_devices(data_dir: str) -> pd.DataFrame:
    """Load devices.csv"""
    path = os.path.join(data_dir, "devices.csv")
    return pd.read_csv(path)


def run_ingestion(data_dir: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """
    Master function that runs all ingestion steps in order.
    Returns:
        - readings_curated: the final clean readings DataFrame
        - deduped_batches: needed later for DQ summary counts
        - summary_counts: dictionary of counts for dq_summary.json
    """
    # Step 1: Find all files
    files = find_ndjson_files(data_dir)
    files_read = len(files)

    # Step 2: Read all batches
    print(f"Reading {files_read} files...")
    all_batches = read_all_batches(files, data_dir)
    batches_total = len(all_batches)

    # Step 3: Deduplicate
    deduped = deduplicate_batches(all_batches)
    batches_unique = len(deduped)
    batches_duplicate_discarded = batches_total - batches_unique

    # Step 4: Count empty batches (after dedup)
    empty_batches = int((deduped["readings"].apply(len) == 0).sum())

    # Step 5: Flatten readings
    readings_df = flatten_readings(deduped)
    readings_total = len(readings_df)

    # Step 6: Load devices and drop pre-commissioning readings
    devices_df = load_devices(data_dir)
    readings_curated, pre_commissioning_dropped = drop_pre_commissioning(
        readings_df, devices_df
    )
    readings_kept = len(readings_curated)

    # Step 7: Apply canonical sort order
    readings_curated = readings_curated.sort_values(
        by=["device_id", "ts", "batch_id"]
    ).reset_index(drop=True)

    print(f"  batches_total:                {batches_total}")
    print(f"  batches_unique:               {batches_unique}")
    print(f"  batches_duplicate_discarded:  {batches_duplicate_discarded}")
    print(f"  empty_batches:                {empty_batches}")
    print(f"  readings_total:               {readings_total}")
    print(f"  pre_commissioning_dropped:    {pre_commissioning_dropped}")
    print(f"  readings_kept:                {readings_kept}")

    summary_counts = {
        "files_read":                   files_read,
        "batches_total":                batches_total,
        "batches_unique":               batches_unique,
        "batches_duplicate_discarded":  batches_duplicate_discarded,
        "empty_batches":                empty_batches,
        "readings_total":               readings_total,
        "pre_commissioning_dropped":    pre_commissioning_dropped,
        "readings_kept":                readings_kept,
    }

    return readings_curated, deduped, summary_counts


