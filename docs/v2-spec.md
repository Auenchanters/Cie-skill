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

`validate` fails (exit 1) on: unreadable UTF-8 or malformed CSV, missing/empty/duplicate header columns, missing required column or value, extra columns (unquoted comma in a field) or fewer columns than the header, control characters (`\x00`–`\x1f`, `\x7f`) in headers or metadata columns, empty 0-row ledger, duplicate `id`, whitespace in `id`, unknown `source_type`/`format`/`portion`/`text_quality`, non-numeric or non-finite/non-ASCII `marks` (or paper mark totals `<= 0` or overflowing), a paper row without `exam_kind`/`session`/`q`/`marks`, a non-paper row setting `exam_kind`, bad or non-ASCII `session` format, self-referential or missing `same_as`, or conflicting `source_type` across rows sharing one `doc` / conflicting `exam_kind` or `session` across rows of one `paper`. It warns (exit 0) on: empty `qtype` (count), mixed `session` values across rows of a non-paper `doc`, duplicate `(doc, q, part)` on paper rows, rows merged into one item that carry different `qtype`s, a `qtype` used with two different `topic`s.

## 4. Course config (`course.json`)

```json
{
  "course": "26ESC134",
  "target": {"exam_kind": "CIE1", "session": "2026-10"},
  "default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]},
  "papers": {"CIE1-2025": {"choice": {"compulsory": ["1"], "choose": 1, "from": ["2", "3"]}}},
  "half_life_years": 2.0,
  "prior_strength": 4,
  "tier_shares": [0.5, 0.85],
  "hint_cap": 5,
  "uncertain_weight": 0.5,
  "format_weights": {}
}
```

Only `course` and `target` are required; the rest have these defaults. `papers.<doc>.choice` overrides `default_choice` for that paper. Strict RFC 8259 JSON is enforced (`NaN`/`Infinity` rejected on read and disallowed on write, huge integers overflowing float rejected), unknown keys in top-level `course.json`, `target`, `papers.<doc>`, and choice groups are rejected, string identifiers are stripped (duplicate paper keys after stripping rejected), numeric parameters must be finite non-boolean numbers, and choice rule fields require strict types and internal consistency (`compulsory` and `from` lists of question labels with no duplicates across groups, non-boolean integer `0 <= choose <= len(from)`).

A choice may be one rule object or a list of rule objects, for papers such as the semester-end exam ("one full question from each unit": one `{"choose": 1, "from": [...]}` per unit). Together the rules must name each question of the paper exactly once.

## 5. Matching: rows -> items -> types

**Normalise** text: NFC-recompose then map Unicode superscript/subscript runs (`10⁻³` -> `10^-3`, `x₋₁` -> `x -1`, `A⁻¹` -> `A^-1`, `2³` -> `2^3`) and Unicode math symbols (`≠` -> `not eq`, `∉` -> `not in`, `≥`, `≤`, Greek symbols) *before* NFKD diacritic folding (so negated overlays like `≠`/`∉` are never stripped to `=`/`∈`), preserve C string/char escape sequences (`\n`, `\t`, `\r`, `\0` -> `escnull` inside double-quoted strings with escaped quotes or single-character literals, never spanning prose apostrophes), preserve semantic LaTeX math operators, relations, negations, and Greek symbols (`\sin`, `\tan`, `\det`, `\int`, `\neq`, `\geq`, `\alpha`, `\lambda`, ...) while stripping LaTeX formatting/environment commands (`\frac`, `\left`, `\right`, `\mathrm`, `\begin{...}`, ...), lower-case, fold Unicode minus (`−` -> `-`), curly apostrophes (`’` -> `'`), contractions (`can't`/`can’t` -> `can not`), `non-`/`non ` prefixes (`non-ferrous` == `non ferrous`), and common British/US spellings (`vapour`/`vapor`, `initialised`/`initialized`, `colour`/`color`, etc.), keep signed and leading-dot numbers (`-4`, `- 4`, `2x-4`, `y1-2y2`, `10-4`, `-.5` -> `-0.5`, `.25` -> `0.25` distinct from unsigned forms, while prose dashes like `Unit - 2`/`Part - 1`/`CIE - 2`, `4-stroke`, and `2025-10` stay unsigned), drop leading command words and symmetric leading/trailing diagram/sketch phrases (`with the help of a neat diagram`, `with neat block diagram`, ...), keep a list of the numbers found. A second, *masked* form replaces every number with `#`.

