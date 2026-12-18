# Prediction engine: how to run it

`scripts/cie.py` (Python 3.9+, standard library only) keeps every question in a ledger, links repeats, measures per course how often each kind of source came in the paper, ranks question types into tiers, tests that ranking blind on a past paper, and scores the real paper afterwards. You read, label and write; the script counts. Never type a number into a report or the book that the script did not print.

## Setup

Work in one folder. Copy this skill's `scripts/` and `references/` folders into it once, and keep each course in its own subfolder (`course/` in every example below; name it after the course, such as `physics/`, and change the paths to match):

```bash
cp -r /path/to/cie-skill/scripts /path/to/cie-skill/references .
mkdir -p course
```

Replace `/path/to/cie-skill` with where this skill is installed. Copying keeps the commands short and works even where the skill folder is read-only. Every command below is then copy-paste from that working folder. Exit codes: 0 success, 1 a problem with the data (fix it), 2 a usage error (wrong flag, missing file).

A course folder after a full cycle:

```
course/
  ledger.csv              every question from every source (you write it)
  course.json             target exam and choice rules (you write it)
  match/                  items.csv, review_pairs.csv
  backtest-CIE1-2025/     ranking.csv (+ .freeze.json), backtest.md, backtest.json
  CIE1-2026/              ranking.csv, ranking.csv.freeze.json, ranking.md, profile.json, gaps.md, mock_blueprint.csv
  scorecard.md, scorecard.json, history.jsonl      (after the exam)
```

## The ledger (`ledger.csv`)

One row per question or sub-part, from every source. UTF-8 with a header row; column order is free and extra columns (such as a `note` column for your reasoning) are ignored.

| Column | Required | What to put |
|---|---|---|
| `id` | yes | Unique, no spaces: `CIE1-2025-1a-i`, `QB-II-19`, `ASG1-4`, `TUT-OF-7`. |
| `doc` | yes | The document the row came from. All rows of one paper, bank or assignment share it: `CIE1-2025`, `QB-LASER`, `ASG1`. |
| `source_type` | yes | `paper`, `assignment`, `hint`, `qb`, `model`, `tutorial`, `lab`, `notes` or `syllabus` (below). |
| `exam_kind` | papers | `CIE1`, `CIE2`, `CIE3`, `SEE`. Compared exactly. Empty for everything else. |
| `session` | papers | `YYYY-MM` of the exam. For other documents, when they were issued (below). |
| `q` | papers | The question number the choice rule refers to: `1`, `2`, `3`. |
| `part` | no | `a`, `b`, `a-i`, `a-ii`. |
| `marks` | papers | A number. Optional elsewhere. |
| `unit` | no | Syllabus unit. `mock` uses it to fill slots. |
| `topic` | recommended | Short key shared by related types: `fibre-attenuation`. |
| `qtype` | recommended | The question type, the unit the engine ranks (below). |
| `format` | no | `theory`, `derivation`, `numerical`, `program`, `output`, `errors`, `diagram`, `differentiate`, `short`, `other`. `gaps`, `mock`, and optional `format_weights` use it. Tag 2M definition/statement questions as `theory` (not `short`) so `format_weights` separates definitions from short computational drills. |
| `co`, `bloom` | no | As printed on the paper (`CO1`, `L2`). |
| `portion` | no | `in` (default), `out` or `uncertain`, relative to the exam you are preparing for. |
| `same_as` | no | The `id` of another row that is the same question. |
| `text_quality` | no | `verbatim` (default), or `summary` when only a paraphrase survives. |
| `text` | yes | The question as printed. Quote ANY field (`text`, `note`, etc.) that contains a comma — `validate` fails on extra columns. |

### Worked example

Eight rows from a physics course (checked with `validate`):

