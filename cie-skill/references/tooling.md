# Tooling notes (sandbox)

## Reading sources
- Phone photos of papers: crop and zoom the dense parts (code snippets, tables) with PIL before transcribing; small fonts misread easily (commas vs semicolons in `for`).
- Always read the file-reading skill before touching uploads. PDFs: `pdfinfo` + `pdffonts`. No fonts means a scan: rasterize with `pdftoppm -r 60 -png file.pdf p` and view montages (3 pages side by side) to read them.
- docx text: `extract-text file.docx`. **docx figures:** run `scripts/extract_figures.py file.docx outdir` to map each image to the paragraph text before it (this tells you which figure is "Facing", "Thread cutting", etc.) and produce a contact sheet to view.
- **PPT/PPTX notes:** text with `extract-text slides.pptx`; embedded pictures with `scripts/extract_figures.py slides.pptx outdir` (each labelled with its slide number and title). Diagrams drawn with PowerPoint shapes are not pictures: render the deck with `soffice --headless --convert-to pdf slides.pptx`, then `pdftoppm -r 80 -png slides.pdf s` and crop the slide you need. Convert old `.ppt`/`.doc` first with `soffice --headless --convert-to pptx` (or `docx`).
- PDF figures: `pdfimages -png file.pdf prefix`, skip tiny logos (< 120×80 px), contact-sheet the rest.
- Images the student pastes in chat are also on disk under /mnt/user-data/uploads and can be embedded directly.

## Verification
- Python for numericals (math/sympy). Print every intermediate value you put in the PDF.
- C: `scripts/run_c.sh prog.c [input.txt]` compiles with `-Wall -Wextra -std=c11 -pedantic -fno-dollars-in-identifiers`, prints every diagnostic, and runs with a 2 s timeout (exit 124 = infinite loop, 136 = division by zero). Paste the real stdout. `gcc -w` shows UB lines' actual output; still flag them.
- Without `-fno-dollars-in-identifiers`, gcc accepts `$num1` silently, even with `-pedantic`. Several exam "errors" compile with warnings only (`printf("%d", &a)`, `if (x = 10)`), or compile into an infinite loop with a warning (`while (k <= 3);` emits `-Wempty-body` in clang and `-Wmisleading-indentation` in gcc `-Wall` when indented). The compiler confirms; the textbook rule decides the answer.
- For interactive programs, a pseudo-terminal (Python `pty.fork`) gives a transcript that shows typed input, which looks like the exam's "sample output".

## LaTeX (pdflatex, T1/lmodern vector fonts via `assets/template.tex`)
- `assets/template.tex` loads `\usepackage[T1]{fontenc}` and `\usepackage{lmodern}` so output uses Type 1 vector fonts. If you omit `lmodern`/`T1` on a system without `cm-super`, OT1 falls back to blurry bitmap Type 3 fonts on `\$` (use `\symbol{36}` in tt), `\S` (write "Sec."), `\textbullet` (set `\renewcommand{\labelitemi}{$\bullet$}`), and `upquote`/`\textquotesingle`. Check with `pdffonts main.pdf | grep "Type 3"`.
- In `\texttt`: `~` → `\symbol{126}`, `^` → `\symbol{94}`; in normal text `|`, `<`, `>` must be in math mode.
- `\lstinline` breaks inside tabularx; use longtable/tabular with escaped `\texttt{}` instead. `lstlisting` works inside tcolorbox environments.
- `longtable` and `graphicx` are already loaded in `assets/template.tex` (load them explicitly if writing a custom preamble). Wrap wide TikZ figures in `\resizebox{\linewidth}{!}{...}`.
- When generating LaTeX from Python, use `r"..."` (double-quoted raw strings) for any text containing `''` closing quotes.
- Run `scripts/check_pdf.sh main.tex [montage_dir]` (compiles twice automatically into `<tex_dir>`, checks errors/overfull boxes/Type 3 fonts, and writes 6-up montages to `<tex_dir>/montages/montage_*.png` by default) and inspect the montages.

## Local Windows build (no LaTeX, no poppler, no gcc)
- **PDF:** write the book as HTML (CSS `@page`; no forced page break per section, see `answer-formats.md` "Page layout"; maths as MathML, which Edge renders) and print it with Edge headless: `msedge.exe --headless=new --disable-gpu --no-pdf-header-footer --user-data-dir=<folder> --print-to-pdf=<out.pdf> file:///<path>/book.html`. Without `--user-data-dir` it can fail silently.
- **Page images** (visual QA, and reading scanned PDFs): PyMuPDF, `page.get_pixmap(dpi=75).save("pgNN.png")`.
- **C:** clang (`C:\Program Files\LLVM\bin\clang.exe`) targets MSVC, so `long` is 4 bytes. Recent clang makes `a < b < c` and pointer-type mismatches errors: add `-Wno-error=parentheses -Wno-error=incompatible-pointer-types -D_CRT_SECURE_NO_WARNINGS` to compile exam snippets as gcc would, and still answer by the textbook rule.
- **Old Word `.doc`** without LibreOffice: read the text with Word over COM, or pull printable byte runs out of the file with Python.
- Bash heredocs on Windows mangle backslashes inside Python strings (`\n`, `\b`): write scripts with an editor tool instead.

## Context budget (local sessions)
Measured on the five CIE-2 builds (3–4 Dec 2026, Opus, 400K-token window that auto-compacts at 92%): every subject session filled the window and auto-compacted, the C session three times. Of what went in, page images were 20–40% (82 images = 212K tokens in one session), Claude's own file writing and thinking 35–45%, command output 10–25%. An image costs about width × height / 750 tokens: a 2000 × 1400 px page is ~3,700 tokens, a 600 × 850 px page ~700. Every later call re-reads the whole context, so a full context also burns the 5-hour limit (one session re-read 36M tokens over 158 calls) and slows each step. Quality stays the same with these rules:
- **Visual QA in a subagent.** It opens the page images and returns text only: page number, defect, location, and "pages checked: N of N". The images never enter the main session, which only reads the verdict and fixes.
- **Low resolution first.** Render QA pages at 60–75 dpi, or as 3 × 4 montages (~300 tokens a page), for layout. Crop the suspect area at full dpi only when a defect is suspected.
- **Check text with code, not eyes.** PyMuPDF `get_text()` for page count, empty pages, leftover pointers (`§`, `see `, `...`), wrong or missing numbers and text past the margins. Look at images only for what code cannot judge (overlaps, clipped figures, layout).
- **Re-view only what changed.** After a fix, render and check the pages that changed, not the whole book.
- **Read each scan once.** Transcribe photos and scanned PDFs (in a subagent) to `data/<course>/sources/<name>.md`; later steps and later sessions read the text, not the images.
- **Write in pieces.** Keep content in several files under ~30K characters and change them with Edit. A Write puts the whole file in the context again: rewriting a 135K-character file costs ~35K tokens each time.
- **Short command output.** Print counts and failures (e.g. "140 compiled, 0 failed"), never full logs or whole files.
- **Hand off early.** At ~50% context, update the handoff and continue in a fresh session from it, instead of running into auto-compaction (which loses detail and costs one full-context call).

## Delivery
Copy to /mnt/user-data/outputs/ and call present_files as soon as the first clean build exists; refine afterwards. In a local session without tool-call limits, check every page first (lessons-log 48).
