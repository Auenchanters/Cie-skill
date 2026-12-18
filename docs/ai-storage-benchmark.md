# AI-Friendly Storage Audit, Benchmark & Future Prospects

> Historical results for the original 24 catalog queries. See [the extended audit](library-benchmark.md) and [current library guide](library.md) for the full archive, imported sources, content search and PDF benchmarks.

## 1. Where All Data Is Stored (Complete Map)

| Location | Contents | Scale (After Cleanup) | AI Entry Point |
|---|---|---|---|
| `data/INDEX.md` | Cold-start map of all 7 subjects, active ledgers, frozen rankings, deliverables, scorecards, opaque files | `6.3 KB` (1 read) | Read first in any session |
| `data/CATALOG.json` | Machine-readable catalog + O(1) inverted index (`subject`, `exam`, `role`, `ext`, `tag`, `archive_code`, `canonical`, `token`) | `2,245` real files (`699 KB`) | `python tools/catalog.py query ...` |
| `data/ANNOTATIONS.json` | Human/AI semantic descriptions & canonical overrides for opaque files (`image_1.jpg`, `timetable-sem1-2026.jpg`, etc.) | Curated metadata | Edit when adding opaque photos/scans |
| `data/<subject>/sources/` | Shared course source PDFs, QBs, class notes, SEE archive copies (`283` source files across 7 subjects + `data/sources/timetable-sem1-2026.jpg`) | `~106 MB` | `--subject <s\> --role source` |
| `data/<subject>/<exam>/` | Exam-specific ledgers, frozen `ranking.csv` + `.freeze.json`, `scorecard.md`, `handoff.md`, build scripts, deliverables (`cie2-2026`, `quiz-2026`, `quiz1-2026`, `see`, `viva-2026`, `qniverse-lab-2026`, `module4-vector-spaces`) | `11` scorecards, `54` rankings, `26` ledgers | `--role ledger/ranking/deliverable --canonical` |
| `data/<subject>/history.jsonl` | Single canonical per-course scorecard history (`maths`, `physics`, `c`, `mech`) | `4` files (0 split copies) | `--role history --canonical` |
| `Old papers/` + `data/old-papers/index.csv` | MSRIT library archive (`16,188` files, `7.47 GB`), with `780` first-year papers mapped by course code in `index.csv` and linked into `CATALOG.json` | `780` indexed 1st-year papers | `--archive-code 25MAC11` |
| Preserved build caches (omitted from file index) | `frames/` (851), `chunks/` (220 paid TTS), `align/` (220 paid alignment), `.hyperframes/`, `.waveform-cache/`, `backup_*` | `12` dirs (`1,507` files) | Summarized in `CATALOG.json["cache_dirs"]` |

---

## 2. Benchmark Results: Before → Iteration 1 → Iteration 2 (Saturation)

Measured by `tools/benchmark_retrieval.py` across **24 realistic cross-course AI-agent queries** (engine files, canonical deliverables, source materials, opaque images, verification scripts, archive papers, handoffs) and **6 structural hygiene checks**:

| Metric | BEFORE (Naive Walk) | Iter 1 (Catalog + Index) | Iter 2 (Clean + Opt → Saturation) | Improvement (Before → Iter 2) |
|---|---:|---:|---:|---:|
| **Cold Load / Walk Time** | `2,613.62 ms` | `60.55 ms` | **`7.29 ms`** | **358× faster** |
| **Mean Recall (Never Miss)** | `95.14%` (22/24) | `100.00%` (24/24) | **`100.00%` (24/24)** | **+4.86 pp (0 misses)** |
| **Mean Precision (No Noise)** | `68.72%` | `96.60%` | **`100.00%`** | **+31.28 pp** |
| **Mean F1 Score** | `73.23%` (13/24) | `97.98%` (21/24) | **`100.00%` (24/24)** | **+26.77 pp** |
| **Query Latency P50 / P95** | `15.47 / 17.93 ms` | `0.100 / 0.239 ms` | **`0.025 / 0.038 ms`** | **619× / 472× faster** |
| **Scan Cost (24 queries)** | `172,776` entries (`10.7 MB`) | `27,647` entries (`51.4 KB`) | **`4,206` entries (`51.2 KB`)** | **97.6% fewer ops / 99.5% less data** |
| **Catalog Rebuild Time** | n/a | `6,049.6 ms` | **`281.4 ms`** | **21.5× faster** |
| **H1 Clean Signal Ratio** | `52.12%` | `52.14%` | **`100.00%`** | **3,447 junk files (145 MB) removed** |
| **H2 Catalog Coverage** | `0.00%` | `99.96%` | **`100.00%`** | **All 2,245 real files indexed** |
| **H3 Opaque Files Described** | `0.00%` | `100.00%` | **`100.00%`** | **100% annotated** |
| **H4 Freeze Hash Integrity** | `100.00%` | `100.00%` | **`100.00%`** | **Intact (0 modified)** |
| **H5 Canonical `history.jsonl`** | `100.00%` | `100.00%` | **`100.00%`** | **0 split copies** |
| **H6 Index Freshness & Size** | `0.00%` | `100.00%` | **`100.00%`** | **`INDEX.md` = 6.3 KB, 0 stale** |
| **Overall Data Hygiene** | **`42.02%`** | **`92.02%`** | **`100.00%`** | **+57.98 pp** |

