# Lessons log (evidence behind the rules)

Source: MSRIT (Ramaiah Institute of Technology) first semester, CIE-1, 27–29 Oct 2026. AI&DS (CSE stream), physics cycle. One student's papers; other sections and cycles may differ.

## Scoreboard

| Exam | Method used | Result |
|---|---|---|
| Maths 26MAC11 (27 Oct) | Shortlist "most likely paper" from QB + model papers | **1/12** parts exact from the mock; ~9/12 question types covered. The question bank had **5/12 verbatim** (+2 variants), the same rate as the previous year's CIE-1 (5/12). Model papers contributed 1/12. The strongest pick (in 4 sources) did not appear. |
| Physics 26PYC12 (28 Oct) | Full-bank coverage (all model Qs + all tutorials) | **9/9** parts covered. Corrected against the real paper (Nov 2026): this row first said all 6 theory parts were verbatim or near-verbatim and 6/9 repeated last year's CIE-1 almost word for word, which was slightly generous. 2(a) joins "State and explain Heisenberg's uncertainty principle" (3.5 marks, never mentioned here) to "electron not in nucleus", and the holography part adds "using amplitude division method", which no bank question names. Word for word or nearly from last year's CIE-1: 1(a), 1(b), 3(a), 3(b); 6/9 holds only if the half-repeated 2(a) and the 3(c) template are counted. All 3 numericals were tutorial templates with **new numbers** (0 verbatim). |
| C 26PSCCS14 (29 Oct) | Full-bank answer book (36 pp), every program and output run with gcc | **9/9** parts on topic. Near-verbatim: 5 (identifier rules + classify; switch calculator; compiler vs interpreter; storage classes; while vs do-while). Same template, new numbers: 2 (evaluate expressions step by step; electricity bill with slabs 200/200/400 instead of the lab's 100/100/200). Partial: 2 (high-level vs machine language existed only as prose, not a difference table; **"find the errors" had 5 snippets, the book had 1 example**). **4/9 parts were ★★** (never asked before: getchar/putchar program, data types, HLL vs MLL, electricity-bill lab). "Structure of a C program", in all 3 past papers, did **not** come. ★★★-only study reaches ~22/30; ★★★ + ★★ reaches 30/30 (by choosing Q3). |
| Mech 26ESC134 (29 Oct) | Assignment-first bank, class figures, last year's paper solved as "Part 0" | **6/6** parts covered, **all 6 are Assignment-1 questions** (★★★). 2 word for word (role of ME in manufacturing and marine sectors; ferrous vs non-ferrous), 4 reworded (hydro plant; thermal plant + 2 adv/disadv; define lathe + working principle; sketch two lathe operations). Last year's CIE-1: **0/6 verbatim**, 2/6 same topic. Drilling and milling, promoted to ★★★ only because last year asked them: **0 marks**. CNC/3D printing (uncertain portion): not asked. ★★★-only study reaches 30/30. |
| Kannada Kali 26HSCP16K (28 Oct) | No book was made in this project | Not scored. Format recorded in `msrit-patterns.md`. |
| ESC133 (IEC) | Full bank built with skill v1 | Not scored. Not this student's course: their engineering-science course is ESC134 (Mech). |
| Soft Skills | Quiz + solved past paper, no book | Not scored. Format from last year's paper recorded in `msrit-patterns.md`. |
| Maths 26MAC11 CIE-2 (7 Dec) | Engine v2 frozen ranking (SHA-256 verified, `--history` CIE-1, 43 types; 0 prior CIE-2 papers) + full Final Sheet (102 pp) + star Cheat Sheet (71 pp) | **43/45 marks (96%)**, 11/12 parts covered (1 paper, 12 parts; blind subagent agreed 12/12). Split hits: **verbatim 23/45 (51%)**, **reworded 5/45 (11%)**, **new-numbers 15/45 (33%)** (incl. template 3a), **type 0**, **topic 2/45 (4%)**, **miss 0**. Tier 1 (14 types): **80% (36/45)**, **28/30 attainable** (Q2 15/15 + Q1 13/15); Tier 1+2 (31 types): **96% (43/45)**, **30/30 attainable**; Tier 3: 0/45. AUC **0.825** beats `stars` (0.800) and `bank_order` (0.602), ties `count` (0.826). Only miss: Q1(a) (2M, eigenvalues of $A^3 \to A^T$, topic-only; rules stated in §5.2/5.4–5.5 but no worked numerical). ★★★★ `diagonalise-2x2-power` skipped (0M). |
| Soft Skills 26HSCP15 / HSCP25 CIE-2 (7 Dec) | Source-count Final Sheet (58 pp) + star Cheat Sheet (63 pp, 52 entries); no frozen engine ranking (0 prior CIE-2 papers) | **38/46 printed marks (83%)**, 10/12 parts covered (**22/30 attainable**; 1 paper, 12 parts). **100% of syllabus-linked marks (22/22):** 6/6 MCQs + 4/4 Section 3 descriptive 8-markers (Eisenhower, adaptability/resilience/growth mindset, sympathy vs empathy + workplace/social, SCAMPER on campus plastic waste). **Miss: Section 2 (Q2, 8 compulsory marks)** — an unseen reading/critical-evaluation passage on technology dependence vs independent thinking and decision-making (expected a syllabus case study). Strict ★★★★ (8 entries) = 19/46 (19/30 attainable; 21/30 incl. MCQ facts in ★★★★ answers); ★★★★+★★★+★★ = 38/46 (22/30); ★/uncertain (5 Whys, Fishbone) = 0/46. SMART mentoring (★★★★ #1, 2/2 SEEs) skipped (0M). |

## Lessons

1. **Coverage beats prediction.** Never make a shortlist the main product. (Maths; reconfirmed by C, where 4/9 parts were ★★.)
2. **Get the official portion first.** Guessing from lesson numbers caused two physics errors: out-of-portion topics starred ★★★, and holography rated ★ "maybe out" came as a 5-marker.
3. **"Uncertain portion" ≠ "low priority."** Cover uncertain topics; label them.
4. **Last year's paper for the same test is a strong predictor in some departments** (physics: 6/9) and weak in others (mech: 0/6 verbatim; maths: types only). Measure it per course.
5. **Theory repeats verbatim; numericals change numbers.** Memorise theory answers; learn numerical methods.
6. **Verify by execution.** Every C output and program run with gcc; every physics/maths number computed in Python. Two past-paper C items were undefined behaviour; give the expected answer and a UB note.
7. **Tutorial sheets contain typos** (e.g. "1064 µm" for Nd:YAG, "10 mW" giving a 20 m wavelength). Flag them; show the method; give both readings.
8. **Use the class's diagrams and the textbook's classification.** The first mech PDF used self-drawn diagrams and a different material classification from the textbook; the rebuilt PDF embeds the teacher's figures.
9. **Follow the teacher's study order** ("assignment questions first, then remaining syllabus"). Mech proved it: 6/6 parts were assignment questions.
10. **Class slides can be wrong** (metals vs non-metals slide said metals form anions). Correct visibly.
11. **Self-drawn TikZ diagrams need visual QA:** overlapping labels, a milling cutter on the wrong axis, a taper sketch missing the swivelled compound rest, drilling sketches with no tools. Check every figure as an examiner would.
12. **Deliver before polishing.** One build hit the tool-call limit before the file reached the outputs folder.
13. **This term's teacher signals beat last year's paper.** Mech: the current assignment predicted 6/6; topics promoted on last year's evidence alone (drilling, milling) scored 0. Rank sources: assignment/teacher instruction > last year's paper > QB > tutorials/labs > model papers.
14. **Drill every question type, not one example.** C "find the error" was a 1-mark sub-item in CIE-1 2025 and a 5-mark, 5-snippet part in 2026 (invalid identifier `2num`; commas instead of semicolons in `for`; missing operand in `a > 5 && < b`; `&a` passed to `%d`; `break 2;`). The book had 24 output drills but 1 error example. Now: 8–15 drills per type (`c-error-drills.md`).
15. **A 100% repeater can still skip.** "Structure of a C program" was in 3/3 past papers and did not come. Stars order study; they are not a forecast.
16. **Write a difference table for every concept pair.** "Differentiate" came in C (compiler/interpreter + HLL/MLL; while/do-while) and mech (ferrous/non-ferrous). HLL vs MLL existed only as prose.
17. **Expect compound parts.** One 5-marker joined two topics three times (data types + storage classes; compiler/interpreter + HLL/MLL; define lathe + working principle). Keep answers modular and half-mark sized.
18. **Lab programs return with new numbers**, like tutorial numericals: the electricity-bill slabs went from 100/100/200 to 200/200/400. Write them with named constants and show where the numbers plug in.
19. **gcc is not the examiner.** gcc 13 accepts `$num1` silently even with `-std=c11 -pedantic` (needs `-fno-dollars-in-identifiers`); the exam answer is "invalid". `printf("%d", &a)` and `while (k <= 3);` compile. Answer by the textbook rule.
20. **Answer book, not reference notes.** The student rejected a reference-style C sheet ("to score full marks, not to gain knowledge") and later the "see A4"-style cross-references in the ESC133 bank. Each block: exam-wording question + marks, then the answer as written, self-contained.
21. **Assignment questions without class notes are the weak spot.** The mech thermal plant answer came from a standard textbook (not in the notes) and was asked as an 8-marker. Ask for the textbook page early.
22. **Humanities notes can mis-state the portion and lack application practice** (soft skills: last year asked past the notes' "syllabus ends" line, and framed questions for teachers/administrators, not students).

## Prediction engine: blind backtests (Nov 2026)

The same four CIE-1 2026 papers, run through `scripts/cie.py`. For each, the ranking was built only from material that existed before the exam, frozen with a SHA-256 hash, then scored against the real paper. Source rates for each course came from the other three courses only, so no course was scored with rates learned from its own paper. Papers print 45 marks; a student answers 30. "Best marks" applies the paper's choice rule (any two of three questions; in C, Q1 plus one of Q2/Q3) and counts only parts the material covered.

| Course | Marks the material covered (of 45) | Tier 1 size | Best marks, Tier 1 only | Tier 1+2 | Against simple orders |
|---|---|---|---|---|---|
| Physics 26PYC12 | 45 (76% same question, 24% same type) | 25 of 51 types | 30 of 30 | 30 of 30 | beats star rule and bank order, ties document count |
| Maths 26MAC11 | 45 (44% same question, 56% same type) | 12 of 39 | 18 of 30 | 30 of 30 | beats star rule and bank order, ties document count |
| C 26PSCCS14 | 42.5 (28% same question, 67% same type) | 13 of 57 | 17.5 of 30 | 27.5 of 30 | ties star rule and bank order, beats document count |
| Mech 26ESC134 | 41.5 (74% same question, 18% same type) | 17 of 66 | 22.5 of 30 | 30 of 30 | beats all three (area 0.769 vs 0.447, 0.447, 0.530) |

Measured source rates (of the in-portion types a source touched, how many the paper asked), pooled over the four papers; these are the shipped `priors.json`:

| Source | Asked / touched | Per course |
|---|---|---|
| Earlier paper of the same test | 15/46 | physics 8/8, C 5/14, maths 1/5, mech 1/19 |
| Earlier paper of another exam | 12/49 | physics 6/9, maths 3/7, C 3/14, mech 0/19 |
| Tutorials | 12/33 | physics 3/16, maths 9/17 |
| Question bank | 19/69 | physics 8/31, maths 11/38 |
| Model papers | 9/23 | maths |
| Assignment | 8/24 | mech |
| Syllabus sheet | 22/114 | physics 9/28, maths 4/15, C 5/32, mech 4/39 |
| Notes | 2/19 | C 2/11, mech 0/8 |
| Lab manual | 1/13 | C |

23. **Rank from counted evidence and test the ranking blind before trusting it.** On four real papers the engine's Tier 1+2 held 27.5 to 30 of the 30 marks a student needs, and it beat or tied the old star rule on all four.
24. **Measure every source per course; the spread between courses is the main finding.** Last year's paper of the same test: 8/8 in physics, 1/19 in mech. Never carry one course's rate to another by assumption.
25. **Tier 3 is still answered.** Two 5-mark parts were covered but ranked in Tier 3: the C electricity-bill program (a lab program, and no in-portion lab program had been asked in earlier papers) and the maths orthogonal-surfaces question (found only in the question bank).
26. **What nothing covered was small definition or difference parts.** Mech 3(a) first half, "define a lathe" (3.5 marks: the topic was known, no source asked for a definition), and C 2(a) second half, "high-level vs machine language" (2.5 marks: it existed only as prose). Write a one-line definition for every named machine, law and term, and a difference table for every pair.
27. **The gap report finds drill shortfalls on its own.** It flagged C "find the errors" with 0 practice items outside papers; the paper asked it as a 5-mark part.
28. **Print the simple orders next to the ranking, and prefer the simple order when it wins.** With the shipped rates (which include each course's own paper, so this is not a held-out result) the C ranking loses narrowly to the star rule (area 0.648 vs 0.683). Every verdict rests on one paper of 9 to 12 parts: a small sample, to be stated wherever accuracy is claimed.
29. **A ranking needs evidence to rank.** Backtests on older papers (physics CIE-1 2025, mech CIE-1 2022) had almost no dated evidence before them, and there the simple orders did as well or better.
30. **Score from the paper itself, not from memory of it.** The physics row above was generous until the real paper was read (the HUP statement half of 2(a); "amplitude division" in the holography part). The real physics CIE-1 2025 paper, found on disk later, confirms the 2025 table.
31. **Tied types are equal.** Many types tie on score; a tier never splits a tie, and the order inside a tie means nothing. A paper sat in the same session is never used as evidence. A course's own scorecards (`--history`) feed its next ranking, which matters for CIE-2, where no earlier CIE-2 paper exists.
32. **No tool predicts exact questions.** The one public tool with a frozen, measured test (exam-paper-predictor, CBSE Class 12 Maths 2026) had its tuned method score 32.5% where plain past-paper frequency would have scored 43.3%; its ranked study list held 90.8% of the marks. Vendor accuracy claims (81 to 95%) define nothing and are unverified. Hence coverage first, simple orders always printed, and the simple order used when it wins.

## The college paper archive (12 Nov 2026)

The student obtained the MSRIT library archive of semester-end (SEE) papers: about 14,900 paper files, 33 exam sessions from January 2014 to mid-2026, all branches; no CIE papers. 780 are first-year papers, each classified by subject and by how much of it falls inside the 2026 syllabus (index kept locally, not in the skill). Details per course are in `msrit-patterns.md`.

33. **Ask for last year's paper with the same course code first.** Last year's batch sat the same courses under the prefix 25 (real SEE papers of February 2026, and April 2026 make-ups). Older papers match less the further back they go.
34. **Older-scheme papers are evidence only for the units they share.** Mark their other parts out of portion (older physics papers share three of five units; older C papers spend about a fifth on topics no longer taught).
35. **A folder name or course code is not proof of the course.** Six papers filed as ESC135 were "Introduction to C Programming", and HSCP15 meant a different course (Communicative English) in an older scheme. Classify by the questions.

## Semester-end papers: blind backtests (13 Nov 2026)

23 real SEE papers from the archive (2023 to 2026) went into the four ledgers. Last year's February 2026 paper of each course was held out and scored against a ranking built only from material dated before it. SEE papers print 200 marks in ten questions, two per unit; a student answers one full question from each unit, 100 marks. "Best marks" applies that rule and counts only parts the material covered. Tiers are large here: Tier 1 is about a third of all types.

| Course | Marks the material covered (of 200) | Best marks, everything | Tier 1 only | Tier 1+2 | Against simple orders |
|---|---|---|---|---|---|
| Mech 25ESC134 | 181 | 95 of 100 | 61 | 88 | beats star rule and bank order, ties document count |
| C 25PSCCS14 | 164 | 96 of 100 | 55 | 80 | beats star rule and bank order, loses to document count (area 0.540 vs 0.576) |
| Physics 25PYC12 | 157 | 91 of 100 | 56 | 68 | ties star rule and document count, beats bank order |
| Maths 25MAC11 | 40 | 26 of 100 | 18 | 24 | ties all three |

Read with care: the physics and mech labellers saw the extracted text of their February 2026 paper before the type list was frozen (they report taking the stricter label where it mattered), so those two rows are likely slightly optimistic. C and maths were labelled clean. One paper per course is a small sample.

36. **Past papers of the same course are the strongest SEE evidence.** With three to five earlier papers of the same course, material from before the exam reached 91 to 96 of 100 marks (physics, C, mech).
37. **The first paper of a new syllabus cannot be predicted.** Maths February 2026 introduced three new units and this term's question bank did not exist yet: 26 of 100. Two months later the April 2026 make-up, with the February paper as evidence, was 86% covered and Tier 1+2 reached 94 of 100. When a syllabus is new, say so and lean on the bank and the syllabus, not on old papers.
38. **For an SEE, counting past papers is as good as the ranking.** The plain document count tied or beat the engine's order in three of four courses. Where several past papers of the same course exist, use the count order when the backtest says it wins.
39. **Tier 1 is not enough for an SEE.** Tier 1 alone reached 55 to 61 of 100; Tier 1+2 reached 68 to 88. Plan the book and the study order through Tier 2 at least.
40. **Adding evidence can change an earlier verdict.** With the SEE papers in the ledger, the C CIE-1 2026 ranking loses narrowly to the star rule (area 0.689 vs 0.733); coverage is unchanged at 42.5 of 45. Re-run the backtest whenever the ledger grows, and report the verdict as it stands.
41. **Do not let the labeller see the held-out paper.** Freeze the type list in writing before the held-out paper is opened in any form, including its extracted text, and disclose it when that rule was broken.
42. **A reconstruction from tags is right but thin.** The old answer book's "asked in SEE 2026" tags matched the real papers in every part they named (physics 12 of 12, maths 7 of 7, C all of Q1 to Q4) but covered only 80 of each paper's 200 marks.

## C Quiz-1 and CIE-2 sheets (22–30 Nov 2026)

Built locally on Windows without LaTeX (HTML printed to PDF, see `tooling.md`): a 59-page Quiz-1 sheet with 135 compiled drills plus a practice test, and a 108-page CIE-2 sheet with 140 compiled drills and programs. Neither is scored yet: the real Quiz-1 paper has not been received, and CIE-2 is on 7–9 Dec 2026.

43. **Check whether two files are the same exam.** The department's "CIE-2 JAN 2025" scheme and the C paper dated 19 Jan 2026 are one paper (files name the batch, not the sitting). Counting both doubles that paper's weight in a document count.
44. **Last year's paper can be half outside this year's portion.** The 2026 C CIE-2 portion stops at "What does main() return?" (Schildt Ch6), so the structure, union, enum and malloc parts of last year's CIE-2 were out. Label portion per part, answer out-of-portion parts briefly in a labelled appendix, and never let them set the order.
45. **With no earlier paper of the same portion, skip the backtest and say so.** Nothing could be held out for C CIE-2 2026, so the sheet was ordered by past-paper document count (lesson 38), stated on its first page.
46. **Answer schemes have errors too.** The C CIE-2 scheme had `float *ptr1 = &arr` (type mismatch) and `%d` for `strlen` and pointer differences; a class deck and the September 2026 SEE scheme both explained `*p++` wrongly; decks printed addresses with `%d` or `%u` and used `void main()`. Check every class source, the scheme included, and collect corrections in one errata box.
47. **Layout decides whether the sheet gets studied.** The student rejected a dense first C sheet (small type, run-on lines joined with "·") and approved the layout in `answer-formats.md` ("Page layout"). (Its "more pages are fine" is reversed by lesson 52.)
48. **Without a tool-call limit, polish before delivering.** Lesson 12 came from a sandbox that cut builds off. In a local session the student preferred one polished delivery, every page checked, over an early draft, as long as the visible progress list kept moving.

## CIE-2 builds, all five subjects (3–4 Dec 2026)

49. **A cheat sheet that points to the full sheet is not used.** The first Cheat Sheets gave a 1–3 line key and "Full answer: §x.y" for many questions. The student rejected them: revising meant jumping between two documents. Every Cheat Sheet question now carries its full answer (`answer-formats.md`, "Cheat Sheet").
50. **Page images and whole-file rewrites fill the context window.** All five subject sessions filled the 400K-token window and auto-compacted (C three times). Page images were 20–40% of what went in (~3,700 tokens per 2000 × 1400 px page), Claude's own file writes and thinking 35–45%. Do visual QA in a subagent at low resolution, check text with code, write in pieces, and hand off at ~50% (`tooling.md`, "Context budget").
51. **Diagrams must be the class's own.** The CIE-2 sheets drew every physics, maths and soft-skills figure in code, none taken from the class notes. The student wants the class-notes figure, checked against its source page; the textbook only when the notes have none, and the internet last (SKILL.md Step 8).
52. **Long books don't get read; concise ones score.** The CIE-1 books were 12–26 pages at 350–460 words a page and the student called them extremely useful. The CIE-2 books grew to 59–144 pages (Final) and 45–132 pages (Cheat), at 180–390 words a page: big type, line height 1.55, a page break per section, half-page graphs, nested boxes, and extra theory no question asked for. The student rejected them: "just a question, the answer, point to point", with cleaner pages. Now: Final ≤ 30 and Cheat ≤ 15 pages per subject, answer length by marks, the dense CIE-1 look, and pages and words per page measured before delivery (`answer-formats.md`, "Length" and "Page layout").

## CIE-2 post-exam scoring (7 Dec 2026)

Maths (`26MAC11`) and Soft Skills (`26HSCP15`, printed `HSCP25`) scored from photos of the real 7 Dec 2026 papers (`data/maths/cie2-2026/scorecard.md`, `data/softskills/cie2-2026/scorecard.md`). Physics, C and Kannada not yet sat/scored.

53. **Engine v2 held up blind on a CIE-2 with zero prior CIE-2 papers.** In Maths (`26MAC11`, 1 paper, 12 parts, 45 marks), ranking from CIE-1 history + 2026 SEEs + QB/tutorials/models hit 80% in Tier 1 (28/30 attainable) and 96% in Tier 1+2 (30/30 attainable), beating `stars` (0.825 vs 0.800) and `bank_order` (0.602) and tying `count` (0.826). A blind subagent agreed 12/12 on the labels.
54. **Soft Skills Section 2 can be an unseen general reading/opinion passage, not a syllabus case study.** Soft Skills CIE-2 put 8 compulsory marks (2 × 4M) on a 3-sentence unseen passage about technology dependence weakening independent thinking and decision-making (*"Critically examine…"* / *"Do you think X improves or limits Y? Justify your view."*), completely outside the 9 Unit 2/3 syllabus case studies. Always include a reusable 4-mark unseen-passage critical-evaluation template (stand → 3–4 balanced points with examples → justified conclusion) and 3–4 practice passages in humanities sheets.
55. **Add 2-mark "combine two properties" numericals whenever a chapter has algebraic property proofs.** The only Maths CIE-2 miss (Q1(a), 2M: eigenvalues of $A^3$ given → find eigenvalues of $A^T$) combined two proved properties ($\lambda^m$ and $A^T$) into a reverse-direction numerical absent from the QB. Include 4–5 quick 2-mark numerical drills combining chapter properties.
56. **Top ★★★★ repeaters still skip on a single test; workplace vs student framing needs swap cues.** Both Maths (`diagonalise-2x2-power`, rank #2 ★★★★) and Soft Skills (SMART mentoring, #1 ★★★★ in both 2026 SEEs) scored 0 marks on CIE-2. In Soft Skills Q3 U2-B, the exact three-concept trio (adaptability, resilience, growth mindset) came framed for *workplace challenges* instead of our student scenario (§2.8): pair every student-framed answer with 2–3 one-line workplace example swaps.

## CIE-2 skill improvements and backtests (7 Dec 2026)

57. **Split `exact` into `verbatim`, `reworded`, and `new-numbers` in scoring.** Grouping template matches into `exact` overstated verbatim hits (Maths CIE-2 Q3(a) used a new matrix with $A^2$ added). `cie.py score` now reports six hit levels (`verbatim`, `reworded`, `new-numbers`, `type`, `topic`, `miss`) in the verdict line, JSON shares, and part-by-part table. Regenerated Maths CIE-2 scorecard (1 paper, 12 parts, 45 marks): verbatim 23 (51%), reworded 5 (11%), new-numbers 15 (33%), type 0, topic 2 (4%), miss 0.
58. **Type-level "QB item also solved in class notes" boost did not beat baseline on both Maths CIE papers; weights left unchanged.** `cie.py` already supports `source_type="notes"` (prior 0.11), though neither Maths ledger carried `notes` rows. Blindly mapping all 79 pages of `math sem 1 till unit 5.pdf` (pp. 1–47 CIE-1 via two blind subagents; pp. 48–79 CIE-2) and backtesting with `cie.py backtest` on Maths CIE-1 2026 (1 paper, 12 parts, 45M) and Maths CIE-2 2026 (1 paper, 12 parts, 45M):
    - Baseline (no `notes` rows): CIE-1 AUC `0.7665` (T1 30/30, 15 types); CIE-2 walk-forward AUC `0.8321` (T1 28/30, 16 types; frozen-history `0.8255`, 14 types).
    - `qb_and_notes` (`31/41` CIE-1 types, `9/31` asked; `21/43` CIE-2 types, `8/21` asked): at prior `0.11`, CIE-1 AUC `0.7685` (+0.0020, tie) but CIE-2 walk-forward AUC `0.8217` (−0.0104, T1 grew 16→17; frozen-history `0.8239` vs `0.8255`). At higher priors (`0.30`/`0.40`), CIE-1 T1 attainable dropped from `30/30` to `23/30` (`0.7648`/`0.7643`) while CIE-2 stayed at `0.8217`.
    - `all_notes` (`33/41` CIE-1 types, `9/33` asked; `29/43` CIE-2 types, `10/29` asked): at prior `0.11`, CIE-1 `0.7659` (−0.0006, tie) and CIE-2 walk-forward `0.8385` (+0.0064, tie); higher priors again dropped CIE-1 T1 attainable to `23/30` (`0.7514`/`0.7484`).
    - Takeaway: keep engine weights unchanged; use class notes to choose *which* QB problem to work first inside a type rather than boosting types.
59. **SEE-only vs SEE+QB repeat check: star rules left unchanged.** Checked SEE repeats not in QB/notes vs SEE+QB across CIE papers (each 1 paper, 9–12 parts):
    - Maths CIE-1 (41 types): SEE-only repeats `0/3` (0%, all 3 old-scheme `uncertain` polar-curve types absent from 2026 QB) vs SEE-repeat + QB `6/16` (38%) and QB-without-SEE `3/14` (21%).
    - Maths CIE-2 (43 types): SEE-only repeats `0/0` (every in-portion type is in QB); SEE-repeat + QB `5/6` (83%) vs QB-without-SEE `3/28` (11%). Both top skips (`diagonalise-2x2-power` in Maths, SMART goals in Soft Skills) were in QB/class notes as well as both 2026 SEEs, not SEE-only.
    - Other CIE-1 papers: Physics SEE-only repeats `2/4` (50%, tutorial numericals) vs SEE+QB `7/11` (64%); C SEE-only `5/16` (31%) vs SEE+notes `1/2` (50%); Mech (assignment-driven, no QB) SEE-only `4/31` (13%).
    - Takeaway: no evidence to penalise SEE repeats; single-paper skips inside an 83%-hit group are normal sampling variance.
60. **Run the engine for every subject and keep one `history.jsonl` per course.** Skipping `ledger.csv` + `rank` + `freeze` on Soft Skills CIE-2 prevented engine scoring afterwards. Every course must now build a ledger and freeze a ranking even with 0 prior papers of that test, and maintain a single course-root `history.jsonl` (`data/<course>/history.jsonl`, never a second copy inside a per-test subfolder).
