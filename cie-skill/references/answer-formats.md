# Answer formats that score full marks

Every block in the book: **question in exam wording + marks + "asked in" line → "Answer:" → the answer as it should be written.** Self-contained: repeat a figure or table rather than writing "see A4".

## Length: concise beats complete-looking (student's rule, Dec 2026)
The CIE-1 books (12–26 pages, 350–460 words a page) were "extremely useful"; the CIE-2 books (Final 59–144 pages, Cheat 45–132 pages, 180–390 words a page) were rejected as massive. People read these to ace the exam: **question, then the answer, point to point. Nothing else.**
- **Page budget per subject:** Final Sheet ≤ 30 pages; Cheat Sheet ≤ 15 pages. Over budget means cut words, never in-portion question types. Say the page count in the delivery message.
- **Answer length follows the marks:** 1–2 marks: 1–3 lines. 3–5 marks: 5–12 lines, or one diagram + 4–6 points. 6–8 marks: at most about one page, diagram included. A program: the code, a 2–4 line sample run, nothing more.
- **Point to point:** numbered points or a table, one fact each. No introductions, "why this matters", history, or background the marks don't pay for. No extra subtopics unless a past paper asked them (e.g. no "Fermi velocity" under a Fermi-energy derivation).
- **Say each thing once per document.** A definition, formula or table appears in one place; group the variants of one question type under it (one derivation, then the numerical variants as a compact table of givens → results).
- **Numericals:** given → formula → substitution → boxed result, 4–6 lines. Extra variants go in one table row each.

## Page layout (revised Dec 2026; replaces the Nov 2026 layout)
Aim for the dense, clean look of the CIE-1 books (LaTeX `qa` boxes), not big print with white space.
- A4, 14 mm margins, 10.5 pt body, 9.5 pt code, line height 1.35, one column. Short bullets and tables; never run-on lines joined with "·" (lesson 47).
- **No forced page break per section.** Sections flow; a heading never sits alone at a page bottom (`break-after: avoid`), and a short answer box doesn't split across pages (`break-inside: avoid`).
- **One plain box per question:** a coloured title bar (number, stars or tier, question, marks pill) and the answer below. No nested boxes, side bars, "Answer" badges or double borders.
- **Diagrams small:** at most 6 cm tall and half the text width, set beside the points they explain when there is room. A graph never takes half a page.
- **Equations compact:** inline where they fit; display only the key results; no equation numbers in general text or short answers (number only key equations cross-referenced inside multi-step derivations; see Derivations below).
- **Measure before delivering:** pages and words per page from PDF text (PyMuPDF). Under ~330 words a page means white space to remove; over budget means words to cut. Put one page next to a CIE-1 page and compare density.
- Output drills as cards: code left, output + reason right when code lines fit in 48 characters, stacked otherwise.
- The Cheat Sheet (and practice tests, if asked for) carry the line "Created using CIE skills V2 by Utkarsh."; the Final Sheet does not.

