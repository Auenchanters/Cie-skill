"""Regression tests for AI data catalog (tools/catalog.py) and retrieval benchmark saturation."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog as cat_mod
import benchmark_retrieval as bench


def test_catalog_verify_and_index_size():
    """CATALOG.json and INDEX.md must exist, have 0 stale paths, 100% freeze integrity, and compact INDEX.md."""
    assert (ROOT / "data" / "CATALOG.json").exists()
    assert (ROOT / "data" / "INDEX.md").exists()
    assert (ROOT / "data" / "INDEX.md").stat().st_size <= 15_000
    assert cat_mod.verify_catalog() == 0


def test_retrieval_benchmark_saturation_gates():
    """Enforce realistic saturation gates so future edits never silently degrade AI retrieval."""
    s = bench.run_benchmark("after")
    baseline = json.loads((ROOT / "docs/benchmark_after.json").read_text(encoding="utf-8"))
    counts = {r["id"]: r["expected_n"] for r in s["per_query"]}
    for row in baseline["per_query"]:
        assert counts[row["id"]] >= row["expected_n"], f"Missing fixture for {row['id']}"
    assert s["perfect_queries"] == s["queries"] >= 24
    assert s["p95_latency_ms"] <= 1.0, f"P95 latency too high: {s['p95_latency_ms']} ms"
    h = s["hygiene"]
    assert h["H4_freeze_integrity_pct"] == 100.0
    assert h["H5_canonical_history_pct"] == 100.0
    assert h["overall_hygiene_pct"] == 100.0