```csv
id,doc,source_type,exam_kind,session,q,part,marks,unit,topic,qtype,format,co,bloom,portion,same_as,text_quality,text
QB-L-1,QB-LASER,qb,,2025-11,,,,I,radiation-matter,radiation-matter-processes,theory,,,in,,,"Explain induced absorption, spontaneous emission and stimulated emission."
QB-L-3,QB-LASER,qb,,2025-11,,,,I,radiation-matter,einstein-coefficients-derivation,derivation,,,in,,,Derive the expression for energy density in terms of Einstein coefficients.
TUT-OF-7,TUT-OF,tutorial,,2022-01,,,,I,fibre-attenuation,fibre-attenuation-numerical,numerical,,,in,,,The input power to a 2 km fibre is 100 mW and the output is 40 mW. Find the attenuation coefficient.
ASG1-4,ASG1,assignment,,2026-09,,,,II,uncertainty,electron-not-in-nucleus,theory,,,in,,,Using the uncertainty principle show that an electron cannot exist inside the nucleus.
SYL-21,SYL-CIE1,syllabus,,2026-10,,,,II,potential-well,infinite-well-energy-derivation,derivation,,,out,,,Particle in an infinite potential well: energy eigenvalues
CIE1-2025-1a-i,CIE1-2025,paper,CIE1,2025-12,1,a-i,3.5,I,radiation-matter,radiation-matter-processes,theory,CO1,,in,QB-L-1,,Explain the interaction of radiation with matter.
CIE1-2025-1a-ii,CIE1-2025,paper,CIE1,2025-12,1,a-ii,3.5,I,radiation-matter,einstein-coefficients-derivation,derivation,CO1,,in,,,Derive an expression for energy density in terms of Einstein coefficient.
CIE1-2025-1c,CIE1-2025,paper,CIE1,2025-12,1,c,3,I,fibre-attenuation,fibre-attenuation-numerical,numerical,CO2,,in,,,The output is 50% of the input when a signal travels 10 km in a fibre. Calculate the attenuation coefficient.
```

What it shows: the 7-mark part 1(a) joined two topics, so it is two rows of 3.5 marks. 1(a-i) is plainly bank question QB-L-1 in other words, so it carries `same_as`. 1(c) is the tutorial method with new numbers, so it shares the tutorial's `qtype` and needs no `same_as`. The bank and tutorial are dated from their file metadata, the assignment from the month it was set. The syllabus line is out of this test's portion. `match` lists 1(a-ii) and QB-L-3 in `review_pairs.csv` (similarity 80); they are the same question, so the next step would be to set `same_as` to `QB-L-3` on 1(a-ii).

### `qtype`: what the student must do

The engine ranks types, so this label decides everything. One `qtype` is one prepared answer (theory) or one worked method (numericals, programs, proofs): every row with that `qtype` is served by the same preparation.

- Name the task, not the chapter: `he-ne-laser-construction-working`, `fibre-attenuation-numerical`, `c-find-errors-in-code`, `irrotational-scalar-potential`.
- Same method with new numbers, or a new function in the same method, is the same `qtype`. A different method on the same topic is a different `qtype` (`fibre-attenuation-causes` and `fibre-attenuation-numerical`).
- Split compound parts. "State the uncertainty principle and show that an electron cannot exist in the nucleus" (7 marks) is two rows, 3.5 each, each with its own `qtype`. When the paper does not print the split, split the marks evenly.
- Build the type list from the bank, model papers, tutorials, assignments and syllabus first, then label past papers against it. Reuse a `qtype` exactly; a typo makes a new type.
- Text matching is weak on formulas, so the `qtype` carries the maths: two integrals the matcher cannot compare are linked by giving them the same `qtype`.

### `topic`

A short key shared by related types (`fibre-attenuation` covers the causes and the numerical). Keep one `topic` per `qtype`; `validate` warns when a `qtype` has two. `gaps` checks in-portion syllabus rows against non-syllabus/non-hint in-portion rows by `topic` OR `qtype` (including untyped practice rows merged into a syllabus item/type), so give each syllabus line the same `topic` and `qtype` keys the questions on it use. The score treats a part as a `topic` hit (not covered) when only the topic was known.

### `source_type`

