---
name: cie-skill
description: Build exam-ready answer books (PDF) for college internal exams (CIE/IA), mid-terms, unit tests and semester exams from a student's question banks, past papers, model papers, assignments, lab manuals, tutorials, syllabus and class notes. It ranks question types into study tiers from counted evidence, tests that ranking on a past paper before the exam, and scores it against the real paper after. It always starts by asking for the model paper, syllabus and notes. Use this skill whenever a student shares question papers, PYQs, question banks, model questions, assignments, lab programs, lesson plans or class notes and asks to predict the paper, make study material or an answer book, "make the same PDF as before", prepare for a CIE/IA/internal/SEE, or check how close a prediction was, even if they never say "CIE". Covers theory, numerical, programming (C), language (e.g. Kannada) and soft-skills papers. Built from MSRIT (Ramaiah) first-semester exams but applies to any course.
---

# CIE Skill: exam answer books that cover the paper

This skill turns a pile of course material into one PDF **answer book**: every likely question written in exam wording, followed by the answer exactly as it should be written for full marks, with every number and program verified and the class's own diagrams. A small engine, `scripts/cie.py`, orders the book: it keeps every question in a ledger, measures per course which sources actually came in the paper, ranks question types into tiers, tests that ranking blind on a past paper, and scores the real paper afterwards.

Read `references/lessons-log.md` the first time you use this skill in a conversation (the evidence behind every rule), and `references/prediction-engine.md` before Step 3 (how to label the ledger and run every command). Per-course paper patterns are in `references/msrit-patterns.md`.

## What the evidence says (read before planning)

Hand-made books, MSRIT CIE-1, October 2026:

| Exam | Method | Result |
|---|---|---|
| Maths | Shortlist "most likely paper" | 1/12 parts exact. The question bank alone had 5/12 verbatim. |
| Physics | Full-bank coverage | 9/9 parts covered; numericals were tutorial templates with new numbers. |
| C programming | Full-bank answer book | 9/9 on topic, 7 fully answered; 4 of 9 parts had never been asked before. Gap: a 5-snippet "find the errors" part when the bank had 1 example. |
| Mechanical | Teacher's assignment first | 6/6 parts were assignment questions. Last year's paper: 0/6 verbatim. |

The engine on the same four papers: each ranking was built only from material that existed before the exam, frozen with a SHA-256 hash, then scored against the real paper. Source rates for each course came from the other three courses only. Papers print 45 marks; a student answers 30.

| Course | Marks the material covered (of 45) | Tier 1 size | Best marks, Tier 1 only | Tier 1+2 | Against simple orders |
|---|---|---|---|---|---|
| Physics | 45 | 25 of 51 types | 30/30 | 30/30 | beats star rule and bank order, ties document count |
| Maths | 45 | 12 of 39 | 18/30 | 30/30 | beats star rule and bank order, ties document count |
| C | 42.5 | 13 of 57 | 17.5/30 | 27.5/30 | ties star rule and bank order, beats document count |
| Mech | 41.5 | 17 of 66 | 22.5/30 | 30/30 | beats all three |

Four conclusions drive the workflow:
1. **Cover every in-portion type; tiers only order study.** Two 5-mark parts sat in Tier 3 (the C electricity-bill lab program; a maths question found only in the bank), and the two parts nothing covered were small definition or difference parts ("define a lathe"; high-level vs machine language).
2. **Measure each source per course; never assume.** Of the in-portion types last year's paper of the same test touched, the real paper asked 8 of 8 in physics, 5 of 14 in C, 1 of 5 in maths, 1 of 19 in mech. The mech assignment covered all six parts, yet only 8 of its 24 types came.
3. **Drill every question type, not just every topic.** `gaps` flagged C "find the errors" (0 practice items outside papers) before it came as a 5-mark part.
4. **Show the simple orders next to the ranking, and use the simple order when it wins.** Every result above rests on one paper of 9 to 12 parts. On older papers with little dated evidence the simple orders did as well or better. In the one public tool with a frozen test (CBSE Maths 2026) a tuned method scored 32.5% where plain past-paper frequency would have scored 43.3%. No tool predicts exact questions.

## Workflow