**Similarity** between two rows (0 to 100): `sim = 100 * difflib.SequenceMatcher(None, a_tokens, b_tokens).ratio()` on token lists; `sim_masked` is the same on masked forms (rows with empty token lists never match). Pre-filter pairs using an inverted index on the masked token multiset (`Counter`) with the lossless mathematical upper bound `2 * sum(min(c_a, c_b)) / (len_a + len_b) >= 0.60` so matching stays fast without ever dropping a pair with `sim_masked >= 60` (such as matrices with repeated `#` tokens).

**Relation** of a pair:

| Relation | Rule |
|---|---|
| `verbatim` | `sim >= 90` and the number lists are equal |
| `template` | `sim_masked >= 90` and the number lists differ (same question, new numbers) |
| `near` | `60 <= sim_masked < 90`: not merged; written to `review_pairs.csv` for judgment |
| none | below 60 |

A pair whose negation words differ (`not`, `no`, `never`, `cannot`, `non-`/`non `, or `un-`/`in-`/`im-`/`ir-`/`il-`/`dis-` prefix on a 3+ letter stem such as `unset`/`set`, `unmap`/`map`, excluding non-negation English roots such as `inside`/`side`, `inline`/`line`, `input`/`put`, `inlet`/`let`) is demoted to `near` whatever its score. The 90 threshold follows the cross-year de-duplication rule in arXiv 2506.18710; the negation check follows QDup (arXiv 2301.05150). Rows with `text_quality=summary` on either side are never auto-merged above `near`.

Key-word guard: a pair that would be `verbatim` or `template` is demoted to `near` when, after removing the tokens the two texts share (numbers ignored), both sides still hold a content word (4+ letters, or a 2–3 letter non-stopword technical/content/number word such as `VCR`/`VAR`, `CNC`/`DNC`, `sin`/`tan`, `dt`/`dx`, `one`/`two`, `sum`/`product`, `up`/`down`, `hot`/`cold`), OR when shared content words appear in swapped relative order (`convert decimal to binary` vs `convert binary to decimal`). Real rows "working of a 4 stroke petrol engine" vs "... diesel engine" or "VCR cycle" vs "VAR cycle" score >= 90 and must not merge.

**Items**: connected components over `verbatim`, `template` and `same_as` links. Item id = the smallest row id in the component.

**Types**: the ranking unit. A type's key is its `qtype`; a row with empty `qtype` forms a type keyed `item:<item id>`. All rows of one item belong to one type (if they disagree, the most common non-empty `qtype` wins and `validate` warns).

## 6. Yields and scores

Source kinds for scoring, relative to the target exam: `past_same` (paper, same `exam_kind`), `past_other` (paper, other kind), and each non-paper `source_type` as itself.

**Yield** of kind *k* in a scored paper *P*: of the types that training rows of kind *k* touch, the share that *P* asked (a type hit, section 7). With counts `N_k` (types touched) and `H_k` (of those, asked):

```
pi_k = (H_k + m * pi0_k) / (N_k + m)
```

`m` = `prior_strength` (default 4), `pi0_k` from `priors.json`. Counts are pooled over every earlier paper of the target kind, walking forward in time (each paper scored against only what existed before it). With no earlier paper, `pi_k = pi0_k`.

When portion applies (`rank`, and a backtest or score of the course target), only in-portion types are counted: a type whose training rows are all `portion=out` and paper parts marked `portion=out` are left out of both `N` and `H`. A lab manual or question bank that spans the whole course would otherwise be diluted by types that cannot be asked. Earlier papers whose parts are all `portion=out` (zero overlap with the target syllabus portion) are skipped completely in walk-forward `yields()` so they do not inject phantom zero-hit trials (and are omitted from `papers_used`). Limitation: when an older paper overlaps the current target portion only partially, its remaining in-portion parts are still measured against the current target's portion labels.

