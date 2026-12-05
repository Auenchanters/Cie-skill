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
- **Equations compact:** inline where they fit; display only the key results; no equation numbers.
- **Measure before delivering:** pages and words per page from PDF text (PyMuPDF). Under ~330 words a page means white space to remove; over budget means words to cut. Put one page next to a CIE-1 page and compare density.
- Output drills as cards: code left, output + reason right when code lines fit in 48 characters, stacked otherwise.
- The Cheat Sheet (and practice tests, if asked for) carry the line "Created using CIE skills V2 by Utkarsh."; the Final Sheet does not.

## Cheat Sheet (second document per subject, from CIE-2 Dec 2026)
- Every likely question, ranked ★★★★ (near-certain) at the top down to ★ (least likely), with a one-line "why" (its evidence), then **the full answer**: the same answer the Final Sheet gives, in the formats on this page (diagram, steps, table, program with real output, boxed result).
- **No pointers to the Final Sheet.** Not "Full answer: §x.y", not "see Final Sheet", not "explained in the full document", not a 1–3 line key ending in "...". If an answer is worth listing, it is worth writing out in full here.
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
State assumptions, draw the figure, number each equation, show every substitution, box the result, add one line on its significance (e.g. B12 = B21; A/B ∝ ν³).

## Numericals and parameterised templates
Given → formula → substitution with units → boxed answer with units. Use the constants printed on the paper. The method line earns marks even if arithmetic slips. For tutorial/lab templates, show the general method once and mark which numbers the examiner is likely to change.

## Maths "show that / prove"
Write the theorem used (e.g. Euler: x u_x + y u_y = n u), show partial derivatives separately, substitute on a separate line, finish with "Hence proved". For maxima/minima, tabulate stationary points with r, s, t, rt − s² and nature.

## C programming
- **Programs:** #include, int main(void), declarations, prompt + scanf (with &), logic, labelled printf, return 0, one or two comments, a sample run showing typed input. If the question names a construct (switch, symbolic constant, pretest loop, getchar/putchar), use exactly that construct. For slab/rate problems (electricity bill, fares), put the limits and rates in `#define` constants.
- **Write the output / evaluate step by step:** one line naming the precedence and associativity used (`* / %` left to right, then `+ -`, then relational, then `&&`, then `||`), then a step table, then the boxed result. Know integer division, pre/post increment, short-circuit, switch fall-through, empty-loop semicolons, char arithmetic and bitwise rules.
- **Find the errors and justify corrections:** for each snippet: *Error* (quote the line) → *Why* (the rule broken; say compile-time, logical or runtime) → *Corrected code* → output after correction. Drill set: `c-error-drills.md`.
- **Classify valid/invalid identifiers:** a table: identifier | valid/invalid | reason (rule number). Answer by the C standard: `$` is invalid even though gcc accepts it.
- **Undefined behaviour:** write the expected left-to-right answer plus a one-line UB note.

## Language papers (e.g. Kannada Kali, written in English letters)
- Self-introduction / language introduction: memorised template of exactly the asked number of lines, numbered so the examiner can count them.
- Translate-and-answer: write the English translation of the question first, then a full-sentence answer in Kannada (not a one-word answer).
- Word meanings: word → English meaning → one simple sentence using it.
- Jumbled sentences: rewrite in subject–object–verb order; verb at the end.

## Soft skills (L3 application)
Definition of the concept in one line → apply each named element of the concept to the given context (the context in the question, not a generic student example) in numbered points → conclusion. Use the course's terms by name (logos/ethos/pathos, SWOC, Eisenhower quadrants).

## Order of study box
Fit it to the hours left: Tier 1 types and their drills first, then Tier 2, then Tier 3, then uncertain-portion items. Tiers come from the engine's `ranking.csv`; if the backtest says a simpler order beat it, use that order instead.
