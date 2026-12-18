# CIE Skill

A [Claude skill](https://support.claude.com/en/articles/12512180-using-skills-in-claude) that turns course material into a **PDF answer book** for a college exam (CIE, mid-term or semester-end), orders it by evidence, tests that order on a past paper before the exam, and scores it against the real paper afterwards.

Built and tested at Ramaiah Institute of Technology (MSRIT), Bengaluru, first semester, 2026-27. It works for any course; the MSRIT patterns are a head start.

> This repository is private. The links and clone commands below work only for people with access.

## What it does

1. **Answers everything in the portion.** Every question type is written in exam wording with its marks, then the answer as you should write it, with the class's own diagrams. Programs are compiled and numericals are computed.
2. **Orders the book by counted evidence.** Every question from every source goes into one list (the ledger). A small program, `cie-skill/scripts/cie.py`, links repeats, measures how often each kind of source actually came in the paper for that course, and ranks question types into Tier 1, 2 and 3.
3. **Tests the order before you trust it.** The ranking is run blind on a past paper and compared with three simple orders. If a simple order wins, the book uses it and says so.
4. **Scores itself after the exam.** The order is frozen with a hash beforehand, then scored part by part against the real paper. That score feeds the next test's ranking.

It does not predict the exact paper. No tool found does.

## Results on real papers

Every ranking below was built only from material that existed before the exam.

**CIE-1, October 2026** (45 marks printed, 30 answered; 1 paper per course; source rates taken from the other three courses):

| Course | Parts | Marks the material covered (of 45) | Best marks, Tier 1 only | Tier 1 + 2 | Against simple orders |
|---|---|---|---|---|---|
| Physics | 11 | 45 | 30 of 30 | 30 of 30 | beats two, ties one |
| Maths | 12 | 45 | 18 of 30 | 30 of 30 | beats two, ties one |
| C programming | 11 | 42.5 | 17.5 of 30 | 27.5 of 30 | ties two, beats one |
| Mechanical | 9 | 41.5 | 22.5 of 30 | 30 of 30 | beats all three |

**CIE-2, December 2026** (all 6 first-semester subjects; 1 paper per course; core 4 scored against SHA-256 frozen pre-exam rankings with CIE-1 `--history`, blind subagents agreed 100% on labels; 45 marks printed / 30 answered for core 4; Soft Skills 46/30; Kannada 42/30):

| Course | Parts | Final Sheet coverage | Cheat Sheet coverage | Engine Tier 1 (attainable) | Engine Tier 1 + 2 | Frozen v2 AUC vs simple orders *(exam-day strict / post-fix tie-blocked `stars`)* |
|---|---|---|---|---|---|---|
| Mechanical (`26ESC134`) | 7 *(6 printed)* | **45/45 (100%)** | **45/45 (100%)** | 90% (**30/30**) | 100% (**30/30**) | **0.926** — beats all three (`count` 0.889, `stars` 0.840 / 0.668, `bank_order` 0.840 / 0.559) |
| Physics (`26PYC12`) | 10 *(9 printed)* | **45/45 (100%)** | **45/45 (100%)** | 74% (24/30) | 100% (**30/30**) | **0.868** — beats `stars` (0.807 / 0.715) & `bank_order` (0.709 / 0.695), ties `count` (0.854) |
| Maths (`26MAC11`) | 12 | **43/45 (96%)** | **43/45 (96%)** | 80% (28/30) | 96% (**30/30**) | **0.825** — beats `stars` (0.800 / 0.732) & `bank_order` (0.602), ties `count` (0.826) |
| C (`26PSCCS14`) | 14 *(9 printed)* | **45/45 (100%)** | 35/45 (78%, 25/30) | **22% (10/30)** | 65% (21.67/30) | **0.619 — LOST** to `count` (0.717) & exam-day strict `stars` (0.644); ties post-fix tie-blocked `stars` (0.631) *(14-lab hint flood; counterfactual post-fix re-rank: 0.678, beats tie-blocked `stars`, still loses to `count`)* |
| Kannada (`26HSCP16K`) | 12 | 39/42 (93% strict) | 36.5/42 (87% strict, 29/30) | *(no frozen ranking)* | — | Manual audit (missing colloquial `tagoLLi` + 3 trimmed opposite pairs) |
| Soft Skills (`26HSCP15`) | 12 | 38/46 (83%, 22/30) | 38/46 (83%, 22/30) | *(no frozen ranking)* | — | Manual audit (100% syllabus marks; missed 8M compulsory unseen passage) |

**Semester-end, February 2026** (last year's papers for the same courses; 1 paper per course; 200 marks printed, 100 answered, one question per unit):

| Course | Parts | Marks the material covered (of 200) | Best marks, everything | Tier 1 only | Tier 1 + 2 |
|---|---|---|---|---|---|
| Mechanical | 33 | 181 | 95 of 100 | 61 | 88 |
| C programming | 41 | 164 | 96 of 100 | 55 | 80 |
| Physics | 35 | 157 | 91 of 100 | 56 | 68 |
| Maths | 40 | 40 | 26 of 100 | 18 | 24 |

How to read these:

- **Coverage is the product.** The book answers every tier; tiers only set the study order. Two 5-mark CIE parts sat in Tier 3.
- **Tier 1 alone is not enough.** Plan to study through Tier 2.
- **Maths was the first paper of a new syllabus**, so old papers could not predict it. Two months later, with that paper as evidence, the make-up reached 94 of 100 from Tier 1 + 2.
- **For semester-end papers a plain count of past papers is as good as the ranking** in three of four courses. Across all 12 benchmark exams under strict leave-one-course-out priors (`LOOCV-8`, Mean AUC `0.6982`), `v2` is `11W / 1T / 0L` against tie-blocked `stars`, `2W / 8T / 2L` against `count`, and `12W / 0T / 0L` against `bank_order` (`12W / 0T / 0L` vs `stars` under in-sample shipped priors, Mean AUC `0.7001`).
- **Each result rests on one paper per course (7–14 parts for CIE, 33–41 parts for SEE).** The physics and mech semester-end rows are likely slightly optimistic: their labellers saw the held-out paper's text before fixing the question types.

The full evidence, including what went wrong, is in [`cie-skill/references/lessons-log.md`](cie-skill/references/lessons-log.md).

## Install

**claude.ai or the Claude desktop app**

1. In Settings, turn on **Code execution and file creation**.
2. Open the Skills settings and click **Upload skill**.
3. Choose [`dist/cie-skill.zip`](dist/cie-skill.zip) as it is (do not unzip), and switch the skill on.

**Claude Code**

```bash
git clone https://github.com/Auenchanters/CIE_skill.git
mkdir -p ~/.claude/skills
cp -r CIE_skill/cie-skill ~/.claude/skills/
```

On Windows, copy the `cie-skill` folder into `%USERPROFILE%\.claude\skills\`. Claude Code runs on your machine, so it needs Python 3 with Pillow, `pdflatex` (with tcolorbox, listings and tikz), poppler-utils and `gcc`. claude.ai already has these.

## Use

Start a chat and say what you need:

> Use the CIE skill to make an answer book for Programming in C, CIE-2 on 5 Dec.

Claude asks for the items below. Send what you have; it works with less and says what that costs.

| What | Why |
|---|---|
| Model paper, past papers of this test, last year's semester-end paper, the question bank | Shows the format and gives the ranking a paper to be tested on |
| The official portion for this test | Keeps out-of-portion topics out |
| Your notes, slides or photos | Answers use your class's diagrams and wording |
| Assignments, lab programs, tutorials, teacher hints, exam date | This term's assignment covered the whole mechanical CIE-1 |
| `course.zip` from an earlier test | Claude forgets between chats; this holds the ledger and past scores |

You get the PDF answer book and an updated `course.zip`. After the exam, send a photo of the real paper with the `course.zip` to get the scorecard.

You never run commands yourself; running the ranking program is Claude's job.

## Repository layout

```
cie-skill/                     the skill (what gets uploaded)
  SKILL.md                     the workflow Claude follows
  scripts/cie.py               the ranking program (Python standard library only)
  scripts/                     also: check_pdf.sh, run_c.sh, extract_figures.py
  references/
    prediction-engine.md       how to label the ledger and run every command
    priors.json                source rates measured on eight real CIE-1 & CIE-2 papers
    lessons-log.md             scoreboards and 71 lessons from real papers
    msrit-patterns.md          paper formats, real papers, the library archive
    answer-formats.md, c-error-drills.md, tooling.md
  assets/template.tex          answer-book LaTeX template
tests/                         103 tests (`test_cie.py` & `test_helpers.py`: unit, end-to-end, red-team, packaging & helper tests)
docs/v2-spec.md                the ranking program's specification
dist/cie-skill.zip             the upload package (also as .skill)
tools/package.py               rebuilds dist/
```

`data/` and `Old papers/` are ignored by git: they hold real department papers, the course ledgers and the college's paper archive, and stay on the student's machine.

### Finding a paper or question locally

Start at [data/INDEX.md](data/INDEX.md) on the course machine. [The library guide](docs/library.md) covers installation, source locations, import, search, OCR limitations, PDF builds and reproducible benchmarks.

```powershell
python tools/library.py sync
python tools/library.py find MCIDE12 --area archive --role paper
python tools/library.py find "vapour compression" --content --subject mech --role source
python tools/library.py verify
```

## Develop

```bash
python -m pytest tests -q        # run the tests (Python 3.9+ and pytest)
python tools/package.py          # rebuild dist/ after editing cie-skill/
```

After a scored exam, add the result to `references/lessons-log.md`, rebuild, and re-upload the zip.

## Status

- Done: the ranking program (`cie.py` with exact hypergeometric attainable expectation, broad-hint dilution `hint_cap=5` aligned across ranking and yields, `uncertain_weight=0.5`, tie-blocked permutation-invariant baselines, monotone all-source undated leak detection, disjoint-portion earlier-paper skipping, strict RFC 8259 JSON/CSV/ranking validation, lossless inverted-index matcher, fixed `gaps`/`mock`, provenance checks), hardened helper scripts & LF/Unix-mode packager, **103 automated tests**, full end-to-end CIE-2 answer books + cheat sheets across all 6 subjects (Dec 2026), blind backtests on 4 CIE-1 + 4 SEE papers (in-sample & strict LOOCV-8), and post-exam frozen scorecards on all 6 CIE-2 papers.
- Next: CIE-3 / SEE preparation using accumulated two-exam `history.jsonl` per course; add frozen ledgers for Soft Skills and Kannada ahead of CIE-3/SEE.
- Not verified: the edited LaTeX template has not been compiled (CIE-2 books used HTML → Edge PDF); tested on Python 3.10+ on Windows.

## Limits

- Patterns come from one stream (AI&DS, physics cycle) in one semester. Other sections and teachers can differ.
- A course has one to five past papers, so every measured rate is a small sample.
- Many question types tie on score, so tiers can be large.
- Text matching is weak on formulas; in maths, Claude's labels carry the question types.
- Where notes do not cover something, answers use standard textbook content and say so.