| Value | Use it for |
|---|---|
| `paper` | A real past paper (CIE or SEE), any section or year. Needs `exam_kind`, `session`, `q`, `marks`. |
| `assignment` | Questions the current teacher set this term. |
| `hint` | **Specific** exam guarantees from the teacher (≤ 5–6 named topics/questions, e.g. Physics' 5 named derivations: 4/5 = 80% yield). **Never** code a broad scope pointer ("study Labs 5–9", 14 lab programs) as `hint` — in C CIE-2 that flooded 14/16 Tier 1 slots for 1/14 (7%) yield and wrecked Tier 1. Code broad lab/assignment sets under `lab`/`assignment` instead. As a safeguard, the engine also dilutes any single `hint` document tagging `K > hint_cap` (default 5) types by `hint_cap / K`. |
| `qb` | The department question bank, including lists titled "model questions" that the department uses as its bank. |
| `model` | Model question papers (a full paper layout set as a sample). |
| `tutorial` | Tutorial sheets and practice-problem lists. |
| `lab` | Lab manual programs and experiments. |
| `notes` | Questions found only in class notes or slides. |
| `syllabus` | One row per syllabus line of the portion, so that topics no source asks about still enter the ranking. |

The engine scores a past paper as `past_same` when its `exam_kind` equals the target's (a CIE-1 paper for a CIE-1) and `past_other` otherwise (an SEE paper for a CIE-1).

### `session`

Papers: the month of the exam (`2025-12` for a paper sat on 2 Dec 2025). Read the date printed on the paper; if none, use the test schedule.

Other documents: the month the document was issued, when the document or its file metadata shows it (`pdfinfo file.pdf` gives the creation date; a Word file's title often holds a date). An assignment set in September 2026 is `2026-09`. Leave it empty only when nothing shows a date: empty means "existed all along", so a backtest keeps the rows and then raises a leak warning for any covered mark resting solely on undated training rows (regardless of `source_type`). Note your basis in the `note` column.

Two effects to know: rows dated after the target session are never used, and a paper sat in the target session itself is never evidence (it cannot be known before the exam). A bank dated by its current edition drops out of backtests on older papers, which then have little to train on.

### `portion`

Relative to the exam you are preparing for, from the official portion sheet. `out` types are excluded from the ranking and listed separately; `uncertain` types are ranked with an `uncertain_weight` discount (default `0.5x`, configurable in `course.json`) and flagged, so they stay covered in the book without pushing confirmed in-portion repeaters out of Tier 1. Mark past-paper rows too: an old paper's part on a topic now out of portion is `out`. When the target moves to the next test (CIE-1 to CIE-2), mark the rows again for the new portion.

The engine reads only the `portion` column. To keep two targets in one ledger (a CIE and the semester-end exam, whose portion is the whole syllabus), add an extra column such as `portion_see`, and before ranking for the SEE make a copy of the ledger with `portion` taken from it, next to a second course file whose target is the SEE and whose choice rule has one group per unit.

### `same_as`

Set it when two rows are the same question in different words, so the student would write the same answer: the pairs you accept from `review_pairs.csv`, and paper parts that are plainly a bank question reworded. Do not use it for "same method, different question"; that is what a shared `qtype` is for. It only adds links: it cannot undo a link the matcher made.

### `text_quality`

`summary` for rows whose wording is lost (a paper known only from a list of topics). Summary rows are never merged automatically, so link them with `same_as` if you know their source.

## Labelling the real paper after the exam

The score is only honest if the paper is labelled against the types that existed before it, without bending labels to make the ranking look good.

1. The type list was built and frozen with the ranking. Do not add, rename, merge or split a `qtype` for the paper.
2. For each part, ask: would the answer or method already prepared for an existing `qtype` earn the marks? If yes, give the part that `qtype`. If not, give it a new `qtype` (it will score as a topic hit or a miss). Doubtful counts as no.
3. Split compound parts as above. Add `same_as` only when the part is the same question as a training row.
4. List your hesitations: every part where another label was possible, with both options. Report them with the score.
5. If a sub-agent is available, let it label the real paper from the frozen type list without seeing the ranking, and compare its labels with yours.
6. Score from the paper itself (a photo or file), not from anyone's memory of it.

## `course.json`

```json
{
  "course": "26PYC12",
  "target": {"exam_kind": "CIE1", "session": "2026-10"},
  "default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]},
  "papers": {"CIE1-2025": {"choice": {"compulsory": ["1"], "choose": 1, "from": ["2", "3"]}}}
}
```

Only `course` and `target` are required. `default_choice` defaults to "any two of Q1, Q2, Q3". `papers.<doc>.choice` overrides it for one paper (here a C-style paper: Q1 compulsory plus one of Q2, Q3). Keep `course` exactly the same across tests: `--history` matches scorecards by it.

A semester-end paper ("answer one full question from each unit") takes a list of rules, one per unit, naming every question once:

```json
{
  "course": "26PYC12",
  "target": {"exam_kind": "SEE", "session": "2027-02"},
  "default_choice": [
    {"choose": 1, "from": ["1", "2"]},
    {"choose": 1, "from": ["3", "4"]},
    {"choose": 1, "from": ["5", "6"]},
    {"choose": 1, "from": ["7", "8"]},
    {"choose": 1, "from": ["9", "10"]}
  ]
}
```

If a report says the best marks were "not computed", the choice rule does not name the paper's questions: fix `papers.<doc>.choice`. Other keys (`half_life_years` 2.0, `prior_strength` 4, `tier_shares` [0.5, 0.85], `hint_cap` 5, `uncertain_weight` 0.5, `format_weights` `{}`) have tested defaults; leave them unless the target exam has a known format shift (e.g. a computational Maths Quiz where `"format_weights": {"theory": 0.25}` demotes pure definitions from CIE/SEE 2M `(a)`-parts without dropping any type from the full in-portion ledger).

## Commands

### validate

```bash
python scripts/cie.py validate course/ledger.csv
```

Prints `OK: N rows, N documents, N items, N types; N warning(s)` or `FAILED:` with one line per problem (exit 1). Fix every failure. Read every warning: "rows have no qtype" (each becomes its own type), "doc '...' has mixed session values" (non-paper document with inconsistent dates), "paper ... Q... appears N times" (duplicate `(doc, q, part)` — use distinct part labels like `a-i`, `a-ii`), "item merges rows with different qtypes" (a link joined two types; one label is wrong, or the link is), and "qtype is used with N topics".

### match

```bash
python scripts/cie.py match course/ledger.csv --out course/match
```

Links repeats: `verbatim` (same words and numbers), `template` (same words, new numbers), and your `same_as`. Writes `items.csv` (each row's item, type and link) and `review_pairs.csv` (pairs with similar wording that were not merged). Judge every pair in `review_pairs.csv`: if they are the same question, set `same_as` on one row; if not, leave them. Pairs that differ by one key word (petrol and diesel engine) or a negation are put here on purpose. Then run `validate` again.

### backtest

```bash
python scripts/cie.py backtest course/ledger.csv --course course/course.json --holdout CIE1-2025 --out course/backtest-CIE1-2025
```

Ranks blind as if before the held-out paper (only rows dated before it, plus undated rows), freezes that ranking, then scores the paper against it. Writes `ranking.csv` with its `.freeze.json`, `backtest.md` and `backtest.json`, and prints all verdict lines to stdout (both the simpler-order warning when a baseline wins and the full Verdict line with sample size, coverage, and attainable marks). Hold out the latest past paper of the same test. A paper of another exam can be held out too, but then it tests that exam, so say so.

### rank

```bash
python scripts/cie.py rank course/ledger.csv --course course/course.json --out course/CIE1-2026
```

Scores and tiers every in-portion type for the target in `course.json`. Writes `ranking.csv` (`rank, type, tier, score, evidence, n_items, item_ids, topic, unit, portion_flag, signal, example_text`), `ranking.md` (the same, readable, with the source-rate table) and `profile.json`. The `evidence` column names the documents behind each type, such as `past_same: CIE1-2025 (w 0.71); assignment: ASG1; qb: QB`; the book's "asked" line comes from it. **Always run `rank` and `freeze` for every subject — even with no past paper of the target test** (e.g. Soft Skills, Kannada, or a new CIE-2) — so every book can be scored against a frozen ranking afterwards; state that the order rests on priors/other-exam evidence and is low-confidence.

### freeze

```bash
python scripts/cie.py freeze course/CIE1-2026/ranking.csv
python scripts/cie.py freeze --verify course/CIE1-2026/ranking.csv
```

Records the SHA-256 of the ranking in `ranking.csv.freeze.json` with the time, before the exam. `--verify` exits 1 if the file changed. `score` checks it and refuses a changed ranking. Running `rank` into the same folder again overwrites the ranking: freeze again if you re-rank before the exam, and never re-rank into it after.

### gaps

```bash
python scripts/cie.py gaps course/ledger.csv --out course/CIE1-2026
```

Writes `gaps.md`: (a) every type a past paper asked, with its count of distinct in-portion/uncertain practice items outside papers (excluding `syllabus`, `hint`, and `portion=out` rows — only real in-portion worked/practice sources count; format is also computed from non-`out` rows first), flagging drill formats (`numerical`, `output`, `errors`, `program`) below 8 items and types with no practice item at all; (b) in-portion syllabus lines whose `topic` OR `qtype` has no non-syllabus/non-hint in-portion row (including untyped practice rows merged into that syllabus item/type). Write drills for every flagged type (8 to 15 items) and an answer for every lonely syllabus line. `--min-drills 10` raises the bar (must be `>= 1`).

### mock

```bash
python scripts/cie.py mock course/ledger.csv --course course/course.json --ranking course/CIE1-2026/ranking.csv --out course/CIE1-2026
```

Writes `mock_blueprint.csv`: the layout of the latest paper of the target exam strictly before the target session (`session < target.session`; q, part, marks, format, CO, Bloom, unit, sorted deterministically in natural `(q, part, id)` order), each slot filled with a top-ranked type and an example item (preferring non-`out` rows; if a prior paper slot is marked `portion=out`, its stale unit/CO is replaced with the assigned type's unit and CO). Warns on any ranked types absent from training data; exits 1 if no earlier paper of that exam exists or if zero ranked types exist in training data. Turn it into a practice paper; always call it a practice paper, never a predicted paper.

### score (after the exam)

```bash
python scripts/cie.py score course/ledger.csv --course course/course.json --actual CIE1-2026 --ranking course/CIE1-2026/ranking.csv --out course
```

Checks the freeze file (warns if absent, exits 1 if the ranking changed), validates `ranking.csv` and checks sibling `profile.json` for provenance drift (warning if unreadable or if `course`, `target`, `training`, config hyperparameters, prior values, `--history`, or earlier papers disagree with the scoring run), scores the real paper against the frozen ranking, writes `scorecard.md` and `scorecard.json`, and appends one line to `history.jsonl` in the `--out` folder. Keep **one canonical `history.jsonl` per course** at the course root (`course/history.jsonl`, e.g. `data/maths/history.jsonl`): either point `--out` at the course root, or if you pass `--out course/<test>`, append the new line to `course/history.jsonl` and remove `course/<test>/history.jsonl` so the next `rank --history course/history.jsonl` reads every earlier test (re-scoring a paper replaces its line when read).

### Carrying the course folder between chats

```bash
python -m zipfile -c course.zip course
```

Deliver `course.zip` next to the PDF. When the student sends it back, unzip it (`python -m zipfile -e course.zip .`) and carry on.

## Reading a report

`backtest.md` and `scorecard.md` share one layout.

- **Verdict line** (at the top): parts and marks; how many marks the material before the paper covered for the whole sheet, Tier 1 and Tier 1+2; the best marks a student could score under the paper's choice rule answering only covered parts; and how the ranking did against three simple orders. If the ranking lost to the star rule or the document count, a line before it says "A simpler order beat the v2 ranking on this paper" and names the order to use.
- **Hit levels per part:** `verbatim` (same question and same numbers), `reworded` (same question and same answer, wording changed), `new-numbers` (same numerical method or template with new numbers — template matches are never counted as verbatim/reworded), `type` (same non-numerical `qtype`, different wording), `topic` (only the topic was known), `miss`. Covered means `verbatim`, `reworded`, `new-numbers` or `type`. "Matched training id" names the row.
- **Tiers:** types sorted by score; Tier 1 ends near half of the summed scores, Tier 1+2 near 85%, Tier 3 is the rest. A tier never splits a group of types with equal scores, so tiers can be large (physics had 25 of 51 types in Tier 1). The order inside a group of tied types means nothing; present them as equal.
- **Three simple orders,** compared by the area under the coverage curve (average coverage after studying the top 10%, 20%, ... 100% of types): `stars` (the old rule: types from any paper, assignment or hint tied in band 1, then bank, model, tutorial, lab and syllabus tied in band 2, then notes-only tied in band 3 — invariant to CSV row order), `bank_order` (the bank in its own order, then everything else tied as one block), `count` (types found in the most documents first, tied inside equal counts). "Beats" or "loses to" means a gap of more than 0.02; anything closer "ties". Tied types are counted as studied in random order.
- **Source rates (yields):** for each source kind, of the in-portion types it touched, how many the paper asked (when portion applies, earlier papers with zero in-portion parts are skipped, and broad `hint` docs beyond `hint_cap` contribute effective trials matching `rank_types()`'s dilution model). Small counts: read 1/5 as "one paper, five types", not as 20%.
- **Possible leaks:** covered marks that rest only on undated training rows (any `source_type` with empty `session`: bank, model, tutorial, lab, notes, syllabus, assignment, or hint). If any of those documents was written after the paper, coverage is overstated by up to that many marks. Date the documents and run again.
- **In-portion view:** when parts of an older paper are marked out of portion, every metric is shown for all parts and for in-portion parts only.
- **Biggest misses:** largest marks first, with the reason: `type not in ledger`, `topic known, type new`, `type marked out of portion`, `type not in the ranking`, `type in Tier 3`.

What to do with the verdict:
- Ranking beats or ties all three: order the book by tiers.
- The report opens with "A simpler order beat the v2 ranking": order the book by that order and say so. Build it from `ranking.csv`: for `stars`, types whose evidence names a paper (`past_same`, `past_other`), `assignment` or `hint` first, then those with `qb`, `model`, `tutorial`, `lab` or `syllabus`, then notes-only; for `count`, the number of distinct documents named in the evidence, most first.
- The ranking loses only to `bank_order`: the engine does not switch; keep the tiers and state the loss in the reliability paragraph.

## What the score is and is not

The score (0 to 1) combines the measured rate of every source kind behind a type, with past papers weighted down by age (half-life 2 years). It orders study and is checked by backtest. It is not the chance that the type will be asked, and two types with the same score are equal. Coverage in a report means "a row of this type existed before the paper"; the book still has to answer it well. None of this predicts the exact paper.

## `--history` and `--priors`

`--history course/history.jsonl` adds the course's own earlier scorecards to the measured rates: lines for the same `course`, dated before the target session. This is how a course's CIE-1 result informs its CIE-2 ranking, where no earlier CIE-2 paper exists. Before ranking for the next test, set the new target in `course.json` and mark `portion` for the new syllabus:

```bash
python scripts/cie.py rank course/ledger.csv --course course/course.json --history course/history.jsonl --out course/CIE2-2026
```

The file must exist; leave the flag out when there is no history. `backtest` and `score` accept it too.

`--priors FILE` replaces the starting rates. By default the script reads `references/priors.json` (rates measured on eight real MSRIT CIE-1 and CIE-2 papers, Oct & Dec 2026, with counts in `basis`), then its built-in copy of the same values. Leave it alone unless you have measured better rates:

```bash
python scripts/cie.py rank course/ledger.csv --course course/course.json --priors references/priors.json --out course/CIE1-2026
```

## Known limits

- A course has one or two past papers, so every measured rate is a small sample, and every verdict rests on one paper of 9 to 12 parts. Say so wherever you quote a number.
- Many types tie on score; tiers keep tied types together, so Tier 1 can hold half the types.
- Text matching is weak on formulas and maths notation. The `qtype` label carries the maths; check the matcher's links in `items.csv` when a paper part is linked as `verbatim` or `reworded` to a different expression.
- A ranking needs evidence. With no dated material before a paper, the simple orders did as well or better in backtests.
- Signals (`fixed`, `fading`, `new`) need at least three distinct past exam sessions of the target exam (same-session multi-section papers count as one sitting); with fewer, the column says `insufficient data`.
- No OCR, no PDF generation, no web search: the ledger is only as good as your reading of the sources.
