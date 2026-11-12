# CIE skill: prediction engine spec (v2)

Status: build contract. Owner of this file: the orchestrator. Builders implement it; if something here is wrong or ambiguous, say so in your report instead of silently changing the contract.

## 1. What this adds

The existing skill (`cie-skill/`) answers the whole question bank and orders it with stars assigned by hand. This adds a small, tested engine that:

1. keeps every question from every source in one **ledger** (CSV);
2. links repeats in code (verbatim, same template with new numbers, same type);
3. measures, per course, how often each kind of source actually came in the paper (**yields**);
4. gives every question **type** a score and a tier;
5. **backtests** that ranking on a held-out past paper, against simple baselines, before the student trusts it;
6. scores the real paper afterwards with the same code.

Design rules, from the research (`https://claude.ai/artifact/9jrNug3nuGCF4EyXy3eMP7`):

- Coverage stays the product. Tiers order study; nothing in portion is ever dropped.
- Statistics in code; the LLM reads, labels and writes. No number in a report is typed by hand.
- The simplest ranking that wins the backtest is the one used. In the one published rigorous test (CBSE Maths 2026) a tuned method scored 32.5% and plain frequency 43.3%.
- Small data: a course has 1 to 3 past papers. Every rate is shrunk toward a prior and every report states the sample size.
- Never invent a question, a source or a number. Unknown values stay empty with a reason.

## 2. Layout

```
cie-skill/scripts/cie.py           single-file CLI, Python >= 3.9, standard library only
cie-skill/references/priors.json   default yields with provenance
tests/test_cie.py                  pytest (not shipped in the skill zip)
tests/fixtures/                    small synthetic course with known ground truth
data/<course>/ledger.csv           real course data (gitignored: department material)
data/<course>/course.json
docs/v2-spec.md                    this file
```

`cie.py` must run unchanged on Windows, Linux and the claude.ai sandbox: no third-party imports, all file I/O with `encoding="utf-8"`, CSV with `newline=""`, deterministic output (sorted, no timestamps except in freeze files), exit code 0 on success, 1 on a validation failure, 2 on a usage error. Every command prints a short human summary to stdout and writes its files to `--out`.

## 3. Ledger (`ledger.csv`)

One row per question or sub-part, from every source. UTF-8, header row, these columns (extra columns are ignored; column order is free):

| Column | Required | Meaning |
|---|---|---|
| `id` | yes | Unique, stable, no spaces. E.g. `CIE1-2025-1a`, `QB-II-19`, `ASG1-U1C1-Q1`, `TUT-OF-8`. |
| `doc` | yes | Source document id. All rows from one paper/bank/assignment share it. E.g. `CIE1-2025`, `QB`, `ASG1`. |
| `source_type` | yes | One of `paper`, `assignment`, `hint`, `qb`, `model`, `tutorial`, `lab`, `notes`, `syllabus`. |
| `exam_kind` | papers | `CIE1`, `CIE2`, `CIE3`, `SEE` (free string, compared exactly). Empty for non-papers. |
| `session` | papers | `YYYY-MM` of the exam. For non-paper documents: the term they were issued in, if known (an assignment set in Oct 2026 is `2026-10`); empty means "existed all along". |
| `q` | papers | Question label that choice rules refer to: `1`, `2`, `3`. |
| `part` | no | `a`, `b`, `c-i`. A compound part (two topics in one 5-marker) is two rows with the marks split. |
| `marks` | papers | Number. Optional elsewhere. |
| `unit` | no | Syllabus unit. |
| `topic` | recommended | Consistent short key, e.g. `he-ne-laser`. |
| `qtype` | recommended | The question type: what the student must *do*, kebab-case, e.g. `he-ne-laser-construction-working`, `fibre-attenuation-numerical`. Same method with new numbers or a new function = same `qtype`. |
| `format` | no | One of `theory`, `derivation`, `numerical`, `program`, `output`, `errors`, `diagram`, `differentiate`, `short`, `other`. |
| `co`, `bloom` | no | As printed on the paper (`CO1`, `L2`). |
| `portion` | no | `in` (default), `out`, `uncertain`: relative to the **target** exam. |
| `same_as` | no | `id` of another row that is the same question. This is how a human or LLM judgment enters; it overrides text matching. |
| `text_quality` | no | `verbatim` (default) or `summary` when only a paraphrase of the question survives. |
| `text` | yes | The question text. |

`validate` fails (exit 1) on: missing required column or value, duplicate `id`, unknown `source_type`/`format`/`portion`, non-numeric `marks`, a paper row without `exam_kind`/`session`/`q`/`marks`, bad `session` format, `same_as` pointing at a missing id. It warns (exit 0) on: empty `qtype` (count), rows merged into one item that carry different `qtype`s, a `qtype` used with two different `topic`s.

