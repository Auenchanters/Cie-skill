# GIVE THIS TO YOUR AI AGENT

Copy the prompt below and paste it into Claude Code (or any AI agent that can run terminal commands). It downloads and installs the skill, then asks you for your exam material.

```text
Set up the CIE skill from https://github.com/Auenchanters/CIE_skill and use it to make my exam answer book.

1. Get the repo. If there is no CIE_skill folder here, run:
   git clone https://github.com/Auenchanters/CIE_skill.git
   If it is already here, run git pull inside it to get the latest version.
2. Install the skill. Copy the CIE_skill/cie-skill folder into ~/.claude/skills/
   (on Windows: %USERPROFILE%\.claude\skills\), replacing any older copy.
   If you are not Claude Code, read cie-skill/SKILL.md and the files in
   cie-skill/references/ and follow them as your instructions instead.
3. Check the tools the skill needs: Python 3 with Pillow, pdflatex with the
   tcolorbox, listings and tikz packages, poppler-utils (pdftoppm, pdfinfo,
   pdffonts) and gcc. Install anything missing, or tell me exactly what to install.
4. Ask me for my material: the course and exam date, the model question paper,
   past CIE/SEE papers, the question bank, the syllabus (the official portion
   for this test), my notes (PDFs, slides, Word files or photos), anything
   extra such as the teacher's assignment, and the course.zip from an earlier
   test if I have one. Wait for my reply.
5. Using the cie-skill skill, build my PDF answer book from what I send,
   following SKILL.md step by step.
```

---

# CIE Skill: exam answer books with Claude

