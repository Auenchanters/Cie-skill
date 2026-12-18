# Local course library

Start with [data/INDEX.md](../data/INDEX.md) on the course machine. The compact catalog and the full library are separate so that finding a ledger does not require opening the archive. All sources, imports, OCR text and generated indexes stay local under Git-ignored paths. The repository alone cannot restore them.

## Where to look

| Location | Contents and use |
|---|---|
| `data/<subject>/sources/` and `data/<subject>/<exam>/sources/` | Class notes, assignments, teaching slides, previous papers, scans and question banks. Imported files retain their names under a material type. |
| `data/sources/` | Syllabi, exam schedule and timetable shared across subjects. Check the official portion before narrowing the search. |
| `data/<subject>/sources/see-archive/` | Course-specific copies of selected archive papers. |
| `Old papers/Previous Question Papers/` | Full library tree. Search the printed code and confirm by reading the actual questions. Course assignments in the CSV apply only to its curated subset. |
| `data/old-papers/index.csv` | Mapping from original archive path to course, printed code, overlap, confidence and selected copy. |
| `data/<subject>/` and exam subfolders | Ledgers, course settings, frozen rankings, scorecards and final PDFs. Prior study aids are under `prior-study/`. Use `--canonical` when looking for current material. |
| `data/<subject>/history.jsonl` | One history per scored course where available. |
| `data/ANNOTATIONS.json` and `data/IMPORTS.json` | Captions, tags, canonical overrides, digest-and-location-keyed `visual_reviews` (explicit provenance: `visual-review`, `visual-diagram`, `confirmed-blank`), original input names, destination paths and import checksums. |
| `cie-skill/references/`, `cie-skill/SKILL.md`, `README.md`, `docs/*.md` | Project instructions and reference material. Search with `--area reference`. |
| `work/library.sqlite` | Rebuildable SQLite FTS5 database. Each path has its own metadata. Equal SHA-256 digests with the same extension share decoded units. |
| `work/print/` | Render receipts. Original HTML, images, PDFs and audio remain separate. |

The path inventory includes preserved media caches. `--area cache` locates them by name. Disposable browser and Python cache directories, the two generated catalog files, Git internals, credentials, private session logs and unrelated personal folders are outside this inventory. Internal project guidance and build code also live in `AGENTS.md`, `.claude/`, `tools/`, `cie-skill/scripts/` and each course's `build/` folder. Packaged skills live in `dist/`.

## Use from the project root

```powershell
python tools/catalog.py query --subject maths --exam quiz-2026 --role deliverable --canonical
python tools/library.py find "MCIDE12" --area archive --role paper --limit 0
python tools/library.py find "drilling boring reaming" --subject mech --role source --content --json
python tools/library.py find "time independent wave" --role ledger --subject physics --distinct-questions --content
python tools/library.py find "Assignment 2" --subject mech --role source
python tools/library.py status --review
python tools/library.py verify
```

A plain search matches filenames and metadata. Add `--content` for terms in the same page, question, slide, image, Word document or text block. Content search uses exact-first FTS5 matching with conservative inflection/nominalization, hyphen/compound/unit, cardinal-number, unambiguous chemical-symbol and regex-verified math-exponent expansion (`A^3`/`cube`, `x^2`/`squared`, `A^T`/`transpose`), followed by tight-span proximity, ordered-bigram, lead-position and structural ranking. Add `--strict` to disable query-term fallback (such as dropping generic exam-format descriptors like `diagram` or `sketch`), or `--phrase` for exact consecutive words. Quotes and operators are treated as text. `--limit 0` returns every hit. Otherwise the CLI reports whether more results are available and supplies the next offset. A grouped ledger search keeps the best match per subject and question ID. Omit grouping when comparing versions. CSV record numbers count the header as record one. PDF page numbers start at one.

Open the original page to check mathematical symbols, marks, code, handwriting, tables and diagrams. An OCR hit helps locate evidence. It does not establish transcription accuracy. For example, to inspect the first page of the scanned Maths notes:

```powershell
pdftoppm -f 1 -l 1 -singlefile -scale-to 1600 -png "data/maths/sources/notes/math sem 1 till unit 5.pdf" work/notes-page
```

## Add files and keep search current