Follow these steps in order. Tell the student plainly which steps you could not do (e.g. "no past paper of this test, so the order rests on rates measured on other courses").

### Step 0: Ask for the inputs (always, before anything else)
Start every new course by asking for these in **one short message**, even if the request looks complete. List what you already received and ask only for what is missing; then wait for the reply.

1. **Model question paper(s)**, plus past papers of this test for this course, the last semester-end (SEE) paper and the question bank, if they have them. Last year's paper with the same course code is worth more than many older ones. A college library often keeps an archive of semester-end papers going back years (MSRIT's holds SEE papers from 2014; it has no CIE papers).
2. **Syllabus.** Ideally the official portion for this specific test (e.g. the "CIE-1 syllabus" sheet), not just the full course syllabus.
3. **Notes, if they have them.** Class notes, the teacher's PDFs, PPT slides, Word documents, or photos of handwritten notes and slides. The class's own diagrams and wording come from here.
4. **Anything extra.** Teacher-set assignments, lab programs or tutorials, teacher hints ("assignment questions first"), the exam date and time, and the paper format if known.
5. **The course folder from an earlier test** (`course.zip`), if they have one. This chat cannot remember earlier chats; the folder holds the ledger and the scorecards.

Example:
> To build your answer book, send: (1) the model question paper, plus last year's paper for this course and the question bank if you have them (your library may keep old semester-end papers); (2) the syllabus, ideally the official portion for this test; (3) your notes, if you have any: PDFs, PPTs or photos; (4) anything extra, like the teacher's assignment, lab programs, hints from class, and the exam date; (5) the course.zip I gave you last time, if this course had an earlier test.

If the student says they don't have an item, go ahead with what exists and state the cost in one line (no syllabus → the portion is a guess and is labelled *uncertain portion*; no past paper → nothing to test the order on, so it rests on rates measured on other courses and is low-confidence; no notes → answers use standard textbook content and diagrams, which may not match the class). Ask once; never refuse to start because an item is missing.