A [Claude skill](https://support.claude.com/en/articles/12512180-using-skills-in-claude) that turns your course material into a **PDF answer book** for a college internal exam (CIE / IA / mid-term / SEE). Every likely question is written in exam wording with its marks, followed by the answer exactly as you should write it, using your class's own diagrams. Every program is compiled and every numerical is computed. After the exam, it scores how close it got.

Built and tested on first-semester CIE-1 papers at Ramaiah Institute of Technology (MSRIT), Bengaluru, October 2026. It works for any course and college; the MSRIT patterns are just a head start.

---

## What's new in this version: a ranking you can check

The book still answers every question type in your portion. What changed is how it decides the **order** you study in. Until now Claude marked priority by hand with stars. Now a small program (`cie-skill/scripts/cie.py`) does it from counted evidence:

1. Every question from every source (past papers, bank, tutorials, assignment, syllabus) goes into one list, the **ledger**.
2. Repeats are linked: the same question, the same question with new numbers, or the same kind of question.
3. For your course, it measures how often each kind of source actually came in the paper. Last year's paper was a great guide in physics and a poor one in mechanical, so this is measured, never assumed.
4. Every question type gets a score and a **tier**: Tier 1 first, then Tier 2, then Tier 3. Nothing in your portion is dropped.
5. Before you trust the order, it is **tested** on a past paper it was not allowed to see, and compared with three simple orders (the old star rule, the question bank's own order, and "most documents first"). If the old star rule or "most documents first" does better, the book says so and uses that order.
6. The order is **frozen** before the exam, so after the exam it can be scored honestly against the real paper.

---

## Does it work?

Hand-made answer books, CIE-1, October 2026:

| Exam | Method | Result |
|---|---|---|
| Maths | Guessing a "most likely paper" | ❌ 1 of 12 parts exact. This is why the skill no longer guesses. |
| Physics | Answering the whole question bank | ✅ 9/9 parts covered |
| C programming | Full answer book, all code run | ✅ 9/9 parts on topic, 7 fully answered (one "find the errors" part was thin; fixed in this version) |
| Mechanical | Teacher's assignment first | ✅ 6/6 parts were assignment questions |

The ranking program on the same four papers. Each ranking was built only from material that existed before the exam, frozen, then scored against the real paper. Papers print 45 marks and you answer 30. "Best marks" means the most you could score answering only questions the book had, under the paper's choice rule.

| Course | Marks the material covered (of 45) | Best marks studying Tier 1 only | Tier 1 + 2 | Against the simple orders |
|---|---|---|---|---|
| Physics | 45 | 30 of 30 | 30 of 30 | better than two, tied with one |
| Maths | 45 | 18 of 30 | 30 of 30 | better than two, tied with one |
| C programming | 42.5 | 17.5 of 30 | 27.5 of 30 | tied with two, better than one |
| Mechanical | 41.5 | 22.5 of 30 | 30 of 30 | better than all three |

What this does and does not show:
- Studying Tier 1 and Tier 2 would have reached 27.5 to 30 of 30 on all four papers. Tier 1 alone would not: in maths and C it reached about 18 of 30.
- Two 5-mark parts were in Tier 3, which is why the book still answers Tier 3.
- Each result rests on one paper of 9 to 12 parts. That is a small sample. On older papers, where little dated material existed before them, the simple orders did as well or better.
- It does not predict the exact paper. No tool we found does; published accuracy claims for such tools define nothing.

The lesson: **cover everything, order your study by evidence, never bet on a shortlist.** The full evidence is in [`cie-skill/references/lessons-log.md`](cie-skill/references/lessons-log.md).

---

## Download

**Easiest:** download **[`dist/cie-skill.zip`](https://github.com/Auenchanters/CIE_skill/raw/main/dist/cie-skill.zip)**. Don't unzip it; you upload the zip as it is.

**Or clone the repo:**

```bash
git clone https://github.com/Auenchanters/CIE_skill.git
```

---

## Install

### On claude.ai (web) or the Claude desktop app

1. In **Settings**, turn on **Code execution and file creation**. The skill needs it to compile code and build the PDF.
2. Open the **Skills** settings (**Settings → Capabilities → Skills**; in newer versions, **Customize → Skills**).
3. Click **Upload skill** and choose `cie-skill.zip`.
4. Make sure the **cie-skill** toggle is on.

Menus move between app versions. If you can't find it, follow Anthropic's official guide: [Using Skills in Claude](https://support.claude.com/en/articles/12512180-using-skills-in-claude). Skills availability depends on your plan; the guide says which plans include it.

### In Claude Code

```bash
git clone https://github.com/Auenchanters/CIE_skill.git
mkdir -p ~/.claude/skills
cp -r CIE_skill/cie-skill ~/.claude/skills/
```

On Windows, copy the `cie-skill` folder into `%USERPROFILE%\.claude\skills\`.

Claude Code runs on your own machine, so it needs: Python 3 with Pillow, a LaTeX install with `pdflatex` (TeX Live or MiKTeX, with tcolorbox, listings and tikz), poppler-utils (`pdftoppm`, `pdfinfo`, `pdffonts`), `gcc`, and optionally LibreOffice for reading PPT slides. claude.ai already has all of these.

---

## How to use it

**1. Start a chat and say what you need**, for example:

> Use the CIE skill to make an answer book for Programming in C, CIE-1 on 29 Oct.

**2. Claude will ask you for these. Send as many as you have:**

| # | What | Why it matters |
|---|---|---|
| 1 | **Model question paper.** Also last year's CIE/SEE paper and the question bank, if you have them. | Shows the format and the questions that repeat, and gives the ranking a paper to be tested on. |
| 2 | **Syllabus.** Ideally the official portion for this test (the "CIE-1 syllabus" sheet). | Stops it wasting your time on topics outside the portion. |
| 3 | **Notes, if you have them.** Teacher's PDFs, PPT slides, Word files, or photos of notes and slides. | Answers use your class's diagrams and wording, which is what examiners mark against. |
| 4 | **Anything extra.** Teacher's assignment, lab programs, tutorials, hints from class ("do the assignment first"), the exam date and time. | The teacher's assignment covered all 6 parts of the mechanical paper. |
| 5 | **Your course folder from an earlier test** (`course.zip`), if you have one. | Claude forgets everything between chats. The folder holds your course's question list and past scores. |

Missing something? Say so; it continues with what you have and tells you what that costs. With no past paper there is nothing to test the order on, so the book says the order is low-confidence (it still answers everything).

**Where to find past papers:** your college library may keep an archive of old semester-end papers going back years (MSRIT's has SEE papers from 2014 on; it has no CIE papers). Last year's paper with the same course code is worth more than many older ones: older papers come from older syllabuses and only partly match yours.

You never run any commands yourself. You talk to Claude; running the ranking program is Claude's job.

**3. You get a PDF answer book and a course folder**, with:
- A "How to use this book" box: paper format, **how reliable this is** (the result of testing the order on a past paper, or a plain statement that no past paper existed), and how to write for full marks.
- Every question in exam wording with marks, then the full answer. Each question shows its tier and where it came from (for example "asked CIE-1 2025; in Assignment 1"). Questions whose portion is unclear are marked *uncertain portion*.
- Practice sets for question types that need drilling (C "write the output", "find the errors", numerical templates).
- An order of study that fits the time you have left.
- `course.zip`: keep it, and send it back for the next test or for scoring after the exam.

Claude may also offer a **practice paper** in the layout of last year's paper. It is practice, not a prediction of the real paper.

**4. After the exam**, send a photo of the actual paper (and your `course.zip`):

> Here's the actual paper. Score the answer book against it.

You get the verdict first, then a part-by-part table: what the book had, which tier it was in, and what was missed. The score is saved in your course folder, so the ranking for your next test (CIE-2, for example) learns from this one.

---

## Tips for the best result

- **Get the official portion for this test.** Guessing the portion from lesson numbers was the biggest early mistake.
- **Upload the teacher's assignment.** For mechanical, it covered the whole paper; last year's paper had none of it word for word.
- **Send your actual notes, not generic ones.** Examiners mark against the class's own diagrams and definitions.
- **Get last year's paper for your exact course code.** It is the paper the ranking is tested on. Papers from other sections help too.
- **Keep your course folder.** Send `course.zip` back each time; the next ranking learns from your earlier scores.
- **Study Tier 1 first, but don't skip Tier 2 or 3.** In C, Tier 1 alone reached 17.5 of 30, and two 5-mark parts on the real papers were in Tier 3.

---

## What's inside

```
CIE_skill/
├── cie-skill/                    # the skill itself (what gets uploaded)
│   ├── SKILL.md                  # workflow Claude follows
│   ├── references/
│   │   ├── prediction-engine.md  # how Claude labels the ledger and runs the ranking program
│   │   ├── priors.json           # source rates measured on four real CIE-1 papers
│   │   ├── lessons-log.md        # scoreboards + 35 lessons from real papers
│   │   ├── msrit-patterns.md     # paper formats per course, real 2025/2026 papers, the library archive
│   │   ├── answer-formats.md     # how to write each question type for full marks
│   │   ├── c-error-drills.md     # 18 verified "find the errors" items for C
│   │   └── tooling.md            # reading PDFs/PPTs/photos, compiling, LaTeX fixes
│   ├── scripts/
│   │   ├── cie.py                # the ranking program (Python standard library only)
│   │   ├── check_pdf.sh          # compile + visual check of the answer book
│   │   ├── run_c.sh              # strict compile and run for C programs
│   │   └── extract_figures.py    # pull diagrams out of teacher's Word/PPT notes
│   └── assets/template.tex       # answer-book LaTeX template
├── tests/                        # tests for cie.py, with two made-up courses as fixtures
├── docs/v2-spec.md               # the ranking program's specification
├── dist/
│   ├── cie-skill.zip             # ready to upload
│   └── cie-skill.skill           # same package, .skill extension
└── tools/package.py              # rebuilds dist/ after you edit the skill
```

`data/` and `Old papers/` are deliberately not in the repo: they hold real department papers and course material, which stay on the student's own machine. `tests/` and `docs/` are not in the upload package either.

---

## Running the tests

The ranking program has 52 tests. They need Python 3.9 or newer and pytest:

```bash
python -m pytest tests -q
```

---

## Updating the skill

1. Edit files inside `cie-skill/` (for example, add your course's paper format to `references/msrit-patterns.md`, or your exam results to `references/lessons-log.md`).
2. Rebuild the packages: `python3 tools/package.py`
3. Commit and push, then re-upload `dist/cie-skill.zip` in Claude (uploading again replaces the old version).

Scored a paper with it? Open an issue or a pull request with the course, the method, and what matched. Every result makes the next prediction better.

---

## Limitations

- The patterns come from one stream (AI&DS, physics cycle) in one semester. Other sections, cycles and teachers can set papers differently.
- It improves your odds; it does not guarantee the paper. Use the tiers to order your study, not to skip topics.
- A course usually has one or two past papers, so every measured rate is a small sample, and each test of the ranking rests on one paper.
- Many question types tie on score. Tied types share a tier, which can make Tier 1 large (physics: 25 of 51 types).
- The program matches question text, which works poorly on formulas; Claude's labels of each question's type carry the maths.
- Where your notes don't cover something, it uses standard textbook content and says so. Check those answers against your class material.
- It's a study tool for preparing before the exam.
