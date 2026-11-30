# IoT Telemetry Pipeline

[![CI](https://github.com/crypticwisdom/iot-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/crypticwisdom/iot-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-3.0-150458?logo=pandas&logoColor=white)
![Parquet](https://img.shields.io/badge/output-Parquet-50ABF1)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)

A batch data pipeline that turns **30 days of raw IoT telemetry** (720 NDJSON files, 12 devices, 321k readings) into curated, deduplicated readings, data quality anomalies, hourly aggregates and **billable usage**.

It deals with the problems real device data has: **duplicate batches, late and out-of-order readings, readings from before a device was commissioned, sensor faults, statistical spikes and devices that go silent.** Every output number matches the dataset's published ground truth exactly, and CI checks this on every push.

<p align="center">
  <img src="docs/pipeline-output.png" alt="Delivered units per day by device type, and anomaly counts per rule" width="100%"/>
</p>

---

## ⚡ Run it in one command

**With Docker (nothing else to install):**

```bash
git clone https://github.com/crypticwisdom/iot-pipeline.git && cd iot-pipeline
docker build -t iot-pipeline . && docker run --rm -v "$PWD/out:/app/out" iot-pipeline
```

**With Python 3.11+:**

```bash
make setup && source venv/bin/activate
make run      # full pipeline → ./out
make test     # unit tests
```

<details>
<summary>Without Make</summary>

```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m pipeline run --data-dir ./pipeline/data --out-dir ./out
pytest tests/ -v
```
</details>

A full run takes about 1.5 minutes on a laptop-class CPU.

<p align="center">
  <img src="docs/pipeline-run.png" alt="Terminal output of a full pipeline run" width="49%"/>
  <img src="docs/tests.png" alt="Terminal output of the unit tests" width="49%"/>
</p>

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph IN["Raw input (pipeline/data)"]
        R[("720 hourly NDJSON files<br/>17,247 batches")]
        D[(devices.csv)]
        RC[(rate_card.csv)]
    end

    subgraph P["Pipeline (python -m pipeline run)"]
        I["1 · ingest.py<br/>sort files → dedupe batches<br/>→ flatten → drop pre-commissioning"]
        Q["2 · quality.py<br/>R1 range · R2 fault<br/>R3 5σ spike · R4 silence"]
        A["3 · aggregate.py<br/>event-time hourly buckets<br/>trapezoidal integration"]
        B["4 · billing.py<br/>site × hour × type<br/>× unit price"]
    end

    subgraph OUT["Outputs (./out, Parquet)"]
        O1[(readings_curated<br/>321,099 rows)]
        O2[(dq_anomalies<br/>801 rows)]
        O3[(hourly_aggregates<br/>8,368 rows)]
        O4[(hourly_billing<br/>5,744 rows)]
        S[/dq_summary.json/]
    end

    R --> I
    D --> I
    D --> Q
    I --> O1
    I --> Q --> O2
    I --> A --> O3
    A --> B --> O4
    RC --> B
    I & Q --> S
```

| Stage | Module | What it does |
|---|---|---|
| **Ingest** | `pipeline/ingest.py` | Reads all 720 NDJSON files in sorted order and deduplicates batches, keeping the occurrence with the smallest `(source_file, line_number)`. It then flattens the readings out of each batch and drops readings timestamped before the device's `commissioned_at`. |
| **Quality** | `pipeline/quality.py` | **R1** flags values outside `[0, 1000]` (error). **R2** flags the `FAULT` state (warning). **R3** flags readings more than 5σ from the mean of the previous 30 readings on the same device (warning). **R4** flags silent hours on devices that report at least every 5 minutes (error). |
| **Aggregate** | `pipeline/aggregate.py` | Groups readings into UTC hours by **event time** and computes min, avg, max and count. Delivered units come from **trapezoidal integration** of rate over time, and active seconds from the state of each reading's leading segment. |
| **Billing** | `pipeline/billing.py` | Sums delivered units by `(site, hour, device_type)` and multiplies by the rate card's unit price (EUR). |
| **CLI** | `pipeline/cli.py` | Connects the stages, writes Parquet outputs and prints `dq_summary.json`. |

---

## 📦 Outputs

| File | Rows | Description |
|---|---:|---|
| `readings_curated.parquet` | 321,099 | Deduplicated, cleaned readings |
| `dq_anomalies.parquet` | 801 | Anomalies across 4 rules |
| `hourly_aggregates.parquet` | 8,368 | Hourly summary per device |
| `hourly_billing.parquet` | 5,744 | Hourly billing per site and device type |
| `dq_summary.json` | — | Run summary (also printed to stdout) |

<details>
<summary><b>dq_summary.json</b>, which matches the ground truth in <code>pipeline/data/README.md</code></summary>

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
  "anomalies_by_rule": { "R1": 198, "R2": 148, "R3": 375, "R4": 80 },
  "anomalies_by_severity": { "error": 278, "warning": 523 }
}
```
</details>

---

## 🧠 Design choices

**Event time, not arrival time.** All bucketing uses the reading's own `ts`, never `ingested_at`. A reading taken at 10:00 that arrives at 14:00 lands in the 10:00 bucket, so late and out-of-order data needs no special handling.

**Deterministic deduplication.** Files are sorted before reading, and duplicates are resolved by the smallest `(source_file, line_number)`. The rule doesn't depend on processing order or wall-clock time, so the same input always picks the same winning batch.

**Idempotent by design.** Every output table gets an explicit canonical sort and is overwritten, never appended to. Running twice produces identical files.

**Parquet for storage.** It is columnar, compressed and keeps types exact (timestamps stay timestamps). It needs no database engine and can be read by pandas, Spark, DuckDB or any warehouse loader. DuckDB and SQLite were considered, but plain Parquet keeps the output portable.

**A wide schema for `readings_curated`.** It has one row per reading with all fields as columns. Trapezoidal integration needs `rate` and `state` on the same row, and a long or melted layout would force a pivot before every query.

**Trapezoidal integration for billing.** Devices report a *rate*, not a running total. Integrating rate over the real time gaps between readings bills correctly even when readings are irregular or missing. Summing raw samples would not.

---

## ⚖️ Trade-offs

| Decision | Benefit | Cost |
|---|---|---|
| Single-process **pandas** | Simple, easy to test, exact numbers, no cluster needed | Bounded by one machine's memory |
| **Python loop for R3** (rolling 30-reading z-score per device) | Easy to check against the spec, exact boundary behaviour | Slowest stage. Fine for 321k rows, not for 100M |
| **R4 checks every hour per device** | Straightforward, exact | O(devices × hours) |
| **Full recompute** each run | Always consistent, no state to manage | Repeats work that an incremental run would skip |
| Anomalies **flagged, not removed** from aggregates | Keeps billing faithful to what devices reported (spec §4.3) | Downstream users must join `dq_anomalies` if they want clean figures |

---

## 📈 How it would scale

| Volume | Change |
|---|---|
| **~10× (millions of rows)** | Vectorise R3 with a grouped `rolling(30)` and `shift(1)`. Vectorise R4 with a device × hour calendar join. Both remove the Python loops, the main bottleneck. |
| **~100×, one machine** | Replace pandas with **Polars** or **DuckDB** (same logic, multithreaded, out-of-core). Add an `--incremental` flag that only processes new hourly files and keeps a dedup index of seen `batch_id`s. |
| **Distributed batch** | Port the stages to **PySpark**: partition by `device_id`, use window functions for R3, and use Delta Lake or Iceberg `MERGE` for idempotent upserts. Orchestrate hourly with **Airflow**. |
| **Real time** | Ingest batches into **Kafka** keyed by `device_id`. Run R1–R3 in **Flink** with keyed state and event-time windows, using watermarks for late data. Use processing-time timers for R4 silence detection, and write hourly aggregates to the lakehouse. |

Other next steps: schema validation on input files, structured JSON logs at each stage boundary, and data quality metrics exported to monitoring.

---

## 🗂️ Project structure

```
iot-pipeline/
├── pipeline/
│   ├── cli.py          # entry point: python -m pipeline run
│   ├── ingest.py       # read, dedupe, flatten, commissioning filter
│   ├── quality.py      # anomaly rules R1–R4
│   ├── aggregate.py    # hourly aggregates + trapezoidal integration
│   ├── billing.py      # hourly billing from the rate card
│   └── data/           # fixture: raw NDJSON, devices, rate card, ground truth
├── tests/              # dedup, trapezoid and R1 unit tests
├── Dockerfile          # one-command reproducible run
├── Makefile            # setup / run / test / clean
└── .github/workflows/  # CI: tests + full run + ground-truth check
```

---

## 🤖 AI tools used

This project was built with guidance from Claude (Anthropic). Claude explained concepts (trapezoidal integration, rolling z-score, event-time bucketing), walked through each module step by step and generated code. That code was reviewed, understood and checked against the ground-truth numbers at every stage. Bugs found along the way (a timezone mismatch in sorting, misplaced code in `aggregate.py`, a missing `__main__.py`) were debugged together.

---

<sub>Built by <a href="https://github.com/crypticwisdom">Wisdom Nwachukwu Ndubuisi</a> · Senior Data Engineer</sub>