## 4. Course config (`course.json`)

```json
{
  "course": "26ESC134",
  "target": {"exam_kind": "CIE1", "session": "2026-10"},
  "default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]},
  "papers": {"CIE1-2025": {"choice": {"compulsory": ["1"], "choose": 1, "from": ["2", "3"]}}},
  "half_life_years": 2.0,
  "prior_strength": 4,
  "tier_shares": [0.5, 0.85]
}
```

Only `course` and `target` are required; the rest have these defaults. `papers.<doc>.choice` overrides `default_choice` for that paper.

A choice may be one rule object or a list of rule objects, for papers such as the semester-end exam ("one full question from each unit": one `{"choose": 1, "from": [...]}` per unit). Together the rules must name each question of the paper exactly once.

## 5. Matching: rows -> items -> types

**Normalise** text: lower-case, strip LaTeX commands and punctuation, collapse whitespace, drop leading command words (`explain`, `define`, `with a neat sketch`, ...), keep a list of the numbers found. A second, *masked* form replaces every number with `#`.

**Similarity** between two rows (0 to 100): `sim = 100 * difflib.SequenceMatcher(None, a_tokens, b_tokens).ratio()` on token lists; `sim_masked` is the same on masked forms. Pre-filter pairs by token-set Jaccard >= 0.3 so the quadratic pass stays fast.

**Relation** of a pair:

| Relation | Rule |
|---|---|
| `verbatim` | `sim >= 90` and the number lists are equal |
| `template` | `sim_masked >= 90` and the number lists differ (same question, new numbers) |
| `near` | `60 <= sim_masked < 90`: not merged; written to `review_pairs.csv` for judgment |
| none | below 60 |

A pair whose negation words differ (`not`, `no`, `never`, `cannot`, `non-`, `in-`/`un-` prefix on the same stem) is demoted to `near` whatever its score. The 90 threshold follows the cross-year de-duplication rule in arXiv 2506.18710; the negation check follows QDup (arXiv 2301.05150). Rows with `text_quality=summary` on either side are never auto-merged above `near`.

Key-word guard: a pair that would be `verbatim` or `template` is demoted to `near` when, after removing the tokens the two texts share (numbers ignored), both sides still hold a word of four or more letters. Real rows "working of a 4 stroke petrol engine" and "... 4 stroke diesel engine" score 90 and must not merge.

**Items**: connected components over `verbatim`, `template` and `same_as` links. Item id = the smallest row id in the component.

**Types**: the ranking unit. A type's key is its `qtype`; a row with empty `qtype` forms a type keyed `item:<item id>`. All rows of one item belong to one type (if they disagree, the most common non-empty `qtype` wins and `validate` warns).

## 6. Yields and scores

Source kinds for scoring, relative to the target exam: `past_same` (paper, same `exam_kind`), `past_other` (paper, other kind), and each non-paper `source_type` as itself.

**Yield** of kind *k* in a scored paper *P*: of the types that training rows of kind *k* touch, the share that *P* asked (a type hit, section 7). With counts `N_k` (types touched) and `H_k` (of those, asked):

```
pi_k = (H_k + m * pi0_k) / (N_k + m)
```

`m` = `prior_strength` (default 4), `pi0_k` from `priors.json`. Counts are pooled over every earlier paper of the target kind, walking forward in time (each paper scored against only what existed before it). With no earlier paper, `pi_k = pi0_k`.

When portion applies (`rank`, and a backtest or score of the course target), only in-portion types are counted: a type whose training rows are all `portion=out` is left out of both `N` and `H`. A lab manual or question bank that spans the whole course would otherwise be diluted by types that cannot be asked.

`--history FILE` adds the course's own earlier scorecards (lines of `history.jsonl` written by `score`) to the pooled counts: each line's `N` and `H` per kind, if the line is dated before the target session, is for this course, and is not a paper the walk-forward already scores. This is how a course's CIE-1 result informs its CIE-2 ranking, where no earlier CIE-2 paper exists to measure on.

**Score** of type *g* for the target exam:

```
p_g = 1 - PRODUCT over evidence e of g of (1 - pi_kind(e) * w_e)
```

Evidence: one factor per non-paper *kind* present in the type (a type with 12 QB rows gets one `qb` factor), and one factor per *paper document* present, with `w = 0.5 ** (age_years / half_life_years)` where age is target session minus paper session (floor 0). `w = 1` for non-paper kinds. `p_g` is a ranking score checked by backtest, not a promise; reports call it "score".