## Cheat Sheet (second document per subject, from CIE-2 Dec 2026)
- Every likely question, ranked ★★★★ (near-certain) at the top down to ★ (least likely), with a one-line "why" (its evidence), then **the full answer**: the same answer the Final Sheet gives, in the formats on this page (diagram, steps, table, program with real output, boxed result). **Never manually demote an Engine Top-5 type out of `★★★★`** (in Mech CIE-2, Engine Rank #3 `cnc-components` was manually put in `★★★` and came for 9M). In courses with a mandatory numerical sub-part per question (e.g. Physics Part `(c)`), promote the top in-portion numerical templates into `★★★` alongside Tier 1 theory even when their raw engine score sits in Tier 2.
- **No pointers to the Final Sheet, and never strip example programs or classic SEE programs out of the Cheat Sheet.** Not "Full answer: §x.y", not "see Final Sheet", not "explained in the full document", not a 1–3 line key ending in "...", and never a `strip_prog=True` flag that strips the required full C program out of a theory card (violating the Teacher's 3-Part Rule). In C Cheat Sheets, reserve explicit space for classic past-paper programs (binary search, matrix transpose/addition, array sum/stats using functions, string palindrome/compare, swap with pointers) instead of filling 75% of program cards with one lab list.
- The answers are the concise exam answers from "Length" above, so the sheet stays within 15 pages. Same page layout as above. It carries the credit line "Created using CIE skills V2 by Utkarsh."
- Before delivering, search the PDF text for `§`, `Final Sheet`, `full document`, `see ` and `...`; each hit is a missing answer.

## Theory / explain / describe (5–8 marks)
1. Definition or principle in one or two lines.
2. **Diagram first** (the class's figure if one exists), fully labelled.
3. Components / parts, numbered, one line each.
4. Working, as numbered steps in flow order (source → process → output).
5. Advantages and disadvantages (3 each) when the topic is a machine, plant or method. If the question says "any 2", write exactly 2 of each, clearly numbered.

## Differentiate / compare / distinguish
A table with a **Basis** column and 5–6 rows (definition, working, speed, memory/files, errors, examples), then one example of each side. If one part asks for two pairs ("compiler vs interpreter **and** HLL vs machine language"), write two short tables of 4–5 rows each, not one long one. Prepare a table for every concept pair in the portion, even ones the bank only asks to "explain".

## Compound parts (two topics in one 5-marker)
Two headed mini-answers, each about half the marks' worth: e.g. "Basic data types" (table) + "Storage classes" (table + one program with output). Keep bank answers modular so they can be joined like this.

## Derivations
State assumptions, draw the figure, number only the key equations you refer back to (e.g. (1), (2)), show every substitution, box the result, add one line on its significance (e.g. B12 = B21; A/B ∝ ν³).

## Numericals and parameterised templates
Given → formula → substitution with units → boxed answer with units. Use the constants printed on the paper. The method line earns marks even if arithmetic slips. For tutorial/lab templates, show the general method once and mark which numbers the examiner is likely to change.

## Maths "show that / prove" and property numericals
- **Show that / prove:** write the theorem used (e.g. Euler: x u_x + y u_y = n u), show partial derivatives separately, substitute on a separate line, finish with "Hence proved". For maxima/minima, tabulate stationary points with r, s, t, rt − s² and nature.
- **Combined-property 2-mark numericals:** whenever a chapter has property proofs ($\lambda^m$, $1/\lambda$, $A^T$, $kA$, $A + cI$, trace, det), add 4–5 two-mark numericals that combine two properties, including reverse direction (e.g. eigenvalues of $A^3$ are 1, 64, 125 → take cube roots for $A$, then $\lambda(A^T) = \lambda(A)$ → 1, 4, 5). Write all 4–5 in one compact table (question | rules used | 1-line boxed result) so Final Sheet ≤ 30 pp and Cheat Sheet ≤ 15 pp still hold.

## C programming
- **Teacher's mandatory 3-part rule for EVERY theory / concept question (CIE + SEE, 8 Dec 2026):** Whenever any C topic is asked — even a pure syllabus theory concept — ALWAYS structure the answer as: **(1) Definition** (what it is, plus comparison table / memory diagram where applicable), **(2) Syntax** (explicit syntax box), and **(3) Complete Example Program** (full runnable C code from `#include <stdio.h>` to `return 0;` with sample output — **never a bare snippet**).
- **Programs:** #include, int main(void), declarations, prompt + scanf (with &), logic, labelled printf, return 0, one or two comments, a sample run showing typed input. If the question names a construct (switch, symbolic constant, pretest loop, getchar/putchar), use exactly that construct. For slab/rate problems (electricity bill, fares), put the limits and rates in `#define` constants.
- **Write the output / evaluate step by step:** one line naming the precedence and associativity used (`* / %` left to right, then `+ -`, then relational, then `&&`, then `||`), then a step table, then the boxed result. Know integer division, pre/post increment, short-circuit, switch fall-through, empty-loop semicolons, char arithmetic and bitwise rules.
- **Find the errors and justify corrections:** for each snippet: *Error* (quote the line) → *Why* (the rule broken; say compile-time, logical or runtime) → *Corrected code* → output after correction. Drill set: `c-error-drills.md`.
- **Classify valid/invalid identifiers:** a table: identifier | valid/invalid | reason (rule number). Answer by the C standard: `$` is invalid even though gcc accepts it.
- **Undefined behaviour:** write the expected left-to-right answer plus a one-line UB note.

## Language papers (e.g. Kannada Kali, written in English letters)
- Self-introduction / Karnataka introduction: memorised template of 10–12 numbered lines; never drop high-frequency factual MCQ lines (`31 jillegaLu`, first name `Mysuru`, `1956`/`1973`, `Nov 1` Rajyotsava) when trimming to 10 lines.
- **Size every vocabulary block to 12–15 items (even in the Cheat Sheet):** MSRIT Kannada CIE-2 asks for **12 items × 0.5M = 6M** (12 plurals, 12 adjectives, 12 match-opposite pairs, 12 verbs). Prepare 12–15 ready items with English meaning + one simple sentence each (never trim Cheat Sheet lists down to 8 or 10).
- **Match-the-Following Opposites block (keep whole in the Cheat Sheet):** include all three sub-types in compact tables (< 0.5 page total): (1) adjective antonyms (`hosa–haLeya`, `duura–hattira`, `jaasti–kaDime`), (2) verb/adverb/noun opposites (`kattaLe–beLaku`, `meele–keLage`, `kuLituko–nintuko`, `hoogi–banni`, `tago–koDu`), and (3) **masculine–feminine gender pairs (`linga`)** (`tande–taayi`, `huDuga–huDugi`, `snehita–snehite`, `adhyaapaka–adhyaapaki`, `aNNa–akka`, `tamma–tangi`). Never trim non-adjective opposites out of the Cheat Sheet.
- **Colloquial spoken imperatives alongside textbook verbs:** list spoken imperatives (`tago / tagoLLi` = take, `kuLituko / nintuko` = sit/stand, `koDu / koDi` = give, `banni / hoogi` = come/go) right beside textbook roots (`tegedukoLLu`, `kuLitukoLLu`) in both Polite Requests and Verbs tables, plus colloquial market terms (e.g. `tomato haNNu`).
- Translate-and-answer: write the English translation of the question first, then a full-sentence answer in Kannada (not a one-word answer). Keep a mixed 6-question drill combining Karnataka facts + Fruits/Vegetables.
- Word meanings: word → English meaning → one simple sentence using it.
- Jumbled sentences: rewrite in subject–object–verb order; verb at the end.

## Soft skills (MCQs, unseen passage, L3 application)
- **8-mark L3 applied answers:** one-line definition → apply each named element of the concept to the given context (not a generic student unless asked) in numbered points → one compact table/diagram → 1–2 line conclusion. Use the course's exact terms (logos/ethos/pathos, SWOC, Eisenhower quadrants, SMART, SCAMPER).
- **Workplace example swaps:** under every student-framed 8-mark answer, add **2–3 one-line workplace example swaps** (e.g. *timetable change → software update or team restructuring*; *poor CIE score → failed client demo or missed sprint*; *exam + project + personal event → production bug + client deadline + family commitment*), because exams frequently move a notes scenario from student to workplace.
- **One-page unseen-passage template (4-mark "critically examine" / "do you agree, justify"):** keep the template + 3 short practice passages within **1 page total** so the Final ≤ 30 pp and Cheat ≤ 15 pp budgets still hold.
  1. **Stand (1 sentence):** directly answer the prompt (e.g. *"Excessive dependence on technology weakens independent thinking when it replaces judgement rather than supporting it."*).
  2. **Balanced analysis (3–4 numbered points, 1–2 lines each):** 2 points supporting your main claim + 1–2 counter-points or limits, each grounded in a concrete student or workplace example (refer to the passage's idea without copying sentences verbatim).
  3. **Justified conclusion (1–2 sentences):** restate the balanced rule (how to capture the benefit while guarding against the downside).
- **Three short practice passages (include with concise 3-bullet outlines):**
  1. *Technology & AI:* *"Students and employees increasingly rely on AI tools and search engines for quick answers and decisions. While digital tools boost speed and accuracy, uncritical reliance can erode independent analysis and creativity. Balancing automation with personal judgement is essential."* — (1) Critically examine how over-reliance on AI affects independent problem-solving. (2) Does technology improve or limit workplace decision-making? Justify. *(Outline: stand → speeds routine lookup/data synthesis vs atrophy of first-principles reasoning & hallucination risk → verify outputs, keep human final call.)*
  2. *Social media & attention:* *"Social media connects people across borders and spreads information instantly. Yet constant notifications and curated feeds can fragment attention and replace deep conversation with superficial reactions. Users need deliberate boundaries to gain connection without losing focus."* — (1) Critically examine how constant social-media use affects communication and focus. (2) Do you agree that social media creates more connection than isolation? Justify. *(Outline: stand → wider reach/communities vs shallow listening, notification fatigue, comparison stress → time-boxed use, face-to-face priority.)*
  3. *Remote & hybrid work:* *"Remote work offers flexibility and saves commuting time, helping many employees balance personal and professional duties. However, reduced face-to-face interaction can weaken team trust, mentoring and clear boundaries between work and rest. Organisations must design intentional collaboration habits."* — (1) Critically examine how remote work affects team collaboration and adaptability. (2) Does remote work improve productivity or weaken workplace culture? Justify. *(Outline: stand → fewer commutes/focused blocks vs isolation, slower onboarding, always-on pings → hybrid syncs, clear norms, active check-ins.)*
- **Practice-test template (if requested, 30 marks, 1 hour):** Section 1: 6 × 1M compulsory MCQs (L1); Section 2: 3-sentence unseen passage + 2 × 4M critical-evaluation questions (compulsory, L3); Section 3: **unit-wise OR choice — answer ANY ONE of 2 eight-mark L3 questions from each unit** (2 × 8 = 16M answered; 32M printed), **not** "any 2 of 3".

## Order of study box
Fit it to the hours left: Tier 1 types and their drills first, then Tier 2, then Tier 3, then uncertain-portion items. Tiers come from the engine's `ranking.csv`; if the backtest says a simpler order beat it, use that order instead.