### Step 1: Pin down the portion and the format
Ask for the **official portion/syllabus for this specific test** (e.g. a "CIE-1 syllabus" sheet). Never infer the portion from lesson numbers like "L1–L13": in physics that guess put out-of-portion topics at the top and under-rated one that came as a 5-marker. Notes that say "CIE syllabus ends here" can also be wrong (soft skills: last year's paper asked past that line).
- If no official portion exists, use the assignment and notes the student received, and say so.
- A topic you're unsure about is **"uncertain portion"**, a separate label from a low tier. Cover it compactly; never tell the student to skip it on a guess.
- **Compulsory sections can test a general skill from an earlier unit.** Even when the official CIE-2 portion starts at Unit 2, a compulsory reading/passage or application section can test a cross-unit skill from Unit 1 (Soft Skills CIE-2 Section 2 tested critical thinking via an unseen passage after critical thinking was marked out of portion). Keep a compact answering template for any earlier-unit general skill that can appear in a compulsory slot.
- Record the paper format (questions × marks, compulsory question, choice rules); it goes into `course.json`. `references/msrit-patterns.md` has the formats seen so far.

### Step 2: Collect and inventory the sources
Gather what the student sent and note what is missing: question bank / model questions; **teacher-set assignments for this term**; past papers for the **same test** (and other sections' versions); the SEE; tutorials and **lab programs**; lesson plan or syllabus; class notes, slides, teacher documents; textbook pages. Ask about **teacher instructions**: code **specific** exam guarantees (≤ 5–6 named topics, e.g. Physics' 5 derivations: 4/5 hit) as `hint` rows, but **never** code a broad scope list ("study Labs 5–9", 14 lab programs) as `hint` (in C CIE-2 that flooded 14/16 Tier 1 slots for 1/14 yield — code broad lab/assignment sets under `lab`/`assignment` instead).
- Note when each document was issued (printed date, or file metadata such as `pdfinfo`); undated banks raise leak warnings in a backtest.
- Older papers match less the further back they go. A paper from an older scheme is evidence only for the units it shares with this syllabus; mark its other parts out of portion. A folder name or course code is not proof of the course: classify a paper by its questions.

For reading files (scans, docx images, PDF figures) see `references/tooling.md`.

### Step 3: Build the ledger and `course.json`
Set up the working folder as in `references/prediction-engine.md` ("Setup"). If the student sent a course folder, unzip it and add to its ledger instead of starting over.
- Write `course/ledger.csv`: one row per question or sub-part from every source, labelled with `qtype` (what the student must do: one prepared answer or one worked method per `qtype`), `topic`, `source_type`, `session`, `portion` and, for papers, `exam_kind`, `q`, `marks`. Build the type list from the bank, model papers, tutorials, assignments and syllabus first; then label the past papers against it. Split compound parts and their marks.
- Write `course/course.json` with the target exam and the choice rules.
- Check it, and fix every failure:

```bash
python scripts/cie.py validate course/ledger.csv
```

### Step 4: Link repeats

```bash
python scripts/cie.py match course/ledger.csv --out course/match
```

Judge every pair in `course/match/review_pairs.csv`: when the two rows are the same question (the same answer earns the marks), set `same_as` on one of them. Then run `validate` again.

### Step 5: Test the ranking on a past paper
If a past paper of the same test exists, hold out the latest one:

```bash
python scripts/cie.py backtest course/ledger.csv --course course/course.json --holdout CIE1-2025 --out course/backtest-CIE1-2025
```

Read the verdict line at the top of `backtest.md`: coverage, best marks from Tier 1 and Tier 1+2, and the result against the three simple orders. It becomes the book's "How reliable is this" paragraph. If the report opens with "A simpler order beat the v2 ranking", order the book by that order (`prediction-engine.md`, "Reading a report") and say so. Leak warnings mean undated banks: date them if you can and run it again. With no past paper of this test, skip this step and say so in the book.

### Step 6: Rank, freeze, find gaps

```bash
python scripts/cie.py rank course/ledger.csv --course course/course.json --out course/CIE1-2026
python scripts/cie.py freeze course/CIE1-2026/ranking.csv
python scripts/cie.py gaps course/ledger.csv --out course/CIE1-2026
```

- **Run the engine (`ledger.csv` + `rank` + `freeze`) for every subject, even with no earlier paper of the same test** (Soft Skills, Kannada, or a new-portion CIE-2). Without a frozen `ranking.csv`, the book can only be checked by hand afterwards. Skip only `backtest` when no past paper of this test exists; still run `rank` on the built-in priors and any other-exam/notes evidence, freeze it, and state that the order is low-confidence (coverage is the safety net either way).
- **One history file per course:** keep a single `history.jsonl` at the course root (`course/history.jsonl`, e.g. `data/maths/history.jsonl`), never a second copy inside a per-test subfolder (`cie2-2026/history.jsonl`). Pass `--history course/history.jsonl` to `rank` when it exists so every earlier scorecard for that course feeds the next ranking (this matters most for CIE-2/CIE-3/SEE).
- Freeze before the exam, and never re-rank into the frozen folder afterwards: the frozen file is what proves the order was set blind.
- `gaps.md` lists past-paper types with too few practice items (drill formats need 8) and syllabus lines no question covers. Every flagged item gets drills or an answer in the book.
- Optional practice paper: `mock` fills the layout of the latest paper with top-ranked types (`prediction-engine.md`). Always call it a practice paper, never a predicted paper.

### Step 7: Build the bank with coverage, in tier order
Answer **every** in-portion type in `ranking.csv` (Tier 1, then Tier 2, then Tier 3), every syllabus line `gaps.md` reports as having no question, and every uncertain-portion type under that label. Types with equal scores share a tier, and the order inside a tie means nothing: present them as equal.

Tag each answer with its evidence from the ranking's `evidence` column, in plain words (e.g. `Asked: CIE-1 2025 Q2(c); in Assignment 1; in the question bank`). Then add four things a type list misses:
- **Type drills.** Every type `gaps.md` flags, and every drill type in the past papers (write the output, evaluate step by step, find the errors, classify valid/invalid, numerical template), gets **8–15 items**, not one example. For C "find the errors", start from `references/c-error-drills.md`.
- **Difference tables** for every pair of related concepts in the portion (compiler/interpreter, high-level/machine language, while/do-while, ferrous/non-ferrous, getchar/scanf…), even when the bank only asks to "explain" one of them.
- **Modular answers.** Papers join two topics in one 5-marker ("data types + storage classes", "define lathe + working principle"). Keep each answer self-contained and sized so two halves can be combined, and include a short definition for every named machine, law and term.
- **Parameterised templates.** For lab programs and tutorial numericals, solve once with the numbers as named constants and show where new numbers plug in (the electricity-bill slabs changed from 100/100/200 to 200/200/400).
- **Combined-property & 2-mark-ified numericals (Maths CIE & Quiz).** Whenever a chapter has property proofs ($\lambda^m$, $1/\lambda$, $A^T$, $kA$, $A + cI$, trace, det), add 4–5 two-mark numericals combining two properties, including reverse direction (e.g. eigenvalues of $A^3$ given → find eigenvalues of $A$ or $A^T$). For **Maths Quizzes (`5 × 2 = 10M`)**, two real papers (10 parts, 20M) had **0/10 definitions** and **10/10 computational / find-constant / reverse problems**: never hard-delete `marks > 2` rows from the ledger (setters compress/reverse 4–7M QB types like `consistency-lambda` and `eigen-3x3` into 2M); keep the full in-portion ledger, set `"format_weights": {"theory": 0.25}` in `course.json` to demote pure definitions, lead the study sheet with Problem-Solving & 2-Mark-ified Drills, and put definitions in a compact Safety Net appendix. Pack drills into compact tables so the page budget (Final ≤ 30 pp, Cheat ≤ 15 pp) still holds.
- **Mandatory numerical slots (Physics / engineering).** When every question has a guaranteed numerical sub-part (e.g. Physics Part `(c)` = 3M), numerical `qtype`s naturally score below theory derivations in the engine because they lack `qb`, `syllabus` and `hint` rows (in Physics CIE-2 all three real numericals sat in Engine Tier 2). Promote the top in-portion numerical templates into the Cheat Sheet's `★★★` band alongside Tier 1 theory (worked card + compact variant table, staying within Final ≤ 30 pp and Cheat ≤ 15 pp).

For numericals, solve one of each type fully and give final answers for its twins.

### Step 8: Align with what the class was taught
Examiners mark against their own textbook and notes, so:
- **Sources in this order, for answers and diagrams alike:** (1) the class notes and the teacher's material (notes, slides, handouts, lab manual, photos the student sent); (2) the prescribed textbook and other material the student sent; (3) the internet, last, only for what (1) and (2) do not have. Mark any answer or figure taken from outside the student's material with its source.
- **Diagrams come from the class notes.** Crop the figure from the notes and embed it next to the matching answer (see `references/tooling.md`). If it must be redrawn (a blurry photo), the redraw matches the class figure: same parts, labels, symbols, axes, orientation and values. Never a generic or invented figure. Only when the notes have no figure, use the textbook's; only when neither has one, an internet figure or your own schematic, labelled as such.
- **Double-check every diagram before delivery.** Put each one next to its class-notes source and confirm labels, values, arrows and shape match, and that it is the figure for this question. Keep a list: diagram → source file and page → checked. Fix or replace any that differ.
- **Match the textbook's classifications, formulas and wording.** When your version differs from the textbook, the textbook wins.
- **Check the class material for errors** and correct them visibly (e.g. a slide saying metals form anions).
- **Flag assignment questions the notes don't cover** (mech: the thermal plant came as an 8-marker and its answer was from a standard textbook, not the class notes). Ask the student early for the textbook page or slides for those.
- **Follow the teacher's order** if one was given.

### Step 9: Verify everything you can compute
- Every numerical: compute with Python using **the constants printed on the paper**.
- Every C program, "write the output" and "find the error" item: compile and run with `scripts/run_c.sh` (strict flags, timeout for infinite loops); paste real output.
- **gcc is not the examiner.** gcc accepts `$num1` as an identifier (an extension; it is invalid in standard C), compiles `printf("%d", &a)` with only a warning, and silently compiles `while (k <= 3);` into an infinite loop. Answer by the textbook rule, and use the compiler only to confirm.
- Flag undefined behaviour (e.g. `x++ * 2 + --x`): give the answer the examiner expects plus a one-line UB note for the student to write.
- Tutorial typos (unphysical results, unit slips): show the method, give both answers, and tell the student to state the assumption.
- Say where an answer is from standard knowledge rather than the student's notes.

### Step 10: Write and deliver the answer book
Use `assets/template.tex` and its `qa` box (no LaTeX on the machine: write HTML and print it with Edge, `references/tooling.md`; page layout in `references/answer-formats.md`). The student rejected reference-style notes ("I'm studying to score full marks, not to gain knowledge") and cross-references ("see A4"), so every block is:
1. The question **in exam wording**, with its marks, its tier (`\tier{1}`), the uncertain-portion tag (`\unc{}`) if it applies, and a grey line with its evidence.
2. **"Answer:"** followed by the answer exactly as it should be written in the exam: diagram, labelled parts, working, table, program, real output, boxed final answer.
3. **Self-contained**: repeat a figure or table rather than pointing to another block.

Structure:
1. Title, exam date/time, portion, paper format.
2. "How to use this book" box: the format; **How reliable is this**, a short paragraph built from the backtest verdict line (e.g. "Tested blind on last year's CIE-1: the material covered 45 of 45 marks, Tier 1 alone reached 30/30, and this order beat the old star rule; one paper is a small sample"), or, with no backtest, "No past paper of this test existed to test on, so the order rests on rates measured on other courses"; the tier legend; how to write for full marks.
3. Evidence table: each past-paper part → where it came from (the backtest's part-by-part table), or a statement that none existed.
4. Parts in the teacher's order if one was given, else Tier 1, Tier 2, Tier 3, with each type's drill set beside it.
5. Final "order of study" box sized to the time left: Tier 1, then Tier 2, then Tier 3 and uncertain-portion items.

Answer patterns per question type are in `references/answer-formats.md`.

**Two documents per subject** (the student's format since CIE-2, Dec 2026): the Final Sheet above, and a Cheat Sheet that ranks the questions from ★★★★ (near-certain) to ★ (least likely). **The Cheat Sheet is self-contained: every question in it carries its full answer, written as it should be written for full marks.** Never write "Full answer: §x.y", "see the Final Sheet", "explained in the full document" or a key cut off with "...". The student rejected that because it means jumping between two documents. Repeat the answer in both documents. Details: `answer-formats.md`, "Cheat Sheet".

**Concise, point to point, within budget** (the student's rule after the CIE-2 books ran to 45–144 pages): question, then the answer in numbered points sized to the marks; no introductions or extra theory; Final Sheet ≤ 30 pages and Cheat Sheet ≤ 15 pages per subject; dense, clean layout with small diagrams and one plain box per question. Measure pages and words per page before delivering. Rules: `answer-formats.md`, "Length" and "Page layout".

**Visual QA is mandatory:** run `scripts/check_pdf.sh main.tex` and look at every page montage. Fix overlapping labels, clipped figures, overfull boxes, and bitmap (Type 3) fonts. In a local session, do it the way `references/tooling.md` ("Context budget") says: page images fill the context window fast.

**Deliver early, with the course folder.** Copy the PDF to `/mnt/user-data/outputs/` and call `present_files` as soon as it compiles cleanly, then refine; long builds can hit tool-call limits before delivery. Every delivery also includes the course folder, zipped next to the PDF (`python -m zipfile -c course.zip course`): `ledger.csv`, `course.json`, the frozen `ranking.csv` with its `.freeze.json`, and `history.jsonl` when it exists. Tell the student to keep it and send it back for the next test or the scoring; this sandbox forgets everything between chats.

### Step 11: After the exam, score it and update the log
When the student sends the actual paper:
1. Add it to the ledger as `paper` rows, labelled against the **existing** types without bending labels: give a part an existing `qtype` only if the answer or method already prepared for it would earn the marks; otherwise give it a new `qtype`. List your hesitations. If a sub-agent is available, let it label the paper without seeing the ranking. Full rules: `prediction-engine.md`, "Labelling the real paper".
2. Score it against the frozen ranking:

```bash
python scripts/cie.py score course/ledger.csv --course course/course.json --actual CIE1-2026 --ranking course/CIE1-2026/ranking.csv --out course
```

3. Report the verdict line first, then the part-by-part table (hit level, tier, matched source), the biggest misses with their reasons, your labelling hesitations, and the lesson. Be blunt about misses; the student relies on this to calibrate trust.
4. If there is no frozen ranking for this course (not in this conversation, not in the course folder), say so and don't invent a comparison. Add the paper to the ledger anyway, and record its format.
5. Maintain **one `history.jsonl` per course** at the course root (`course/history.jsonl`, e.g. `data/maths/history.jsonl`). `score` appends a line to `<out>/history.jsonl`; if you scored with `--out course/<test>` to keep `scorecard.md` inside a test subfolder, merge the new line into `course/history.jsonl` and delete `course/<test>/history.jsonl` so there is never a split copy. For the next test, set the new target in `course.json`, mark `portion` for the new syllabus, and run `rank --history course/history.jsonl`. Deliver the updated course folder (`course.zip`).
6. Append the result to `references/lessons-log.md` and the format to `references/msrit-patterns.md` if the student is updating the skill.

## Course types
- **Theory and numerical (maths, physics, electronics, mechanical):** Steps 0–11 as written.
- **Programming (C):** "write the output" can appear **twice** for 10M total (C CIE-2 had 3 snippets in Q1.a + 3 in Q3.b = 10M, and 0 "find the errors" parts); keep deep compiled output drills (functions returning `i++`, partial 2-D init, pointer arithmetic, `strncmp`/`strcmp`) alongside error drills. Follow the Teacher's 3-Part Rule (Definition + Syntax + Complete runnable `#include`..`return 0;` program) in **both** the Final Sheet and Cheat Sheet (never strip programs via `strip_prog=True`), and never crowd classic SEE programs (matrix transpose, array sum function, string ops) out of the Cheat Sheet to fit 14 lab programs.
- **Language (e.g. Kannada Kali):** build `ledger.csv` + frozen `ranking.csv` like every other subject. Format: Part A compulsory MCQs (6 × 1) + Part B any 2 of 3 × (6 + 6). Prepare fixed memorisable templates (self-introduction, introduction to Karnataka keeping all factual MCQ lines like `31 jillegaLu`), **12–15 items** (not 8–10, since CIE-2 asks 12 × 0.5M = 6M) with English meaning and a sentence each for adjectives, verbs, plurals, fruits & vegetables; a Match-the-Following Opposites block that keeps **all** non-adjective/verb/adverb pairs (`kattaLe–beLaku`, `meele–keLage`, `kuLituko–nintuko`, `hoogi–banni`, `tago–koDu`) AND **masculine–feminine gender pairs (`linga`)** (`tande–taayi`, `huDuga–huDugi`, `snehita–snehite`, `adhyaapaka–adhyaapaki`) even inside the ≤15-page Cheat Sheet; colloquial spoken imperatives (`tago / tagoLLi`, `kuLituko / nintuko`) alongside textbook roots (`tegedukoLLu`); mixed "Translate & Answer" Qs (Karnataka + Fruits/Vegetables); and jumbled-sentence practice. See `references/msrit-patterns.md` and `references/answer-formats.md`.
- **Soft skills:** build `ledger.csv` + frozen `ranking.csv` like every other subject. Format: Section 1 compulsory MCQs (6 × 1); Section 2 compulsory unseen reading/critical-evaluation passage (2 × 4 — include the 1-page unseen-passage template + 3 current-theme practice passages from `answer-formats.md`); Section 3 **unit-wise OR** (1 of 2 eight-mark L3 questions per unit, not any 2 of 3). Answers name the concept, apply it to the given scenario, add **2–3 one-line workplace example swaps** under every student-framed 8-marker, and end with a conclusion, keeping Final ≤ 30 pp and Cheat ≤ 15 pp.

## Communication rules
- Be direct and honest. Lead with the verdict and the numbers. Quote accuracy only from a backtest or scorecard, with its sample size ("one paper, 11 parts"); never claim a prediction is reliable without one.
- State limits up front: no past papers, unknown format, unconfirmed portion, answers not from their notes.
- Give a study order that fits the hours left, and say what to skip only if it is truly out of portion.
- A practice paper from `mock` is a practice paper, never a predicted paper.
- Patterns were observed in one college, one stream and one year; a different section, cycle or teacher can change them. Re-check with the student's own papers.
- Keep chat replies short; the PDF carries the content.
