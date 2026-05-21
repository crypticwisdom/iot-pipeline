import pandas as pd
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pipeline.ingest import deduplicate_batches


def test_dedup_keeps_smallest_source_file_and_line():
    """
    Given a DataFrame with two occurrences of the same batch_id,
    deduplicate_batches should keep the one with the smallest
    (source_file, line_number) and discard the other.
    
    We create 3 batches:
    - batch-AAA appears in file_a.ndjson line 1  ← should be KEPT (smaller file)
    - batch-AAA appears in file_b.ndjson line 1  ← should be DISCARDED
    - batch-BBB appears in file_a.ndjson line 2  ← should be KEPT (unique)
    """
    fake_batches = pd.DataFrame([
        {
            "batch_id":    "batch-AAA",
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ingested_at": "2026-04-01T00:10:00Z",
            "readings":    [],
            "source_file": "raw/readings/file_a.ndjson",
            "line_number": 1,
        },
        {
            "batch_id":    "batch-BBB",
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ingested_at": "2026-04-01T00:11:00Z",
            "readings":    [],
            "source_file": "raw/readings/file_a.ndjson",
            "line_number": 2,
        },
        {
            "batch_id":    "batch-AAA",       # duplicate of first row
            "device_id":   "dev-001",
            "site_id":     "site-01",
            "device_type": "type_a",
            "ingested_at": "2026-04-01T00:20:00Z",  # different ingested_at
            "readings":    [],
            "source_file": "raw/readings/file_b.ndjson",  # later file
            "line_number": 1,
        },
    ])

    result = deduplicate_batches(fake_batches)

    # Should have exactly 2 rows (batch-AAA and batch-BBB, duplicate removed)
    assert len(result) == 2, f"Expected 2 rows, got {len(result)}"

    # batch-AAA should be kept from file_a.ndjson (smaller source_file)
    batch_aaa = result[result["batch_id"] == "batch-AAA"]
    assert len(batch_aaa) == 1, "batch-AAA should appear exactly once"
    assert batch_aaa.iloc[0]["source_file"] == "raw/readings/file_a.ndjson", "Should keep occurrence from file_a, not file_b"

    # batch-BBB should still be there untouched
    assert "batch-BBB" in result["batch_id"].values, "batch-BBB should not have been removed"

    print("✅ test_dedup_keeps_smallest_source_file_and_line passed")