**Tiers**: sort types by `p` descending (ties: more distinct documents, then earliest ledger row, then key). Tier 1 ends at the edge of a block of equal scores nearest to `tier_shares[0]` of the total score mass (the earlier edge when both are equally near; never before the first block); Tier 2 ends the same way at `tier_shares[1]`; Tier 3 is the rest. A tier never splits a block of equal scores: real rankings hold blocks of 16 tied types, and an alphabetical split moved results more than the verdict margin. Types whose rows are all `portion=out` are excluded from ranking and listed separately; `uncertain` types are ranked and flagged.

**Signals** (only with >= 3 papers of the target kind, else `insufficient data`): `fixed` (in >= 70% of them), `fading` (present before, absent from the last 2), `new` (first seen in the latest paper).

## 7. Scoring a paper against a ranking

Each part of the scored paper gets one **hit level** against the training data:

| Level | Rule |
|---|---|
| `exact` | the part's row is in the same item as a training row (`verbatim`, `template` or `same_as`) |
| `type` | same type key as a training row |
| `topic` | same non-empty `topic` as a training row, different type |
| `miss` | none of the above |

"Covered" means `exact` or `type`. Doubtful is a miss: code never upgrades a level.

Metrics, all by marks unless stated:

- `coverage_all`: covered marks / paper marks, for the whole sheet.
- `coverage_t1`, `coverage_t12`: the same, counting a part only if its type is in Tier 1, or Tier 1+2.
- `exact_share`, `topic_only_share`, `miss_share`.
- `attainable`: the best marks a student could score under the paper's choice rule if they could answer exactly the covered parts, for three budgets (Tier 1, Tier 1+2, everything). Computation: marks covered per question; add all `compulsory` questions; add the best `choose` of `from`. Report as marks out of the paper's maximum under that rule.
- `curve`: coverage after studying the top 10%, 20%, ... 100% of types in ranked order, and its area (`auc`).
- per-kind yield table: `N_k`, `H_k`, raw rate, smoothed `pi_k`.
- `leaks`: parts whose `exact` match is a `qb`/`model`/`tutorial` row with an empty `session`. The bank may postdate the paper, which inflates the backtest. List them. Also report the covered marks (exact or type) that rest only on undated `qb`/`model`/`tutorial` rows.
- Ties: every budget-based metric treats tied types as studied in random order. At a budget of n types, a tie block cut by the budget gives each of its B types weight k/B (k of them fit). This applies to `v2` (equal score) and `count` (equal document count).
- in-portion view: when the scored paper has rows marked `portion=out` (an old paper that covered topics now out of portion), report every metric twice: all parts, and in-portion parts only.

**Baselines**, scored the same way at the same budgets (same number of types as Tier 1 and Tier 1+2):

- `stars`: the v1 rule. Types touched by any paper or assignment first, then `qb`/`model`/`tutorial`/`lab`/`syllabus`, then `notes`-only; original ledger order inside each band.
- `bank_order`: `qb` types in ledger order, then everything else in ledger order.
- `count`: number of distinct documents touching the type, descending.

Verdict line: v2 "wins" a baseline if its `auc` is higher by more than 0.02, "ties" within 0.02, else "loses". If it loses to `stars` or `count`, the report says so in its first line and recommends the simpler order.

## 8. Commands

```
python cie.py validate LEDGER
python cie.py match    LEDGER --out DIR
        -> items.csv (id, item, type, relation, matched_to, sim), review_pairs.csv (id_a, id_b, sim, sim_masked, reason, text_a, text_b)
python cie.py rank     LEDGER --course COURSE.json --out DIR [--priors priors.json]
        -> ranking.csv (rank, type, tier, score, evidence, n_items, item_ids, topic, unit, portion_flag, signal, example_text)
           ranking.md (the same, readable, with the yield table and sample sizes)
           profile.json (yields: N, H, raw, smoothed, prior; papers used)
python cie.py freeze   FILE
        -> FILE.freeze.json {sha256, utc, file}; `freeze --verify FILE` exits 1 on mismatch
python cie.py backtest LEDGER --course COURSE.json --holdout DOC --out DIR
        -> ranking.csv (+freeze), backtest.json, backtest.md
python cie.py score    LEDGER --course COURSE.json --actual DOC --ranking ranking.csv --out DIR
        -> scorecard.json, scorecard.md; appends one line to history.jsonl in DIR
python cie.py gaps     LEDGER --out DIR [--min-drills 8]
        -> gaps.md
python cie.py mock     LEDGER --course COURSE.json --ranking ranking.csv --out DIR
        -> mock_blueprint.csv
```

