# Observed exam patterns (MSRIT, first semester, 2025–26 and 2026–27)

Starting assumptions only, from one AI&DS (physics-cycle) student's papers. Re-check with the student's own papers; other sections, cycles and teachers can differ.

## General
- Semester 1 courses (official timetable, 2026): MAC11 Calculus and Linear Algebra; PYC12 Quantum Physics and Applications; ESC13x Engineering Science Course-I (options ESC131 to ESC134); PSCCS14 Programming in C; HSCP15 Soft Skills; HSCP16 Kannada Kali or Kannada Manasu; AEC17 Innovation and Design Thinking Lab; PSCLCS18 C Programming Lab; MELC19 Computer-Aided Engineering Drawing. Codes carry the batch year as a prefix (26PYC12 for 2026; last year's batch sat 25PYC12).
- CIE-1: 30 marks, 1 hour. Most papers: 3 questions × 15, answer any two (C makes Q1 compulsory). Schedules list portions as lesson ranges (e.g. "L1–L13"); ask for the official CIE syllabus sheet instead of guessing.
- CIE-2 (2026): 7–9 Dec. The official CIE-2 sheet listed maths (Unit II curvilinear coordinates + Unit III linear systems and eigenvalues), physics (QM tail + Unit III metals and semiconductors), C (to "What does main() return?"), soft skills and Kannada Kali; mech was not on it. Portions cut mid-unit, so mark portion per question from the sheet.
- Papers print a CO per part and usually a Bloom level (L1 remember, L2 understand, L3 apply, L4 analyse); the physics CIE-1 2026 paper had no Bloom column. L3 parts are programs, numericals, expression evaluation and "apply to this context" answers.
- "Differentiate between…" and compound parts (two topics in one 5-marker) are common.
- SEE: 100 marks, 3 hours, five units, "answer one full question from each unit" (2 choices each), CO printed per part. Humanities SEE: 50 marks. In `course.json` this is one choice rule per unit (see `prediction-engine.md`).
- Departments publish question banks, model papers (CIE-I/II/III, SEE models) and tutorials. Model papers state "questions from model papers may not appear".
- Measured source rates differ sharply by course (CIE-1 2026; of the in-portion types a source touched, how many the paper asked): see each course below. Measure per course; never carry one course's rate to another.

## The library archive of semester-end papers
- The MSRIT library keeps SEE papers (no CIE papers): about 14,900 files, 33 exam sessions from January 2014 to mid-2026, all branches; 780 are first-year papers. Ask the student for it.
- Last year's batch sat the same courses under the prefix 25: real SEE papers of February 2026 (and April 2026 make-ups) exist for 25MAC11, 25PYC12, 25PSCCS14, 25ESC134, 25ESC133, 25HSCP15 and HSCP16K. Ask for these first.
- Close matches to the 2026 syllabus (older or partial matches in brackets): physics 5 (31 partial), maths 2 (44 partial), C 61, mech 39 (14 partial), electronics 17 (25 partial), Kannada Kali 31, Soft Skills 2.
- A folder name or course code is not proof of the course: six papers filed as ESC135 were "Introduction to C Programming", and HSCP15 meant Communicative English before 2025. Classify by the questions; treat older-scheme papers as evidence only for the units they share and mark the rest out of portion.

## Maths (Calculus & Linear Algebra, MAC11)
- CIE format: 3 questions × 15 (2 + 3 + 5 + 5), answer any two; each question mixes units.
- QB verbatim rate: 5/12 in both 2025 and 2026 CIE-1. Model papers: weak predictor.
- CIE-1 2026 (26MAC11, 27 Oct 2026), read from the real paper. In every question the 2-mark part was L1, the 3-mark part L2 and the 5-mark parts L3 or L4; CO1 parts are Unit I (calculus), CO2 parts Unit II (vector calculus).

| Part | Marks | CO | Bloom | Asked |
|---|---|---|---|---|
| 1(a) | 2 | CO1 | L1 | Convert the polar curve r = 3 + 2 sin θ to Cartesian form |
| 1(b) | 3 | CO1 | L2 | Expand e^x in powers of (x − 2) up to third-degree terms |
| 1(c) | 5 | CO2 | L3 | Find a, b so that two given surfaces intersect orthogonally at (1, −1, 2) (QB II-19) |
| 1(d) | 5 | CO1 | L4 | Jacobian test of functional dependence of u, v, w; find the relation |
| 2(a) | 2 | CO1 | L1 | u = cos(x − ct): find u_tt − c²u_xx |
| 2(b) | 3 | CO1 | L2 | u = log((x⁴ + y⁴)/(x + y)): prove x u_x + y u_y = 3 (QB I-26) |
| 2(c) | 5 | CO2 | L4 | Show that ∇·(r/r³) = 0 (QB II-45) |
| 2(d) | 5 | CO1 | L3 | Expand e^{2x} log(1 + y) in powers of x and y up to degree 3 |
| 3(a) | 2 | CO1 | L1 | du/dx for u = y e^(…) with x² + y² = a² (exponent unreadable; QB I-31d has e^{xy}) |
| 3(b) | 3 | CO1 | L2 | x = r cos θ, y = r sin θ: prove r_xx + r_yy = (1/r)[(r_x)² + (r_y)²] |
| 3(c) | 5 | CO2 | L3 | Find a, b so that a field is irrotational, then its scalar potential (QB II-38) |
| 3(d) | 5 | CO1 | L4 | Maxima and minima of x³ + y³ − 12x − 3y + 16 |

- Every part had an existing question type in the bank, model papers or tutorials. Measured source rates (CIE-1 2026): earlier CIE-1 paper 1/5, other exams 3/7, tutorials 9/17, question bank 11/38, model papers 9/23, syllabus 4/15.
- CIE-2 2026 (26MAC11, 7 Dec 2026, CS stream), read from the real paper. Exact same 3 × (2 + 3 + 5 + 5) layout: every `(a)` was 2M L1 CO3, `(b)` 3M L2 CO3, `(c)` 5M L3 CO3, `(d)` 5M L4/L5 CO2 (curvilinear coordinates; note Q3(d) printed L5). **7/12 parts (28/45 marks) were verbatim QB problems** (all three CO2 curvilinear parts verbatim from QB II-58/59/60 and class notes pp. 51–54):
  - Q1: (a) eigenvalues of $A^3$ are 1, 64, 125 → find eigenvalues of $A^T$ (2, L1, CO3; new type); (b) rank of $4\times 4$ matrix (3, L2, CO3); (c) $2\times 2$ ODE IVP by matrix method (5, L3, CO3); (d) prove cylindrical coordinates orthogonal (5, L4, CO2; QB II-58).
  - Q2: (a) elementary row transformations (2, L1, CO3; QB III-1); (b) prove $\lambda^m$ is eigenvalue of $A^m$ (3, L2, CO3; QB III-27); (c) 80 V / 90 V electrical network by Gauss elimination (5, L3, CO3; QB III-18); (d) represent $z\hat{i}-2x\hat{j}+y\hat{k}$ in cylindrical coordinates (5, L4, CO2; QB II-59).
  - Q3: (a) upper-triangular $3\times 3$ matrix → eigenvalues of $A^2$ & $A^{-1}$ (2, L1, CO3; template QB III-33); (b) Rayleigh power method on `[[6,-2,2],[-2,3,-1],[2,-1,3]]`, `[1 1 1]^T`, 3 iterations (3, L2, CO3; C2M2-1d / QB III-41ii); (c) find $a, b$ for no / unique / infinite solutions (5, L3, CO3); (d) represent $y\hat{i}-z\hat{j}+x\hat{k}$ in spherical polar coordinates (5, L5, CO2; QB II-60).
- Measured source rates (CIE-2 2026, in-portion types): other exams (2026 SEEs) 8/15, tutorials 5/9, question bank 11/43, model papers 10/28, syllabus 8/14. Diagonalisation had 0 marks despite being ranked #2.
- Archive: 2 close SEE matches (the 25MAC11 papers); 44 older or other-stream papers match partly (Units I and II, or I to III) and have no vector spaces or linear transformations.

## Physics (Quantum Physics & Applications, PYC12)
- CIE format: 3 questions × 15 (7 + 5 + 3), answer any two. The 3-mark part is always a numerical.
- Repeats last year's CIE-1 theory almost verbatim (He–Ne laser, Einstein coefficients/energy density, NA derivation, attenuation causes, electron not in nucleus).
- Numericals reuse tutorial templates with new numbers (modes/V-number, attenuation, uncertainty Δx).
- CIE-1 portion (2026): Unit I photonics (lasers, holography, LIDAR, Mach–Zehnder, fibres) + Unit II QM up to "non-existence of electron in nucleus (relativistic)". No Schrödinger/well/tunnelling in CIE-1 2026; the 2025 CIE-1 did ask the infinite well (10 marks), so check the portion each year.
- CIE-1 2026 (26PYC12, 28 Oct 2026), read from the real paper; CO column printed, no Bloom column:
  - Q1 (a) He–Ne laser construction and working with diagrams (7, CO1); (b) define attenuation, any three reasons (5, CO1); (c) 1500 modes, core 150 µm, NA 0.25: operating wavelength (3, CO1).
  - Q2 (a) state and explain Heisenberg's uncertainty principle + show that an electron cannot exist in the nucleus (7, CO2); (b) recording and reconstruction of a hologram using the amplitude division method (5, CO1); (c) attenuation coefficient of a 1 km fibre, 100 mW in, 70 mW out (3, CO1).
  - Q3 (a) interaction of matter with radiation + energy density in terms of Einstein coefficients (7, CO1); (b) define acceptance angle, derive NA (5, CO1); (c) electron at 2×10⁶ m/s measured to 0.05%: uncertainty in position (3, CO2).
- CIE-1 2025 (25PYC12, 2 Dec 2025), read from the real paper:
  - Q1 (a) interaction of radiation with matter + energy density in terms of Einstein coefficients (7, CO1); (b) electron not in the nucleus using HUP (5, CO2); (c) attenuation coefficient, output 50% of input after 10 km (3, CO2).
  - Q2 (a) He–Ne laser construction and working (7, CO2); (b) define acceptance angle, derive NA (5, CO1); (c) infinite well, probability between 0 and L/2 in the second excited state (3, CO2).
  - Q3 (a) infinite well eigenvalues and eigenfunctions from the Schrödinger equation (7, CO2); (b) define attenuation, any three reasons (5, CO1); (c) electron at 2.16×10⁵ m/s measured to 0.05%: uncertainty in position (3, CO2).
- Measured source rates (CIE-1 2026): earlier CIE-1 paper 8/8 in-portion types asked, other exams 6/9, question bank 8/31, tutorials 3/16, syllabus 9/28. Last year's paper of the same test is the strongest source here, unlike any other course.
- Archive: 5 SEE papers of the same course match closely; 31 older Engineering Physics papers (2014 to 2023) share three of five units (lasers and fibres, quantum mechanics, metals and semiconductors) and have no superconductivity or quantum computation.

## C programming (PSCCS14)
- CIE format: Q1 compulsory (a, b, c × 5), then Q2 or Q3 (3 × 5). Portion 2026: L1–L18 (Unit I computing/overview of C/expressions + Unit II console I/O and statements). No arrays.
- Q1 always has a trace-type part: "write the output" (2025) or "evaluate step by step considering precedence and associativity" (2026).
- CIE-1 2026 asked: Q1 (a) identifier: definition, rules, classify `num2`, `$num1`, `+add`, `a_2`; (b) evaluate `x + y * z / x - y % z` (x=3, y=6, z=10 → 17) and `(a>b) && (b<c) || (a+c>b)` (a=8, b=12, c=6 → 1); (c) switch-case calculator. Q2 (a) differentiate compiler/interpreter and high-level/machine language; (b) console I/O, getchar/putchar with a program; (c) find the errors in 5 snippets. Q3 (a) basic data types + storage classes; (b) electricity bill (first 200 units ₹5, next 200 ₹7, above 400 ₹10); (c) do-while vs while.
- Repeats across papers: identifier rules, switch calculator, storage classes, while vs do-while, formatted/unformatted I/O, "find the error". Lab programs return with new numbers. "Structure of a C program" was in 3/3 earlier papers but not in 2026.
- Measured source rates (CIE-1 2026): earlier CIE-1 papers 5/14, other exams 3/14, lab manual 1/13, notes 2/11, syllabus 5/32.
- Archive: 61 SEE papers from 2014 on match closely, but older "Fundamentals of Computing" papers spend about a fifth on topics no longer taught and never ask unions, bit-fields or dynamic memory.
- Quiz-1 (23 Nov 2026; Units I–II + arrays and strings). Last year's Quiz-1: 20 MCQs (6 theory, 10 predict-the-output, 4 arrays/strings).
- CIE-2 format (same as CIE-1): Q1 compulsory with (a) five predict-the-output items (i–v) for 5 marks, (b) a 5-mark program, (c) a 5-mark part; then Q2 or Q3 (3 × 5).
- CIE-2 portion 2026 (official sheet): Schildt Ch4 (1-D arrays, pointer to an array, passing arrays to functions, strings, 2-D and multidimensional arrays, initialisation, VLAs), Ch5 up to "Initializing Pointers", Ch6 up to "What does main() return?" (general form, scope, arguments, argc/argv, return). Recursion, prototypes, function pointers, malloc, structures, unions and enums are out; last year's portion included them.
- Last year's CIE-2 (19 Jan 2026): Q1 (a) outputs: function returning `i++`; structure passed by value; `strcpy`/`strcat`/`strlen`; float pointer arithmetic; `argc - 1`; (b) e-commerce discount function (lab 7a with new slabs); (c) structure vs union. Q2 (a) pointer: define, declare, initialise; (b) components of a function + recursive factorial; (c) array of structures, salary +30%. Q3 (a) five string functions; (b) malloc/calloc/realloc/free; (c) enum + union payment program.
- In-portion lab programs (PSCL185): binary search; sort descending; discount (lab 10000/5000/1000 at 20/10/5%, the CIE used 5000/3000/1000 at 20/15/10%); warehouse stock as a 2-D array; pass/fail function; contact names with `strcpy`/`strcat`; keyword search with `strstr`; seating 2-D array; matrix addition; swap with pointers; call by value vs reference.
- September 2026 backlog SEE (25PSCCS14), Units III–IV: 2-D initialisation, pointer definition + advantages, four string functions, array definition + increment program, sum via pointers, string palindrome, elements and categories of functions, array of pointers and `*p++`.

## Mechanical (Intro to Mechanical Engineering, ESC134)
- CIE format: 3 questions × 15 (7/8 + 7/8), answer any two. Portion 2026: Unit 1 & 2 (L1–L12).
- **The teacher's Assignment 1 predicted the whole 2026 paper (6/6).** Last year's CIE-1 predicted 0/6 verbatim.
- CIE-1 2026 asked: role of ME in manufacturing industries and marine sectors (8); ferrous vs non-ferrous with examples (7); hydroelectric plant with schematic (7); thermal plant sketch + working + 2 advantages/disadvantages (8); define lathe + working principle (7); sketch and explain any two lathe operations (8).
- CIE-1 2025 asked: nuclear plant; role of ME in energy and marine; material classification + applications; taper turning by swivelling the compound rest; drilling/milling operations (knurling, reaming and counter-boring, up vs down milling).
- Textbook: K. R. Gopalakrishna et al., *Elements of Mechanical Engineering* (Sudha). Use its material classification (Metals → ferrous/non-ferrous; Non-metallic → synthetic/natural) and figures. The teacher's Unit-2 document (lathe, drilling, milling) has the class figures; embed them.
- Syllabus note: "no sketches of machine tools; sketches only to explain operations", but the assignment and paper still ask for lathe sketches, so include both.
- Measured source rates (CIE-1 2026): Assignment 1 8/24 (it covered all six parts, but most of its types did not come), earlier CIE-1 papers 1/19, other exams 0/19, notes 0/8, syllabus 4/39.
- Archive: 39 SEE papers match closely, 14 partly; steam is the main part no longer in the syllabus.

## Electronics (IEC, ESC133): not this student's course
- One of the ESC13x options; this student takes ESC134 (Mechanical). Kept as reference for other students. Archive: 17 SEE papers match closely, 25 partly (older papers carry the 8051 microcontroller).
- From last year's CIE-1: every question had one Unit-I and one Unit-IV part. Bridge rectifier, voltage doubler and full adder from 2 half adders came almost verbatim; Zener design, number conversions/complements and Boolean simplification came as templates with new numbers.
- Notes errors found: (2006)₈ = 1030 in decimal; the full-adder carry needs an OR gate, not AND.

## Kannada Kali (HSCP16K, for non-Kannada speakers)
- Written entirely in Kannada using English letters (transliteration). 30 marks, 1 hour, Units 1 & 2.
- Part A (6 × 1, L1): fill-in MCQs on question words (eenu/yaaru/yaavudu), relation words (snehite, tande, magaLu), locative case (BengaLurinalli), question form (chennagideyaa?), respectful pronouns (ivaru for a father).
- Part B: answer any two of three questions, each 6 + 6:
  - Q1: write the vowels and consonants (swaragaLu, vyanjanagaLu); write 12 lines about yourself.
  - Q2: translate 6 questions to English and answer them in Kannada (parents' names, sub-dialects of Kannada, the five Dravidian languages, friends' names, own or rented house, your name and native place); English meanings + a sentence for 12 words.
  - Q3: rearrange 6 jumbled sentences; brief introduction to the Kannada language.
- Archive: 31 SEE papers match closely.
- Prepare: a memorised 12-line self-introduction, a 6–8 line introduction to Kannada, the alphabet chart, a vocabulary list (family, places, question words, pronouns) each with meaning and one sentence, and jumbled-sentence practice using subject–object–verb order.

## Soft Skills (HSCP15; CIE-2 2026 paper printed HSCP25)
- CIE-2 2026 (7 Dec 2026, Sec A–L, 30 marks, 1 hour, Units 2 & 3), read from the real paper (46 printed marks; answer 30):
  - **Section 1 (Q1, 6 × 1 = 6M, L1, CO2 & CO3):** 6 compulsory MCQs covering Eisenhower Q3 (Slack pings/calls), workplace resilience, long-term career vision, empathy (active listening without judgment), SCAMPER "C" (Combine), and adaptability to software updates.
  - **Section 2 (Q2, 2 × 4 = 8M, L3, CO2 & CO3):** compulsory **unseen short reading/critical-evaluation passage** (3 sentences on excessive dependence on technology weakening independent thinking and creativity): (1) *"Critically examine how excessive dependence on technology can affect independent thinking"*; (2) *"Do you think technology improves human decision-making or limits it? Justify your view."* **Important portion rule:** compulsory sections can test a general skill from an earlier unit (here, critical thinking from Unit 1, which had been marked out of portion for CIE-2) — always include the 1-page unseen-passage critical-evaluation template + 3 current-theme practice passages (`answer-formats.md`).
  - **Section 3 (Q3, unit-wise OR: answer ANY ONE from each unit — NOT any 2 of 3 — 2 × 8 = 16M answered / 32M printed, L3):**
    - Unit 2 (printed "Unit 1" in error, CO2): (A) Eisenhower Matrix for exam + project submission + personal commitment on the same day; **OR** (B) importance of adaptability, resilience and a growth mindset in handling workplace challenges.
    - Unit 3 (printed "Unit 2" in error, CO3): (A) differentiate sympathy and empathy + discuss their significance in workplace and social interactions; **OR** (B) apply SCAMPER to reduce plastic waste on campus.
- **Practice-test template & `course.json` rule:** match the real layout — Section 1 (6 × 1M compulsory MCQs), Section 2 (unseen short passage, 2 × 4M compulsory), Section 3 (unit-wise OR: 1 of 2 eight-mark questions per unit, NOT any 2 of 3). In `course.json`: `[{"compulsory": ["1", "2"], "choose": 0, "from": []}, {"choose": 1, "from": ["3-U2A", "3-U2B"]}, {"choose": 1, "from": ["3-U3A", "3-U3B"]}]`.
- **Engine requirement:** always build `ledger.csv` + frozen `ranking.csv` for Soft Skills even when no past CIE-2 exists (using priors + SEE papers + notes QB), so the book can be scored rigorously afterwards.
- From last year's CIE-1: 6 MCQs; a case study (4 + 4) on persuasion and leading change; 8-mark L3 questions per unit (three pillars of persuasion, SWOC analysis for a teacher or leader, stress techniques and their physiological vs psychological effects including time-outs, Eisenhower matrix for teachers/administrators).
- Questions ask to apply a concept to a given context (student OR workplace/admin). Answers: one-line definition, the named concept terms applied to that context in numbered points, table/diagram, conclusion. Add **2–3 one-line workplace example swaps** under every student-framed 8-mark answer.
- Last year's CIE-1 asked past the notes' "CIE syllabus ends here" line (Eisenhower matrix, adaptability). In CIE-2 2026, 5 Whys and Fishbone did NOT appear (confirmed Unit IV).
- Archive: 2 SEE papers of this course (25HSCP15 Feb 2026, 25HSCP25 Jun 2026). Papers printed HSCP15 before 2025 are a different course (Communicative English).