```powershell
python tools/ingest.py --subject mech --kind assignments --caption "Unit II turning and facing assignment" "C:\path\photo.jpg"
python tools/library.py sync
python tools/library.py verify --deep
```

Import copies a confirmed file into its course folder, preserves the source, checks the copy, and records aliases. Identical bytes reuse the existing location. A different file with the same name receives a hash suffix. Use a descriptive caption for opaque photographs. Multiple files of the same kind can be imported in one command. Import finishes with a course refresh. A direct file drop also works. Use `python tools/library.py sync --courses-only` after changing just the courses or reference documents. Run the full sync after archive or mapping changes. Search is a snapshot, with no background watcher.

Sync refreshes the compact catalog, hashes new or modified files and decodes new content. It removes deleted paths from search, and drops derived text once the last matching copy is gone. Size and modification time are the fast change detector. Use `verify --deep` to compare every hash if an edit preserved both. `sync --deep` rehashes all paths. Check discrepancies before rebuilding. Frozen rankings must never be changed to satisfy verification.

Use `status --review` to inspect errors, partial text, blank records and pending image OCR. `verify` checks inventory integrity, import hashes, archive links and frozen rankings. It reports text coverage separately. A successful verification does not certify the contents of scans. Unsupported binary files, video, archived ZIP members and audio are searchable by path. Embedded diagrams still need visual inspection. Original transcripts and subtitles can be searched as text.

## Installation and rebuild

Python 3.10 with SQLite FTS5 was used here. The small catalog uses only the standard library. For full text, install PyMuPDF, Pillow, lxml and defusedxml in the active Python environment. Antiword for legacy DOC and Tesseract with English and Kannada data are local programs. The tools look on PATH and in the standard Git for Windows and Tesseract installation locations. Edge is used for trusted course HTML. No AI service or paid transcription API is required.

```powershell
python -m pip install pymupdf pillow defusedxml lxml
python tools/library.py sync --ocr papers
python tools/library.py status --review
```

The default OCR scope is source photos and course PDFs. `--ocr papers` includes sparse archive PDFs. `--ocr all` also processes non-cache images such as QA page renders. `--ocr off` skips new OCR. `--retry` retries incomplete decodes. `--salvage-doc` opts in to bounded, FIB-validated text salvage for damaged legacy `.doc` OLE containers (encrypted `.doc` files are always rejected; salvaged records stay visibly flagged `partial: document (salvaged)`). `--no-visual-reviews` skips applying `data/ANNOTATIONS.json["visual_reviews"]` during sync. A stopped extraction can resume from the last committed batch. Larger worker counts increase memory use. Run a single sync writer at a time.

Optional local helper packages under `work/doc-deps` (`olefile`, for Word97 CLX piece-table recovery when Antiword fails or emits corrupt surrogates/binary text) and `work/ocr-deps` (Windows OCR `winrt-*`, for English PDFs and auto-oriented photos) are discovered automatically by `tools/library_extract.py` without setting `PYTHONPATH`. On a fresh machine, install them once:

```powershell
uv pip install --target work/doc-deps olefile
uv pip install --target work/ocr-deps winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging winrt-Windows.Globalization winrt-Windows.Foundation winrt-Windows.Storage.Streams winrt-Windows.Foundation.Collections
python tools/library.py sync --ocr all --windows-ocr
```

## PDF builds

```powershell
python tools/print_pdf.py "data/c/cie2-2026/build/C_CIE2_Final_Sheet.html" "work/review.pdf" --max-pages 30
```

Use only trusted local study HTML. Edge uses an isolated temporary profile and prints into a staging folder. The previous PDF survives a failed print or validation. A receipt ties the cached result to the HTML, local image contents, browser executable timestamp, options and output hash. Dynamic sheets bypass reuse. Use `--force` after font or system changes. Check page renders visually before delivery.

## Benchmarks

```powershell
python -m pytest tests -q
python tools/benchmark_retrieval.py --mode after
python tools/benchmark_library.py --rounds 10 --pdf --out work/library-results.json
python tools/benchmark_100.py --out work/bench100/run.json
```

Run timings on an idle machine. See [the benchmark report](library-benchmark.md) for the measured corpus, timing boundaries and remaining weaknesses.