### Key Root Causes Eliminated
1. **3,447 disposable junk files (`145.04 MB`) removed safely:** 11 leaked `edgeprof/` Chromium browser profile dirs (`3,030` files), `12` `__pycache__/` dirs, and `372` compiled `*.exe` binaries — zero sources, PDFs, `.c` code, or paid ElevenLabs caches touched.
2. **Duplicate & superseded disambiguation:** `canonical: true/false` cleanly separates live deliverables & active ledgers/rankings from `build/` duplicates, `_v1` drafts, `before-see` snapshots, and superseded intermediate rankings.
3. **Opaque-file discoverability:** `data/ANNOTATIONS.json` makes opaque images (`image_1.jpg`, `image_2.jpg`, `timetable-sem1-2026.jpg`) searchable in `< 0.04 ms` by semantic topic (`metals non-metals anions`).
4. **Regression protection:** `tests/test_catalog.py` enforces `verify == 0`, Recall `>= 98%`, Precision `>= 95%`, P95 `<= 25 ms`, and Hygiene `>= 95%` on every `pytest` run.

---

## 3. Future Prospects (Scaling to Sem 2–8, SEE & 10k+ Files)

1. **Standardized Semester-2+ Folder Convention (for new courses only; keep Sem-1 paths intact):**
   ```
   data/<sem>/<course>/
     sources/{syllabus,notes,qb,past-papers,assignments,photos}/
     exams/<exam-id>/{ledger.csv,course.json,ranking/,scorecard.md,deliverables/,build/}
     history.jsonl
   ```
   Prevents root-vs-subfolder drift (like `data/mech/ledger.csv` vs `data/maths/cie2-2026/ledger.csv`) and keeps `edgeprof/` in `%TEMP%` instead of inside `data/`.
2. **Auto-Ingest Pipeline (`tools/ingest.py`):** When you drop a new photo/PDF/WhatsApp image, automatically hash it (dedup), name it `<YYYY-MM-DD>_<course>_<exam>_<slug>.<ext>`, prompt/generate a 1-line description into `data/ANNOTATIONS.json`, and run `python tools/catalog.py build`.
3. **Full-Text PDF + Question-Level Search (SQLite FTS5):** Once you add Sem 2–4 notes and want to search *inside* PDF pages/questions (not just filenames & metadata), build a local SQLite FTS5 index (`data/CONTENT.db`, gitignored) indexing extracted PDF text + all `ledger.csv` `text` columns for `< 5 ms` cross-paper full-text search.
4. **Full `Old papers/` Archive Indexing (16,188 files):** Extend `data/old-papers/index.csv` with a lightweight filename/folder index for Sem 2–8 branch papers so future semesters get instant archive lookup without a 25-second directory walk.
5. **Pre-Commit / Build Hygiene Guard:** Add `edgeprof/`, `*.exe`, and `__pycache__/` to `.gitignore`, and instruct all PDF build scripts to pass `--user-data-dir=<tempfile.mkdtemp()>` (auto-cleaned after Edge exits) so browser profiles never leak into `data/` again.
