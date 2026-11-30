# Dataset and reference totals

A synthetic telemetry dataset: 30 days (April 2026) of hourly NDJSON batches
from 12 devices across 3 sites, generated from a fixed seed so every run
is reproducible. It deliberately includes real-world problems: duplicate
batches, empty batches, late and out-of-order readings, readings from before a
device was commissioned, out-of-range values, fault states, spikes and silent
devices.

| File | Contents |
| --- | --- |
| `raw/readings/*.ndjson` | 720 hourly files, one JSON batch per line |
| `devices.csv` | device → site, type, expected reporting interval, commission date |
| `rate_card.csv` | unit price per device type (EUR) |

The tables below are the **reference totals** for this dataset. They act as a
regression baseline: CI runs the full pipeline and fails if the results drift.

## Pipeline summary (`dq_summary.json`)

| Key | Reference value |
| --- | --- |
| `files_read` | 720 |
| `batches_total` | 17247 |
| `batches_unique` | 16119 |
| `batches_duplicate_discarded` | 1128 |
| `empty_batches` | 40 |
| `readings_total` | 321115 |
| `pre_commissioning_dropped` | 16 |
| `readings_kept` | 321099 |

## Anomalies

| Rule | Count |
| --- | --- |
| R1 — value_out_of_range | 198 |
| R2 — fault_state | 148 |
| R3 — value_spike | 375 |
| R4 — device_silence | 80 |

| Severity | Count |
| --- | --- |
| error | 278 |
| warning | 523 |

## Hourly aggregates (`hourly_aggregates`)

| Metric | Reference value |
| --- | --- |
| Row count | 8368 |
| Sum of `delivered_units` across all rows | 1431672.4692 |
| Sum of `active_seconds` across all rows | 25175114 |

## Hourly billing (`hourly_billing`)

| Metric | Reference value |
| --- | --- |
| Row count | 5744 |
| Sum of `amount` across all rows | 692003.7815 |

All rows have `currency = EUR`.

## Notes on tolerances

- **Row counts and most anomaly counts are exact** and stay identical across
  runs (`duration_seconds` naturally varies).
- **R3 (375)** applies the rule strictly to every reading at position ≥ 30 in
  a device's timeline. That includes injected spikes and natural large
  deviations right after R1 outliers (the prior-30 window briefly inflates
  `µ`/`σ`). A few detections sit within 0.01 of the 5σ boundary, so a
  different numeric engine may land in **373–377**.
- **`anomalies_by_severity.warning`** (= R2 + R3) inherits that tolerance
  (**521–525**). `error` (= R1 + R4 = 278) is exact.
- **Floating-point sums** (`delivered_units`, `amount`) can differ in the last
  decimal places depending on the order of additions inside the engine.
- **`active_seconds`** is a sum of per-hour rounded integers built from float
  sums, so a different engine may differ by up to ±10.
- Anomalous readings are **flagged, not removed**: they are still included in
  the hourly aggregates and billing, which reflect what devices reported.
