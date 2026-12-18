# Course library audit • 18 December 2026

## Scope and evidence

The original 24-query suite passed before this work. The repeat baseline on this machine had a JSON load of 8.94 ms and an in-memory query median of 0.026 ms. Those 24 queries covered 2,245 indexed course paths. A perfect result there said very little about retrieving scans, the full library archive, data referenced only from Downloads or the effects of adding a new file.

An independent first pass inventoried and hashed 19,943 files in `data/` and `Old papers/` including the generated catalog and index. The archive contained 16,188 paths across 13,288 directories, 9,504 PDFs with 22,529 pages, 5,386 binary Word files and 12 real DOCX files. There were also 1,175 Word lock files masquerading as documents, 98 databases, ten temporary files, one shortcut and two photos. Preserve them by name, and use `--role paper` for the 14,902 paper candidates. No archive paths were renamed or removed.

Of 780 curated records, all 780 had archive paths, and only 245 had course copies. The copies matched by SHA-256. All 26 files in the Desktop CIE-2 delivery folder also matched project files. Matching the project notes to confirmed course inputs in Downloads identified 85 filenames, 80 different hashes and 73 files absent from the project. Copying those 73 added 161,271,477 bytes. The original names and hashes are in `data/IMPORTS.json`. The import preserves existing files. These results cover named project inputs and the specific delivery folder. They cannot rule out more files in an unrelated location.

The current inventory counts every file in the two data trees except the generated catalog, generated index and disposable profile directories. It also includes allowlisted project references listed in [the library guide](library.md). The 1,507 preserved cache files are available by name. The 350 files classified as sources include class PDFs, handouts, slides, assignments, shared schedules, reference texts, and the selected archive copies. Earlier generated study books stay separate.

## Measurements

| Test | Starting point | Result |
|---|---|---|
| Full inventory | 2,245 entries in the original course catalog | 20,029 of 20,029 in scope, including 14 project references, no missing or stale paths |
| Exact archive retrieval | 12 course codes, 71 expected paths | All 71, no extras, over 10 rounds |
| Archive query time | Loaded linear scan median 7.076 ms | Indexed median 0.623 ms and P95 1.175 ms across 120 calls, 11.4× median speedup |
| Content retrieval | 19/21 pilot hits in the first five | 21/21 in the first five, 18/21 first, MRR@5 0.9167, negative control passed |
| Content query time | 21 fixed probes over 10 rounds | Median 2.759 ms and P95 9.801 ms across 210 calls |
| Repeated PDF generation | Three forced prints, median 17,795 ms | 15 reuses, median 282 ms, 63.1× on unchanged inputs |
| PDF parity | Maths quiz, C Final Sheet and Kannada Final Sheet | All 57 pages matched both text and 96 dpi page render fingerprints |
| Unchanged refresh | 11.211 s for the complete tree | 1.488 s for a course-only refresh, with zero files hashed or decoded in both runs |

The PDF timing run was separate from the final search run. The machine was under variable load. The cache ratio compares a fresh validated print to avoiding the print when the inputs are unchanged. It says nothing about the speed of printing an edited sheet. On the first combined run the scanner correctly detected a newly written guide missing from the live snapshot. After sync, merging FTS segments and skipping metadata relevance scoring, the archive P95 fell from 6.684 ms to 1.175 ms. The gate remained 5 ms. The content gate is 20 ms. Both gates cover the warm search API.

Use a course-only refresh after adding notes. It skips the 16,188 archive paths and checks for a changed archive CSV. A run with two edited reference documents took 1.962 s, hashing and decoding just those two. Use a full refresh whenever the archive changes. Both FTS integrity checks passed. Comparing the two hash inventories found only the expected 12 changed paths among the original 19,943 files. Those were three catalog or annotation files and nine local PDF builders. All 50 freeze files are unchanged.

Across 350 course sources, 342 returned text in every indexed unit and eight had gaps or damaged characters. Across 14,902 archive candidate papers, 14,883 returned text throughout, 18 were partial, and one failed. No OCR accuracy percentage can be inferred from these counts. Other files without useful text include blank QA images, video HTML shells and an empty backtest CSV. See `python tools/library.py status --review` for the exact list.