When `hint_cap > 0`, `paper_yield()` (during walk-forward pooling) weights each kept `hint`-touched type by `min(1, hint_cap / min_K)` (matching `rank_types()`'s dilution model, clamped `>= H`) and `yields()` caps `history.jsonl` `hint` trials at `max(H, min(N, hint_cap))` so a broad scope list (e.g. 14 lab items) neither double-dilutes nor collapses future specific teacher hints; `scorecard.json` and `history.jsonl` still record raw observed `this_paper_N` and `this_paper_H`.

`--history FILE` adds the course's own earlier scorecards (lines of `history.jsonl` written by `score`) to the pooled counts: each line's `N` and `H` per kind, if the line is dated before the target session, is for this course, and is not a paper the walk-forward already scores. When portion applies (`in_portion_only`), history lines explicitly marked `"in_portion_only": false` are skipped so all-portion counts do not dilute in-portion yields (legacy lines without the key stay compatible). This is how a course's CIE-1 result informs its CIE-2 ranking, where no earlier CIE-2 paper exists to measure on.

**Score** of type *g* for the target exam:

```
p_g = 1 - PRODUCT over evidence e of g of (1 - pi_kind(e) * w_e)
```

Evidence: one factor per non-paper *kind* present in the type (a type with 12 QB rows gets one `qb` factor), and one factor per *paper document* present, with `w = 0.5 ** (age_years / half_life_years)` where age is target session minus paper session (floor 0). For `hint`, if a single hint document tags `K > hint_cap` (default 5) non-excluded types, its per-type weight scales by `hint_cap / K` (preventing a broad 14-item lab scope list from flooding Tier 1 like 5 specific exam guarantees; set `hint_cap: 0` to disable). `w = 1` for other non-paper kinds. When portion applies and a type is marked `uncertain`, its final score is multiplied by `uncertain_weight` (default `0.5`) so uncertain prior-unit topics stay covered without displacing confirmed in-portion repeaters from Tier 1. When `format_weights` is non-empty (default `{}`; each key in `FORMATS`, value in `(0, 1]`), a type whose dominant non-`out` `format` appears in `format_weights` with weight `w < 1.0` has its score multiplied by `w` (logged in `evidence` as `format=<fmt> (x<w>)` and checked in `profile.json` provenance), allowing known format shifts (e.g. computational quizzes demoting `theory` definitions) without dropping types from the ledger. `p_g` is a ranking score checked by backtest, not a promise; reports call it "score".

**Tiers**: sort types by `p` descending (ties: more distinct documents, then earliest ledger row, then key). Tier 1 ends at the edge of a block of equal scores nearest to `tier_shares[0]` of the total score mass (the earlier edge when both are equally near; never before the first block); Tier 2 ends the same way at `tier_shares[1]`; Tier 3 is the rest. A tier never splits a block of equal scores: real rankings hold blocks of 16 tied types, and an alphabetical split moved results more than the verdict margin. Types whose rows are all `portion=out` are excluded from ranking and listed separately; `uncertain` types are ranked and flagged.

**Signals** (only with >= 3 distinct past exam sessions of the target kind, else `insufficient data`; same-session multi-section papers count as one sitting): `fading` (present before, absent from the last 2 sessions), `fixed` (in >= 70% of sessions and not `fading`, so contradictory `fixed, fading` is never emitted), `new` (first seen in the latest session).

## 7. Scoring a paper against a ranking

Each part of the scored paper gets one **hit level** against the training data:

| Level | Rule |
|---|---|
| `verbatim` | same item as a training row with `verbatim` text match, or non-summary `same_as` numerical (no negation difference) with identical non-empty number multiset (`Counter`) |
| `reworded` | same item via `same_as` (non-numerical, zero-number numerical, summary, or negation-differing), wording changed |
| `new-numbers` | same item via `template` or `same_as` numerical with changed numbers, or same `qtype` on a numerical |
| `type` | same type key as a training row (non-numerical), different wording |
| `topic` | same non-empty `topic` as a training row, different type |
| `miss` | none of the above |

"Covered" means `verbatim`, `reworded`, `new-numbers` or `type`. Doubtful is a miss: code never upgrades a level. Every reported `(level, matched_id)` pair reflects the actual relation to that `matched_id` (never attributing `verbatim` to a non-verbatim `same_as` row), and representative ids (`matched`, `example`) are chosen deterministically by `id`, invariant to CSV row order. If a paper part bridges multiple training types, all matched training types are credited symmetrically in yields and budget scoring, and representative selection breaks score-block ties by `(tier, -round(score, 9), verbatim, qtype, id)` — never CSV-dependent `rank`.

Metrics, all by marks unless stated:

- `coverage_all`: covered marks / paper marks, for the whole sheet.
- `coverage_t1`, `coverage_t12`: the same, counting a part only if its type is in Tier 1, or Tier 1+2.
- `verbatim_share`, `reworded_share`, `new_numbers_share`, `type_share`, `topic_only_share`, `miss_share`.
- `attainable`: the best marks a student could score under the paper's choice rule if they could answer exactly the covered parts, for three budgets (Tier 1, Tier 1+2, everything). Computation: marks covered per question; add all `compulsory` questions; add the best `choose` of `from`. Report as marks out of the paper's maximum under that rule.
- `curve`: coverage after studying the top 10%, 20%, ... 100% of types in ranked order, and its area (`auc`).
- per-kind yield table: `N_k`, `H_k`, raw rate, smoothed `pi_k`.
- `leaks`: parts whose matched training item consists only of undated training rows (`session == ""`, regardless of `source_type` — strictly monotone: adding another undated row never clears a leak). An undated document may postdate the paper, which inflates the backtest. List them. Also report the covered marks whose matched training type(s) rest only on undated training rows.
- Ties: every budget-based metric treats tied types as studied in random order (a uniform random `k`-subset of a cut tie block of size `B`). Coverage is linear, so a single type in the cut block has marginal weight `k/B` (and a part bridging `r` types in the cut block has exact hit probability `1 - C(B-r, k)/C(B, k)`). Attainable marks are non-linear (`best_of`), so `attainable` computes the exact expectation `E[best_of(M_q(S))]` over random `k`-of-`B` draws (decomposed additively per choice-rule group via the exact multivariate hypergeometric distribution, avoiding Jensen's inequality bias). This applies to `v2` (equal score), `stars` (equal band), the non-bank tail of `bank_order`, and `count` (equal document count), making `v2`, `stars` and `count` invariant to CSV row order.
- in-portion view: when the scored paper has rows marked `portion=out` (an old paper that covered topics now out of portion), report every metric twice: all parts, and in-portion parts only.

**Baselines**, scored the same way at the same budgets (same number of types as Tier 1 and Tier 1+2):

- `stars`: the v1 rule. Types touched by any paper, assignment or hint tied in band 1, then `qb`/`model`/`tutorial`/`lab`/`syllabus` tied in band 2, then `notes`-only tied in band 3.
- `bank_order`: `qb` types in bank order, then everything else tied in one block.
- `count`: number of distinct documents touching the type, descending (tied inside equal counts).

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

`rank` trains on every row except documents dated after the target session, and except papers dated in the target session itself (a paper sat in the same session cannot be known beforehand; non-paper rows from that session, such as this term's assignment, stay). If no in-portion types remain to rank, `rank` exits 1 without writing an empty `ranking.csv`. `rank`, `backtest` and `score` all accept `--priors` and `--history`. The `evidence` column is human-readable and countable: `past_same: CIE1-2025 (w 0.71); assignment: ASG1; qb`.

`backtest --holdout DOC`: the target becomes DOC's `exam_kind` and `session`. Training = all rows except DOC's own and except any row whose `session` is later than DOC's (rows with empty `session` stay). Yields come only from papers before DOC. If no training types exist to rank, `backtest` exits 1 without writing or freezing an empty `ranking.csv`. Otherwise it ranks, writes and freezes `ranking.csv`, then scores DOC against it (section 7). `portion` is ignored for ranking in a backtest (labels describe the current target) and used only for the in-portion view, unless the holdout is the course target itself (same `exam_kind` and `session`), in which case portion applies exactly as in `rank`.

`score --actual DOC --ranking FILE`: verifies `FILE` exists (exits 2 if missing/unreadable) and verifies `FILE.freeze.json` if present (UTF-8 with optional BOM; warns if absent, exits 1 on mismatch, exits 2 if unreadable), validates `ranking.csv` (strict UTF-8/CSV with non-empty unique headers, exact column count per row, ASCII digits only, non-empty unique types, contiguous ranks `1..N`, rank 1 in Tier 1, tiers in 1..3, finite scores in 0..1, non-increasing scores, non-decreasing tiers, and unsplit tie blocks across tiers), warns if sibling `profile.json` is unreadable/invalid or disagrees on `course`, `target`, `training`, hyperparameters, actual prior values (`yields[k]["prior"]`), `--history`, or earlier papers, then scores DOC's rows against that ranking and the training rows (safely inserting a newline if an existing `history.jsonl` lacks one). Same report as a backtest, titled as a scorecard.

`gaps`: (a) every `qtype` that appears in a paper, with its count of distinct in-portion/uncertain practice items (excluding `paper`, `syllabus`, `hint`, and `portion=out` rows; format computed from non-`out` rows first); flag formats `numerical`, `output`, `errors`, `program` below `--min-drills` (must be `>= 1`, exits 2 otherwise), and any paper type with zero practice items; (b) in-portion `syllabus` rows whose `topic` OR `qtype` has no non-syllabus/non-hint in-portion row (including untyped rows merged into the syllabus row's item/type). Evidence for (a): a C "find the errors" type had one bank example and came as a 5-mark, 5-snippet part.

`mock`: slots = the parts of the latest paper of the target kind strictly before the target session (`session < target.session`; q, part, marks, format, co, bloom, unit), sorted deterministically in natural `(q, part, id)` order. Fails (exit 1) if zero ranked types exist in training data and warns on any unrecognised ranked types. Fill each slot from Tier 1 and Tier 2 types first (a Tier 3 type only when none is left), computing each type's format, unit, CO, and example from non-`out` rows first, preferring a type whose format matches the slot's, then the slot's `unit` (ignored if the prior slot is marked `portion=out`, substituting the assigned type's unit and CO instead of stale out-of-portion metadata), then rank. Output one row per slot with the type, an example item id and text. This is a practice paper, never "the predicted paper".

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

`cie.py` looks for `--priors`, then `../references/priors.json` relative to itself, then falls back to values built in (tested to match `references/priors.json`). The values above were the assumed starting point and are what `tests/fixtures/priors.json` pins. The shipped `references/priors.json` now holds values measured on eight real CIE-1 and CIE-2 papers (Oct & Dec 2026), each with its counts in `basis`.

## 11. Tests (`tests/test_cie.py`)

Unit: normalisation and number extraction; each relation (`verbatim`, `template`, `near`, negation demotion, summary rows); item components with `same_as`; type keys; yield smoothing (hand-computed); score with decay (hand-computed); tier cut-offs; choice-rule `attainable` (compulsory + best-of); future-dated rows excluded from a backtest; freeze and verify; every `validate` failure.

End to end: a synthetic course in `tests/fixtures/` (two past papers, a bank, a tutorial, an assignment, a current-term paper) built so the right answers are known by construction: which parts are exact/type/topic/miss, the yields, the tier of each type, and that v2 beats `bank_order` while the report prints all three baselines. A second fixture where a baseline wins, to prove the report says so.

## 12. Not in this build

Rotating-pair detection (needs 4+ papers), embeddings or any model download, OCR, web search for papers, PDF generation (the existing LaTeX path stays), a class hint pool, a web UI.