`rank` trains on every row except documents dated after the target session, and except papers dated in the target session itself (a paper sat in the same session cannot be known beforehand; non-paper rows from that session, such as this term's assignment, stay). `rank`, `backtest` and `score` all accept `--priors` and `--history`. The `evidence` column is human-readable and countable: `past_same: CIE1-2025 (w 0.71); assignment: ASG1; qb`.

`backtest --holdout DOC`: the target becomes DOC's `exam_kind` and `session`. Training = all rows except DOC's own and except any row whose `session` is later than DOC's (rows with empty `session` stay). Yields come only from papers before DOC. It ranks, writes and freezes `ranking.csv`, then scores DOC against it (section 7). `portion` is ignored for ranking in a backtest (labels describe the current target) and used only for the in-portion view, unless the holdout is the course target itself (same `exam_kind` and `session`), in which case portion applies exactly as in `rank`.

`score --actual DOC --ranking FILE`: verifies `FILE.freeze.json` if present (warns if absent, exits 1 on mismatch), then scores DOC's rows against that ranking and the training rows. Same report as a backtest, titled as a scorecard.

`gaps`: (a) every `qtype` that appears in a paper, with its count of distinct non-paper items; flag formats `numerical`, `output`, `errors`, `program` below `--min-drills`, and any paper type with zero bank items; (b) `syllabus` rows whose `topic` has no other in-portion row. Evidence for (a): a C "find the errors" type had one bank example and came as a 5-mark, 5-snippet part.

`mock`: slots = the parts of the latest paper of the target kind (q, part, marks, format, co, bloom, unit). Fill each slot from Tier 1 and Tier 2 types first (a Tier 3 type only when none is left), preferring a type whose most common `format` matches the slot's, then the slot's `unit`, then rank. Output one row per slot with the type, an example item id and text. This is a practice paper, never "the predicted paper".

## 9. Reports

`backtest.md` and `scorecard.md` share one layout:

1. One verdict line: coverage for the whole sheet, Tier 1 and Tier 1+2, attainable marks, and the baseline verdicts. Sample size stated ("1 held-out paper, 6 parts, 30 marks").
2. Part-by-part table: q, part, marks, hit level, matched training id, type, tier, score.
3. Yield table per source kind.
4. Baseline comparison table.
5. Leak warnings and in-portion view, when they apply.
6. Biggest misses, largest marks first, each with the reason the code can state (`type not in ledger`, `type in Tier 3`, `topic known, type new`).

## 10. `priors.json`

```json
{
  "_note": "Type-level yields: P(type asked | type touched by this source kind). Replace assumed values with measured ones as scorecards accumulate.",
  "yields": {
    "assignment": {"pi0": 0.45, "basis": "assumed"},
    "hint":       {"pi0": 0.60, "basis": "assumed"},
    "past_same":  {"pi0": 0.45, "basis": "assumed"},
    "past_other": {"pi0": 0.15, "basis": "assumed"},
    "tutorial":   {"pi0": 0.15, "basis": "assumed"},
    "lab":        {"pi0": 0.15, "basis": "assumed"},
    "qb":         {"pi0": 0.10, "basis": "assumed"},
    "model":      {"pi0": 0.10, "basis": "assumed"},
    "notes":      {"pi0": 0.05, "basis": "assumed"},
    "syllabus":   {"pi0": 0.05, "basis": "assumed"}
  }
}
```

`cie.py` looks for `--priors`, then `../references/priors.json` relative to itself, then falls back to values built in. The values above were the assumed starting point and are what `tests/fixtures/priors.json` pins. The shipped `references/priors.json` now holds values measured on four real CIE-1 papers (Oct 2026), each with its counts in `basis`.

## 11. Tests (`tests/test_cie.py`)

Unit: normalisation and number extraction; each relation (`verbatim`, `template`, `near`, negation demotion, summary rows); item components with `same_as`; type keys; yield smoothing (hand-computed); score with decay (hand-computed); tier cut-offs; choice-rule `attainable` (compulsory + best-of); future-dated rows excluded from a backtest; freeze and verify; every `validate` failure.

End to end: a synthetic course in `tests/fixtures/` (two past papers, a bank, a tutorial, an assignment, a current-term paper) built so the right answers are known by construction: which parts are exact/type/topic/miss, the yields, the tier of each type, and that v2 beats `bank_order` while the report prints all three baselines. A second fixture where a baseline wins, to prove the report says so.

## 12. Not in this build

Rotating-pair detection (needs 4+ papers), embeddings or any model download, OCR, web search for papers, PDF generation (the existing LaTeX path stays), a class hint pool, a web UI.
