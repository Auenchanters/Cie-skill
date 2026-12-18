#!/usr/bin/env python3
"""Realistic AI-Retrieval & Data-Health Benchmark for Exam Paper Prediction workspace.

Measures BEFORE (naive filesystem walk/keyword search) vs AFTER (indexed AI catalog + query engine)
across 24 realistic agent queries and 6 structural hygiene checks.

Run:
    python tools/benchmark_retrieval.py --mode before
    python tools/benchmark_retrieval.py --mode after
    python tools/benchmark_retrieval.py --mode after --out work/retrieval_benchmark.json
"""
import argparse
import hashlib
import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path

import catalog as cat_mod

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CATALOG_PATH = DATA / "CATALOG.json"
INDEX_MD_PATH = DATA / "INDEX.md"

DISPOSABLE_DIRS = {"edgeprof", "__pycache__", ".pytest_cache"}
CACHE_DIRS = {".hyperframes", ".waveform-cache", "frames", "chunks", "align"}


def _norm(p: str) -> str:
    return p.replace("\\", "/").lstrip("./")


def build_ground_truth():
    """24 realistic AI-agent retrieval queries with exact ground-truth file sets.
    Ground truth is computed deterministically from actual files on disk (excluding disposable junk)."""
    def exists(rel):
        return (ROOT / rel).exists()

    def glob_real(base_rel, pattern=None, exts=None):
        base = ROOT / base_rel
        if not base.exists():
            return []
        out = []
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if d not in DISPOSABLE_DIRS and d not in CACHE_DIRS and not d.startswith("backup")]
            for fn in fns:
                if fn.endswith(".exe"):
                    continue
                rel = _norm(os.path.relpath(os.path.join(dp, fn), ROOT))
                if exts and os.path.splitext(fn)[1].lower() not in exts:
                    continue
                if pattern and not re.search(pattern, rel, re.I):
                    continue
                out.append(rel)
        return sorted(out)

    queries = [
        {
            "id": "Q01", "category": "engine",
            "prompt": "All canonical course history.jsonl files",
            "naive_keywords": ["history.jsonl"],
            "catalog_query": {"role": "history", "canonical": True},
            "expected": sorted(p for p in [
                "data/c/history.jsonl",
                "data/maths/history.jsonl",
                "data/mech/history.jsonl",
                "data/physics/history.jsonl",
            ] if exists(p)),
        },
        {
            "id": "Q02", "category": "engine",
            "prompt": "All 11 post-exam scorecards (scorecard.md) across all subjects",
            "naive_keywords": ["scorecard.md"],
            "catalog_query": {"role": "scorecard", "ext": ".md"},
            "expected": sorted(p for p in [
                "data/c/cie2-2026/scorecard.md",
                "data/c/reports/scorecard-CIE1-2026/scorecard.md",
                "data/kannada/cie2-2026/scorecard.md",
                "data/maths/cie2-2026/scorecard.md",
                "data/maths/quiz-2026/quiz_v2/scorecard.md",
                "data/maths/reports/scorecard-CIE1-2026/scorecard.md",
                "data/mech/cie2-2026/scorecard.md",
                "data/mech/reports/scorecard-CIE1-2026/scorecard.md",
                "data/physics/cie2-2026/scorecard.md",
                "data/physics/reports/scorecard-CIE1-2026/scorecard.md",
                "data/softskills/cie2-2026/scorecard.md",
            ] if exists(p)),
        },
        {
            "id": "Q03", "category": "engine",
            "prompt": "All frozen CIE-2 2026 primary rankings (ranking.csv) for Maths, Physics, C, Mech",
            "naive_keywords": ["cie2-2026", "ranking.csv"],
            "catalog_query": {"role": "ranking", "exam": "cie2-2026", "canonical": True},
            "expected": sorted(p for p in [
                "data/c/cie2-2026/CIE2-2026/ranking.csv",
                "data/maths/cie2-2026/CIE2-2026/ranking.csv",
                "data/mech/cie2-2026/CIE2-2026/ranking.csv",
                "data/physics/cie2-2026/CIE2-2026/ranking.csv",
            ] if exists(p)),
        },
        {
            "id": "Q04", "category": "engine",
            "prompt": "All active CIE-2 2026 ledgers across all 6 subjects (excluding backups/before-see)",
            "naive_keywords": ["cie2", "ledger.csv"],
            "catalog_query": {"role": "ledger", "exam": "cie2-2026", "canonical": True},
            "expected": sorted(p for p in [
                "data/c/cie2-2026/ledger.csv",
                "data/kannada/cie2-2026/ledger.csv",
                "data/maths/cie2-2026/ledger.csv",
                "data/mech/ledger.csv",
                "data/physics/cie2-2026/ledger.csv",
                "data/softskills/cie2-2026/ledger.csv",
            ] if exists(p)),
        },
        {
            "id": "Q05", "category": "engine",
            "prompt": "All SEE 2027 ledgers across Maths, Physics, C, Mech",
            "naive_keywords": ["see", "ledger.csv"],
            "catalog_query": {"role": "ledger", "exam": "see", "canonical": True},
            "expected": sorted(p for p in [
                "data/c/see/ledger.csv",
                "data/maths/see/ledger.csv",
                "data/mech/see/ledger.csv",
                "data/physics/see/ledger.csv",
            ] if exists(p)),
        },
        {
            "id": "Q06", "category": "deliverable",
            "prompt": "Canonical Maths Quiz 2026 deliverables (v1 & v2 PDFs, complete audio MP3/M4B, complete video MP4)",
            "naive_keywords": ["26MAC11_Maths_Quiz"],
            "catalog_query": {"subject": "maths", "exam": "quiz-2026", "role": "deliverable", "canonical": True},
            "expected": sorted(p for p in [
                "data/maths/quiz-2026/26MAC11_Maths_Quiz_1M_2M_QA.pdf",
                "data/maths/quiz-2026/26MAC11_Maths_Quiz_5x2M_ProblemSolving_QA.pdf",
                "data/maths/quiz-2026/audio/26MAC11_Maths_Quiz_1M_2M_Complete_Audio.mp3",
                "data/maths/quiz-2026/audio/26MAC11_Maths_Quiz_1M_2M_Complete_Audio.m4b",
                "data/maths/quiz-2026/video/26MAC11_Maths_Quiz_1M_2M_Complete_Video.mp4",
            ] if exists(p)),
        },
        {
            "id": "Q07", "category": "deliverable",
            "prompt": "Canonical C CIE-2 Final Sheet, Cheat Sheet, and Theory in C (no build/ copies, no _v1)",
            "naive_keywords": ["c/cie2-2026", ".pdf"],
            "catalog_query": {"subject": "c", "exam": "cie2-2026", "role": "deliverable", "canonical": True, "tags": ["study-sheet"]},
            "expected": sorted(p for p in [
                "data/c/cie2-2026/C_CIE2_Cheat_Sheet.pdf",
                "data/c/cie2-2026/C_CIE2_Final_Sheet.pdf",
                "data/c/cie2-2026/Theory_in_C.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q08", "category": "deliverable",
            "prompt": "Canonical C CIE-2 explainer videos (both Cheat Sheet explainer & Mocks/Fundamentals explainer)",
            "naive_keywords": ["26PSCCS14", ".mp4"],
            "catalog_query": {"subject": "c", "exam": "cie2-2026", "role": "deliverable", "ext": ".mp4", "canonical": True},
            "expected": sorted(p for p in [
                "data/c/cie2-2026/video/renders/26PSCCS14_C_CIE2_Explainer.mp4",
                "data/c/cie2-2026/video-mocks/renders/26PSCCS14_C_CIE2_Mocks_Fundamentals_Explainer.mp4",
            ] if exists(p)),
        },
        {
            "id": "Q09", "category": "deliverable",
            "prompt": "Canonical Mechanical CIE-2 Final Sheet and Cheat Sheet PDFs",
            "naive_keywords": ["Mech_CIE2", ".pdf"],
            "catalog_query": {"subject": "mech", "exam": "cie2-2026", "role": "deliverable", "canonical": True, "tags": ["study-sheet"]},
            "expected": sorted(p for p in [
                "data/mech/cie2-2026/Mech_CIE2_Final_Sheet.pdf",
                "data/mech/cie2-2026/Mech_CIE2_Cheat_Sheet.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q10", "category": "deliverable",
            "prompt": "Canonical Physics CIE-2 Final Sheet and Cheat Sheet PDFs",
            "naive_keywords": ["Physics_CIE2", ".pdf"],
            "catalog_query": {"subject": "physics", "exam": "cie2-2026", "role": "deliverable", "canonical": True, "tags": ["study-sheet"]},
            "expected": sorted(p for p in [
                "data/physics/cie2-2026/Physics_CIE2_Final_Sheet.pdf",
                "data/physics/cie2-2026/Physics_CIE2_Cheat_Sheet.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q11", "category": "deliverable",
            "prompt": "Canonical Kannada CIE-2 Final Sheet and Cheat Sheet PDFs",
            "naive_keywords": ["Kannada_CIE2", ".pdf"],
            "catalog_query": {"subject": "kannada", "exam": "cie2-2026", "role": "deliverable", "canonical": True, "tags": ["study-sheet"]},
            "expected": sorted(p for p in [
                "data/kannada/cie2-2026/Kannada_CIE2_Final_Sheet.pdf",
                "data/kannada/cie2-2026/Kannada_CIE2_Cheat_Sheet.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q12", "category": "deliverable",
            "prompt": "Canonical Soft Skills CIE-2 Final Sheet and Cheat Sheet PDFs",
            "naive_keywords": ["SoftSkills_CIE2", ".pdf"],
            "catalog_query": {"subject": "softskills", "exam": "cie2-2026", "role": "deliverable", "canonical": True, "tags": ["study-sheet"]},
            "expected": sorted(p for p in [
                "data/softskills/cie2-2026/SoftSkills_CIE2_Final_Sheet.pdf",
                "data/softskills/cie2-2026/SoftSkills_CIE2_Cheat_Sheet.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q13", "category": "source",
            "prompt": "All Maths source materials (data/maths/sources/*)",
            "naive_keywords": ["maths/sources"],
            "catalog_query": {"subject": "maths", "role": "source", "exam": "shared"},
            "expected": glob_real("data/maths/sources"),
        },
        {
            "id": "Q14", "category": "source",
            "prompt": "All Mechanical CIE-2 specific source materials (notes, assignments, slides)",
            "naive_keywords": ["mech/cie2-2026/sources"],
            "catalog_query": {"subject": "mech", "role": "source", "exam": "cie2-2026"},
            "expected": glob_real("data/mech/cie2-2026/sources"),
        },
        {
            "id": "Q15", "category": "semantic_opaque",
            "prompt": "Locate the Mechanical Metals vs Non-metals slide with the 'metals form anions' erratum (opaque image_1.jpg)",
            "naive_keywords": ["metals", "non-metals", "anions"],
            "catalog_query": {"text": "metals non-metals anions erratum"},
            "expected": [p for p in ["data/mech/cie2-2026/sources/image_1.jpg"] if exists(p)],
        },
        {
            "id": "Q16", "category": "source",
            "prompt": "All Physics source materials (data/physics/sources/*)",
            "naive_keywords": ["physics/sources"],
            "catalog_query": {"subject": "physics", "role": "source", "exam": "shared"},
            "expected": glob_real("data/physics/sources"),
        },
        {
            "id": "Q17", "category": "source",
            "prompt": "All C programming source materials (data/c/sources/*)",
            "naive_keywords": ["c/sources"],
            "catalog_query": {"subject": "c", "role": "source", "exam": "shared"},
            "expected": glob_real("data/c/sources"),
        },
        {
            "id": "Q18", "category": "source",
            "prompt": "All Kannada source materials (data/kannada/sources/*)",
            "naive_keywords": ["kannada/sources"],
            "catalog_query": {"subject": "kannada", "role": "source", "exam": "shared"},
            "expected": glob_real("data/kannada/sources"),
        },
        {
            "id": "Q19", "category": "source",
            "prompt": "All Design Thinking source PDFs (data/design-thinking/sources/*)",
            "naive_keywords": ["design-thinking"],
            "catalog_query": {"subject": "design-thinking", "role": "source"},
            "expected": glob_real("data/design-thinking/sources"),
        },
        {
            "id": "Q20", "category": "source",
            "prompt": "Semester 1 2026 official timetable image",
            "naive_keywords": ["timetable"],
            "catalog_query": {"text": "timetable sem1"},
            "expected": [p for p in ["data/sources/timetable-sem1-2026.jpg"] if exists(p)],
        },
        {
            "id": "Q21", "category": "verification",
            "prompt": "All SymPy / Python numerical verification scripts across subjects",
            "naive_keywords": ["verify_", ".py"],
            "catalog_query": {"role": "verification_script", "ext": ".py"},
            "expected": sorted(p for p in [
                "data/maths/quiz-2026/build/verify_math.py",
                "data/maths/quiz-2026/quiz_v2/verify_math_v2.py",
                "data/mech/cie2-2026/build/verify_ic_numericals.py",
                "data/physics/cie2-2026/build/verify_physics.py",
                "data/physics/qniverse-lab-2026/verify_qniverse.py",
            ] if exists(p)),
        },
        {
            "id": "Q22", "category": "engine",
            "prompt": "All frozen Maths Quiz 2026 rankings (FULL, 2M v1, V2)",
            "naive_keywords": ["quiz-2026", "ranking.csv"],
            "catalog_query": {"subject": "maths", "exam": "quiz-2026", "role": "ranking", "canonical": True},
            "expected": sorted(p for p in [
                "data/maths/quiz-2026/QUIZ-2026-FULL/ranking.csv",
                "data/maths/quiz-2026/slot2m/QUIZ-2026-2M/ranking.csv",
                "data/maths/quiz-2026/quiz_v2/QUIZ-2026-V2/ranking.csv",
            ] if exists(p)),
        },
        {
            "id": "Q23", "category": "archive",
            "prompt": "Find 25MAC11 Feb/Apr 2026 SEE papers in Old papers archive index",
            "naive_keywords": ["25MAC11"],
            "catalog_query": {"archive_code": "25MAC11"},
            "expected": sorted(p for p in [
                "data/maths/sources/see-archive/2026-02_25MAC11_SEE_0741.pdf",
                "data/maths/sources/see-archive/2026-04_25MAC11_MAKEUP_0740.pdf",
            ] if exists(p)),
        },
        {
            "id": "Q24", "category": "handoff",
            "prompt": "All subject-level handoff.md files inside data/",
            "naive_keywords": ["handoff.md"],
            "catalog_query": {"role": "handoff", "ext": ".md"},
            "expected": glob_real("data", pattern=r"/handoff\.md$"),
        },
    ]
    return queries


def naive_search(query, all_data_files):
    """BEFORE baseline: realistic naive AI filesystem search over data/ (no catalog, no noise filter)."""
    t0 = time.perf_counter()
    kws = [k.lower() for k in query["naive_keywords"]]
    hits = []
    scanned = 0
    bytes_scanned = 0
    for rel in all_data_files:
        scanned += 1
        bytes_scanned += len(rel) + 1
        low = rel.lower()
        if all(k in low for k in kws):
            hits.append(rel)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return sorted(hits), dt_ms, scanned, bytes_scanned


def catalog_search(query, catalog_data):
    """AFTER: indexed AI catalog query via tools/catalog.py logic."""
    t0 = time.perf_counter()
    hits, scanned, bytes_scanned = cat_mod.query_catalog(catalog_data, query["catalog_query"])
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return sorted(hits), dt_ms, scanned, bytes_scanned


def measure_hygiene():
    """6 structural & AI-readiness hygiene metrics (0-100 each)."""
    total_data_files = 0
    junk_files = 0
    freeze_files = []
    history_files = []
    opaque_files = []

    for dp, dns, fns in os.walk(DATA):
        rel_d = _norm(os.path.relpath(dp, ROOT))
        parts = set(rel_d.split("/"))
        is_disposable = bool(parts & DISPOSABLE_DIRS)
        for fn in fns:
            total_data_files += 1
            rel = _norm(os.path.join(rel_d, fn))
            if is_disposable or fn.endswith(".exe"):
                junk_files += 1
            if fn.endswith(".freeze.json"):
                freeze_files.append(rel)
            if fn == "history.jsonl":
                history_files.append(rel)
            low = fn.lower()
            if not is_disposable and any(k in low for k in ("image_", "img_", "whatsapp", "screenshot", "media_")):
                opaque_files.append(rel)

    # H1: Signal ratio (excluding disposable edgeprof/__pycache__/.exe)
    h1 = 100.0 * (total_data_files - junk_files) / max(1, total_data_files)

    # H2 & H3 & H6: Catalog presence, coverage, opaque descriptions, freshness
    cat_exists = CATALOG_PATH.exists()
    idx_exists = INDEX_MD_PATH.exists()
    h2 = 0.0
    h3 = 0.0
    h6 = 0.0
    stale_count = 0
    if cat_exists:
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        entries = cat.get("files", [])
        indexed_paths = {e["path"] for e in entries}
        # Real non-cache non-disposable files in data/
        real_files = set()
        for dp, dns, fns in os.walk(DATA):
            dns[:] = [d for d in dns if d not in DISPOSABLE_DIRS and d not in CACHE_DIRS and not d.startswith("backup")]
            for fn in fns:
                if fn.endswith(".exe") or fn in ("CATALOG.json", "INDEX.md", "ANNOTATIONS.json"):
                    continue
                real_files.add(_norm(os.path.relpath(os.path.join(dp, fn), ROOT)))
        covered = len(real_files & indexed_paths)
        h2 = 100.0 * covered / max(1, len(real_files))
        stale_count = sum(1 for p in indexed_paths if not (ROOT / p).exists())
        by_p = {e["path"]: e for e in entries}
        if opaque_files:
            annotations = cat_mod._load_annotations()
            described = sum(1 for p in opaque_files if p in by_p and
                            len(annotations.get(p, {}).get("description", "")) >= 15)
            h3 = 100.0 * described / len(opaque_files)
        else:
            h3 = 100.0
        idx_ok = idx_exists and INDEX_MD_PATH.stat().st_size <= 20_000
        fresh = indexed_paths == real_files and all(
            (ROOT / e["path"]).stat().st_mtime_ns == e.get("modified_ns") for e in entries)
        h6 = 100.0 if fresh and idx_ok and entries else 0.0

    # H4: Freeze hash integrity
    ok_freeze = 0
    for frel in freeze_files:
        fp = ROOT / frel
        target = ROOT / frel[:-len(".freeze.json")]
        try:
            rec = json.loads(fp.read_text(encoding="utf-8-sig"))
            if target.exists():
                h = hashlib.sha256(target.read_bytes()).hexdigest()
                if rec.get("sha256") == h:
                    ok_freeze += 1
        except Exception:
            pass
    h4 = 100.0 * ok_freeze / max(1, len(freeze_files))

    # H5: Canonical single-copy history.jsonl (all must be data/<subject>/history.jsonl)
    canon_hist = [p for p in history_files if len(p.split("/")) == 3]
    h5 = 100.0 * len(canon_hist) / max(1, len(history_files))

    overall = (h1 + h2 + h3 + h4 + h5 + h6) / 6.0
    return {
        "H1_clean_signal_pct": round(h1, 2),
        "H2_catalog_coverage_pct": round(h2, 2),
        "H3_opaque_described_pct": round(h3, 2),
        "H4_freeze_integrity_pct": round(h4, 2),
        "H5_canonical_history_pct": round(h5, 2),
        "H6_index_freshness_pct": round(h6, 2),
        "overall_hygiene_pct": round(overall, 2),
        "counts": {
            "total_data_files": total_data_files,
            "disposable_junk_files": junk_files,
            "freeze_files": len(freeze_files),
            "freeze_verified": ok_freeze,
            "history_files": len(history_files),
            "opaque_files": len(opaque_files),
            "stale_catalog_paths": stale_count,
        },
    }


def run_benchmark(mode: str):
    queries = build_ground_truth()
    results = []

    if mode == "before":
        # Measure realistic cold walk cost + per-query naive search
        t_walk0 = time.perf_counter()
        all_data = []
        for dp, _, fns in os.walk(DATA):
            for fn in fns:
                all_data.append(_norm(os.path.relpath(os.path.join(dp, fn), ROOT)))
        walk_ms = (time.perf_counter() - t_walk0) * 1000.0
        load_ms = walk_ms
        for q in queries:
            got, dt_ms, scanned, bscan = naive_search(q, all_data)
            exp = set(q["expected"])
            got_s = set(got)
            tp = len(exp & got_s)
            rec = tp / len(exp) if exp else 1.0
            prec = tp / len(got_s) if got_s else (1.0 if not exp else 0.0)
            f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
            results.append({
                "id": q["id"], "category": q["category"], "prompt": q["prompt"],
                "expected_n": len(exp), "got_n": len(got_s), "tp": tp,
                "recall": round(rec, 4), "precision": round(prec, 4), "f1": round(f1, 4),
                "latency_ms": round(dt_ms, 3), "scanned": scanned, "bytes_scanned": bscan,
                "missed": sorted(exp - got_s), "extra": sorted(got_s - exp)[:10],
            })
    else:
        if not CATALOG_PATH.exists():
            print("ERROR: data/CATALOG.json not found. Run tools/catalog.py build first.", file=sys.stderr)
            raise SystemExit(1)
        t_load0 = time.perf_counter()
        cat_data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        load_ms = (time.perf_counter() - t_load0) * 1000.0
        for q in queries:
            got, dt_ms, scanned, bscan = catalog_search(q, cat_data)
            exp = set(q["expected"])
            got_s = set(got)
            tp = len(exp & got_s)
            rec = tp / len(exp) if exp else 1.0
            prec = tp / len(got_s) if got_s else (1.0 if not exp else 0.0)
            f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
            results.append({
                "id": q["id"], "category": q["category"], "prompt": q["prompt"],
                "expected_n": len(exp), "got_n": len(got_s), "tp": tp,
                "recall": round(rec, 4), "precision": round(prec, 4), "f1": round(f1, 4),
                "latency_ms": round(dt_ms, 3), "scanned": scanned, "bytes_scanned": bscan,
                "missed": sorted(exp - got_s), "extra": sorted(got_s - exp)[:10],
            })

    hygiene = measure_hygiene()
    lats = [r["latency_ms"] for r in results]
    summary = {
        "mode": mode,
        "queries": len(results),
        "cold_load_ms": round(load_ms, 2),
        "mean_recall_pct": round(100.0 * statistics.mean(r["recall"] for r in results), 2),
        "mean_precision_pct": round(100.0 * statistics.mean(r["precision"] for r in results), 2),
        "mean_f1_pct": round(100.0 * statistics.mean(r["f1"] for r in results), 2),
        "perfect_queries": sum(1 for r in results if r["f1"] == 1.0),
        "zero_miss_queries": sum(1 for r in results if r["recall"] == 1.0),
        "p50_latency_ms": round(statistics.median(lats), 3),
        "p95_latency_ms": round(sorted(lats)[math.ceil(0.95 * len(lats)) - 1], 3),
        "total_scanned_entries": sum(r["scanned"] for r in results),
        "total_bytes_scanned": sum(r["bytes_scanned"] for r in results),
        "hygiene": hygiene,
        "per_query": results,
    }
    return summary


def print_summary(s):
    print(f"=== BENCHMARK [{s['mode'].upper()}] ({s['queries']} queries) ===")
    print(f"  Cold load / walk : {s['cold_load_ms']:.2f} ms")
    print(f"  Mean Recall      : {s['mean_recall_pct']:.2f}% ({s['zero_miss_queries']}/{s['queries']} zero-miss)")
    print(f"  Mean Precision   : {s['mean_precision_pct']:.2f}%")
    print(f"  Mean F1          : {s['mean_f1_pct']:.2f}% ({s['perfect_queries']}/{s['queries']} perfect)")
    print(f"  Query Latency    : P50 {s['p50_latency_ms']:.3f} ms | P95 {s['p95_latency_ms']:.3f} ms")
    print(f"  Estimated work   : {s['total_scanned_entries']:,} ops | {s['total_bytes_scanned']/1024:.1f} Ki characters")
    h = s["hygiene"]
    print(f"  Data Hygiene     : {h['overall_hygiene_pct']:.2f}% "
          f"(Signal {h['H1_clean_signal_pct']}%, CatCov {h['H2_catalog_coverage_pct']}%, "
          f"Opaque {h['H3_opaque_described_pct']}%, Freeze {h['H4_freeze_integrity_pct']}%, "
          f"Hist {h['H5_canonical_history_pct']}%, Index {h['H6_index_freshness_pct']}%)")
    bad = [r for r in s["per_query"] if r["f1"] < 1.0]
    if bad:
        print(f"\n  Imperfect queries ({len(bad)}):")
        for r in bad:
            print(f"    {r['id']} ({r['category']:15s}) R={r['recall']*100:5.1f}% P={r['precision']*100:5.1f}% "
                  f"exp={r['expected_n']} got={r['got_n']} | {r['prompt'][:55]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("before", "after"), required=True)
    ap.add_argument("--out", help="Optional JSON output path")
    args = ap.parse_args()
    s = run_benchmark(args.mode)
    print_summary(s)
    if args.out:
        outp = Path(args.out)
        outp.parent.mkdir(parents=True, exist_ok=True)
        outp.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
        print(f"Saved -> {outp}")


if __name__ == "__main__":
    main()
