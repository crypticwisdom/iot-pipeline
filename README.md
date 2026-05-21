# IoT Telemetry Pipeline

A batch data pipeline that processes 30 days of synthetic IoT sensor data
across 12 devices. Handles duplicate batches, late-arriving and out-of-order
readings, statistical anomaly detection, trapezoidal integration for billing,
and device silence monitoring.


## How to Run

### Setup
```bash
git clone https://github.com/crypticwisdom/iot-pipeline.git
cd iot-pipeline
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Run the full pipeline
```bash
python -m pipeline run --data-dir ./data --out-dir ./out
```

Or using Make:
```bash
make run
```

### Run tests
```bash
pytest tests/ -v
```

Or using Make:
```bash
make test
```

### Setup using Make (alternative to manual setup above)
```bash
make setup
```


## Output Files

After a successful run, `./out/` contains:

| File | Description |
|---|---|
| `readings_curated.parquet` | 321,099 deduplicated, cleaned readings |
| `dq_anomalies.parquet` | 801 detected anomalies across 4 rules |
| `hourly_aggregates.parquet` | 8,368 hourly summaries per device |
| `hourly_billing.parquet` | 5,744 hourly billing rows per site/type |
| `dq_summary.json` | Pipeline run summary (also printed to stdout) |

## Sample Output (dq_summary.json)

```json
{
  "files_read": 720,
  "batches_total": 17247,
  "batches_unique": 16119,
  "batches_duplicate_discarded": 1128,
  "empty_batches": 40,
  "readings_total": 321115,
  "pre_commissioning_dropped": 16,
  "readings_kept": 321099,
  "anomalies_by_rule": {
    "R1": 198,
    "R2": 148,
    "R3": 375,
    "R4": 80
  },
  "anomalies_by_severity": {
    "error": 278,
    "warning": 523
  },
  "duration_seconds": 87.125
}
```

## Architecture

The pipeline is split into five stages, each in its own module:

**`pipeline/ingest.py`** — Finds all 720 NDJSON files, reads every batch line
by line, deduplicates by keeping the occurrence with the smallest
(source_file, line_number), flattens readings out of each batch, and drops
readings timestamped before their device's commission date.

**`pipeline/quality.py`** — Runs four anomaly detection rules against the
curated readings: R1 flags values outside [0, 1000]; R2 flags FAULT states;
R3 uses a rolling 30-reading window per device to detect statistical spikes
beyond 5 standard deviations; R4 detects silent hours for frequently-reporting
devices.

**`pipeline/aggregate.py`** — Buckets readings into UTC hours by event
timestamp, computes min/avg/max/count per device-hour, calculates delivered
units via trapezoidal integration of rate over time, and sums active seconds
using the state of each reading's leading segment.

**`pipeline/billing.py`** — Groups hourly aggregates by (site, hour,
device_type), sums delivered units, and multiplies by the unit price from the
rate card to produce the billing table.

**`pipeline/cli.py`** — Entry point. Wires all stages together, saves output
files as Parquet, and emits dq_summary.json to both disk and stdout.

## Storage Choice — Parquet

All four output tables are written as individual Parquet files. Parquet is a
columnar binary format that is significantly smaller than CSV and faster to
read back into pandas or any other data tool. It preserves data types exactly
(timestamps stay timestamps, floats stay floats) without any parsing
ambiguity. DuckDB and SQLite were considered but Parquet was chosen because
it requires no database engine to read, works natively with pandas, and keeps
the output self-contained and portable.

## Schema Choice — Wide Table for readings_curated

`readings_curated` uses a wide schema: one row per reading with all fields
as columns. The alternative (long/melted schema with a metric_name and
metric_value column) would require pivoting for every downstream query and
would complicate the trapezoidal integration which needs rate and state on
the same row. Wide is the natural fit here.

## Idempotency and Determinism

Running the pipeline twice on the same input produces identical output
because:

1. **Deduplication** is based on (source_file, line_number) — not ingestion
   time or processing order. The same file always produces the same winner.
2. **Files are sorted** alphabetically before processing, so line numbers are
   stable across runs.
3. **All sort orders are explicit** — every output table has a defined
   canonical sort applied before saving.
4. **Output files are overwritten**, never appended to.

## Late and Out-of-Order Data

All bucketing and aggregation uses the reading's `ts` field (event time),
never `ingested_at` (server receipt time). A reading that happened at 10:00
but arrived at 14:00 correctly lands in the 10:00 hour bucket. This means
late arrivals and out-of-order batches are handled automatically — the
pipeline simply trusts the timestamp on the reading itself.

## Trade-offs (5–7 Hour Budget)

**What was built:** Full correctness on all four pipeline stages, all four
anomaly rules, exact match on every ground-truth number, idempotent
deduplication, and a test suite covering the three required cases.

**What was simplified:** The R3 rolling window uses a Python loop over
device groups rather than a vectorised rolling window. For 321k readings
across 12 devices this is fast enough (~87 seconds total), but at larger
scale this would be replaced with a proper vectorised implementation using
`pandas.DataFrame.rolling` grouped by device.

**What would come next with more time:**
- Vectorise R3 for faster execution at scale
- Add structured JSON logging at each stage boundary
- Add R4 silence detection optimisation (currently loops over every hour)
- Add a `--incremental` flag for processing only new files
- Add schema validation on input files
- Containerise with Docker for reproducible execution

## AI Tools Used

This project was built with guidance from Claude (Anthropic). Claude explained
concepts (trapezoidal integration, rolling z-score, event-time bucketing),
walked through each module step by step with explanations, and generated code
that was reviewed, understood, and verified at each stage against ground-truth
numbers. Every number was independently verified by running the pipeline
against the fixture and checking against data/README.md. Bugs encountered
(timezone mismatch in sort, misplaced code in aggregate.py, missing
__main__.py) were debugged collaboratively. The understanding of what each
function does and why was built incrementally throughout the process.