Timing results and gates are in [the machine-readable results](benchmark_library.json). Rerun with the commands in [the guide](library.md). The timings include local machine load and filesystem caching. A fresh database build, a process startup, a warm SQL call and a repeated print measure different tasks.

For a same-corpus control, the saved original catalog implementation and the updated code ran sequentially in one process against all 2,319 compact catalog paths. Both passed all 24 searches in each of ten rounds. A single complete rebuild fell from 2,909.51 to 611.78 ms, and median in-memory query time fell from 0.1528 to 0.0611 ms. The median JSON read and decode **increased** from 42.092 to 52.345 ms. The extra per-file timestamps support freshness checks. Use the persistent SQLite index for full-text work. These timings varied considerably from the earlier 8.94 ms load. Compare the paired runs instead of combining timings from different loads.

- Archive ground truth is computed with an independent disk walk and case-insensitive code boundaries. The measured linear baseline gets an already loaded, uppercased path list. Indexed queries include creating result records. Both return the entire matching path set. Timings exclude Python startup. No credit is given for missing fixtures or empty expected sets.
- Document retrieval uses fixed expected file and location pairs. A hit means the expected page, question, document or photo was returned. The score does not estimate the fraction of correctly transcribed characters, grade answers or validate predictions. MRR@5 averages reciprocal rank with zero for a miss.
- The first pilot found 71/71 archive matches. It returned 19/21 intended content locations in the top five. The Physics exam question ranked eighth because duplicate model and syllabus entries occupied earlier positions. Grouping repeated IDs by subject addresses this while retaining the ungrouped query. The other query incorrectly required the word “loader” in a source that only lists assembler, preprocessor directives and other terms. The corrected positive probe uses words actually on the paper. The original query is retained as a negative control. This pilot informed the implementation. These probes are regression tests, not a blind evaluation.
- The first library build took 830.7 seconds, including 230.6 seconds of inventory and hashing. That pass also contended with an independent hash and page scan. A separate OCR pass took 580.5 seconds across 1,713 low-text PDFs. Another 399.6 seconds covered the import, extra reference documents, generated images and OCR. These are observed setup costs, with some overlap. They are not an estimate for one unattended cold rebuild.
- The PDF benchmark runs Edge on three existing HTML sheets in a temporary destination. A forced render includes validation. Reuse requires matching HTML, assets, browser settings and output hash. It compares extracted text and 96 dpi RGB page fingerprints with the archived PDFs and checks the cache against the fresh renders. It leaves delivered files untouched.

## Outstanding data quality

- The 2018 June ISE VI semester `IS631/SEE.doc` failed Antiword decoding. A second OLE reader found no document streams. It is still searchable by name. Obtain a clean original before relying on its contents.
- Six older Word inputs have unpaired character codes. Valid text is searchable and affected records are marked partial. Paired supplementary characters are decoded correctly.
- Some scanned pages, diagrams, handwriting, blank slides and image-only figures return little or no searchable text. OCR results are leads for visual inspection. The Maths notebook in particular needs page review for equations. The C paper with two sideways pages was recovered using orientation detection.
- The imported C textbook has a malformed content stream on page 614. The lab manual reported a truncated stream on page 8, the January 2026 C scheme reported text positioning warnings, a Physics viva PDF reported a font warning and the wave-function scan required cross-reference repair in memory. Confirm those passages visually. No original was rewritten.
- Rebuilds use size and modification time for speed. The deep check reads every byte to detect preserved timestamps. Run it after an external restore. Update checkpoints after new input, and back up the data trees, annotations and import manifest. Git excludes this material.

## Next benchmark

Use the next semester as a held-out evaluation. Before changing ranking, label 100 fresh requests with expected files and page locations, including 25 phone photographs, 15 Kannada or mixed-script cases and 20 handwritten formula pages. Keep the original suites green and require at least 98/100 correct locations in the first five, MRR@5 of 0.90, zero lost paths, and exact preservation of all frozen hashes. Measure character and formula errors on manually transcribed lines separately. Publish the workload, cold start, unchanged sync time, median and P95 with the same hardware and OCR settings. Improve only after recording misses. A perfect small benchmark is insufficient evidence of universal recall.
