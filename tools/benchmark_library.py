"""Measure path coverage, document retrieval and hot vs fresh print work on real inputs."""
import argparse
import hashlib
import json
import math
import os
import re
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path

import library
import print_pdf

# Expected paths/locations are fixed independently of the search engine. No
# dropping tests just because their source file or a parser has disappeared.
CODES = ("MCIDE12", "MCIME09", "MDCE22", "CV501", "AR205", "TCE24", "CVPE782", "IME08",
         "25MAC11", "25MAE11", "25MAM11", "25MAV11")
# Each query gets a realistic filter, not a filename, ID or page number.
# (query, subject, role, extension, expected path suffix, location)
CASES = [
    ("constant solenoid", "maths", "ledger", "csv", "quiz_v2/ledger_2m_v2.csv", "QUIZ-2026-12-4"),
    ("consistent lambda equations", "maths", "ledger", "csv", "quiz_v2/ledger_2m_v2.csv", "QUIZ-2026-12-5"),
    ("vapour compression refrigeration system", "mech", "ledger", "csv", "mech/ledger.csv", "CIE2-2026-3a"),
    ("strcmp str1 str2", "c", "ledger", "csv", "cie2-2026/ledger.csv", "CIE2-2026-3b-iii"),
    ("time independent Schrödinger wave", "physics", "ledger", "csv", "cie2-2026/ledger.csv", "CIE2-2026-3b"),
    ("verbs translate frame", "kannada", "ledger", "csv", "cie2-2026/ledger.csv", "CIE2-2026-3-A"),
    ("sympathy empathy workplace", "softskills", "ledger", "csv", "cie2-2026/ledger.csv", "CIE2-2026-3-U3A"),
    ("E-Commerce Discount Calculator", "c", "deliverable", "pdf", "C_CIE2_Final_Sheet.pdf", "p2"),
    ("ಕರ್ನಾಟಕದ ಪ್ರಸಿದ್ಧ ಸ್ಥಳಗಳು", "kannada", "deliverable", "pdf", "Kannada_CIE2_Final_Sheet.pdf", "p2"),
    ("reamer multipoint cutter", "mech", "deliverable", "pdf", "Mech_CIE2_Final_Sheet.pdf", "p2"),
    ("probability unique position", "physics", "deliverable", "pdf", "Physics_CIE2_Final_Sheet.pdf", "p2"),
    ("machine tools lathe drilling", "mech", "source", "pdf", "Lathe, Drilling and Milling.pdf", "p1"),
    ("refrigeration continuous cooling", "mech", "source", "pdf", "Refrigeration & AC (1).pdf", "p1"),
    ("crystalline structure valence", "mech", "source", "jpg", "image_1.jpg", "image"),
    ("drilling boring reaming", "mech", "source", "jpg", "image_2.jpg", "image"),
    ("department mathematics mobiles", "maths", "source", "jpg", "CIE1-2026-actual.jpg", "image"),
    ("quantum physics ramaiah", "physics", "source", "jpg", "CIE1-2026-actual.jpg", "image"),
    ("acceptable wave functions", "physics", "source", "md", "wavefunction-MaxBorn-notes.md", "line 1"),
    ("assembler preprocessor directives", "c", "source", "doc", "2016-06_CS101-CS201_MAKEUP_0039.doc", "document"),
    ("statistical table simulation", None, "paper", "docx", "MCIME09/F1 SEE.docx", "document"),
    ("QMF bank channel", None, "paper", "docx", "MDCE22/F2 - MDCE22 SEE.docx", "document"),
]


def ms(begin):
    return (time.perf_counter() - begin) * 1000


def latency(values):
    return {"samples": len(values), "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3)}


def disk_files():
    def fail(error):
        raise error
    for base in ("Old papers", "data"):
        for folder, dirs, files in os.walk(library.ROOT / base, onerror=fail):
            dirs[:] = [d for d in dirs if d not in {"edgeprof", "__pycache__", ".pytest_cache"}]
            for f in files:
                rel = (Path(folder) / f).relative_to(library.ROOT).as_posix()
                if rel not in {"data/CATALOG.json", "data/INDEX.md"}:
                    yield rel
    for folder in ("docs", "cie-skill/references"):
        for p in (library.ROOT / folder).rglob("*.md"):
            yield p.relative_to(library.ROOT).as_posix()
    for p in ("README.md", "cie-skill/SKILL.md", "cie-skill/references/priors.json"):
        if (library.ROOT / p).is_file():
            yield p


def evaluate(db, rounds):
    start = time.perf_counter()
    disk = set(disk_files())
    walk = ms(start)
    paths = {r[0] for r in db.execute("SELECT path FROM files")}
    papers = [p for p in disk if p.startswith("Old papers/") and
              p.lower().endswith((".doc", ".docx", ".pdf")) and not p.split("/")[-1].startswith("~$")]
    patterns = {code: re.compile(r"(?<![A-Z0-9])" + code + r"(?![A-Z0-9])", re.I) for code in CODES}
    expected = {code: {p for p in papers if pat.search(p)} for code, pat in patterns.items()}
    upper = [(p.upper(), p) for p in papers]
    values = {"scan": [], "indexed": [], "content": []}
    discrepancies = {}
    ranks = []
    for i in range(rounds):
        for code in CODES:
            t = time.perf_counter()
            # Strong linear baseline: uppercase once and check only plausible boundaries.
            actual = {p for name, p in upper if code in name and patterns[code].search(p)}
            values["scan"].append(ms(t))
            t = time.perf_counter()
            result = library.search(db, code, area="archive", role="paper", limit=0)
            got = {row["path"] for row in result["hits"]}
            values["indexed"].append(ms(t))
            if not expected[code] or got != expected[code] or actual != expected[code]:
                discrepancies[code] = {"missing": len(actual - got), "extra": len(got - actual),
                                       "expected": len(actual)}
        for case, (question, subj, role, ext, suffix, loc) in enumerate(CASES):
            t = time.perf_counter()
            result = library.search(db, question, role=role, ext=ext, subject=subj,
                                    canonical=True if subj else None, content=True, limit=5,
                                    distinct_questions=role == "ledger")
            values["content"].append(ms(t))
            rank = next((j for j, hit in enumerate(result["hits"], 1)
                         if hit["path"].endswith(suffix) and hit["location"] == loc), 0)
            if i == 0:
                ranks.append(rank)
            elif ranks[case] != rank:
                raise ValueError("Search ranking changed across rounds")
    # A false premise discovered during the pilot. Strict search must not
    # report the 2016 paper as mentioning "loader" just to retrieve a hit.
    negative = library.search(db, "assembler loader preprocessor", subject="c",
                              role="source", ext="doc", content=True, limit=0)
    false_matches = sum(hit["path"].endswith("2016-06_CS101-CS201_MAKEUP_0039.doc")
                        for hit in negative["hits"])
    timings = {k: latency(v) for k, v in values.items()}
    return {
        "rounds": rounds, "walk_ms": round(walk, 2), "disk_count": len(disk), "index_count": len(paths),
        "missing": len(disk - paths), "stale": len(paths - disk), "archive_papers": len(papers),
        "archive_queries": len(CODES), "expected_path_hits": sum(map(len, expected.values())),
        "discrepancies": discrepancies, "content_cases": len(CASES), "hit_at_1": ranks.count(1),
        "hit_at_5": sum(bool(r) for r in ranks), "ranks": ranks, "negative_false_hits": false_matches,
        "mrr_at_5": round(statistics.mean(1/r if r else 0 for r in ranks), 4),
        "latency": timings,
        "path_speedup_median": round(statistics.median(values["scan"])/statistics.median(values["indexed"]), 1),
        "library": library.summary(db),
    }


def pdf_metrics(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        return [(hashlib.sha256(page.get_text().encode()).hexdigest(),
                 hashlib.sha256(page.get_pixmap(dpi=96).samples).hexdigest()) for page in doc]


def print_benchmark():
    docs = [
        "data/maths/quiz-2026/quiz_v2/26MAC11_Maths_Quiz_5x2M_ProblemSolving_QA.html",
        "data/c/cie2-2026/build/C_CIE2_Final_Sheet.html",
        "data/kannada/cie2-2026/build/Kannada_CIE2_Final_Sheet.html",
    ]
    fresh, reuse, cases = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        for rel in docs:
            html = library.ROOT / rel
            output = Path(tmp) / html.with_suffix(".pdf").name
            t = time.perf_counter()
            qa = print_pdf.print_sheet(html, output, cache=Path(tmp), force=True)
            fresh.append(ms(t))
            before = pdf_metrics(output)
            for _ in range(5):
                t = time.perf_counter()
                result = print_pdf.print_sheet(html, output, cache=Path(tmp))
                reuse.append(ms(t))
                if not result["cached"]:
                    raise ValueError(f"Unexpected cache miss: {rel}")
            after = pdf_metrics(output)
            old = pdf_metrics(html.with_suffix(".pdf"))
            cases.append({"sheet": html.stem, "pages": qa["pages"], "identical_reuse": before == after,
                          "same_text_as_existing": [x[0] for x in old] == [x[0] for x in before],
                          "same_render_as_existing": [x[1] for x in old] == [x[1] for x in before]})
    return {"cases": cases, "forced": latency(fresh), "reuse": latency(reuse),
            "median_speedup": round(statistics.median(fresh) / statistics.median(reuse), 1)}


def failures(s):
    if s["missing"] or s["stale"] or not s["disk_count"]:
        yield "inventory mismatch"
    if s["discrepancies"]:
        yield "archive path mismatch"
    if s["hit_at_5"] != s["content_cases"] or s["mrr_at_5"] < .85 or s["negative_false_hits"]:
        yield "content ranking"
    if s["latency"]["indexed"]["p95_ms"] > 5 or s["latency"]["content"]["p95_ms"] > 20:
        yield "search latency"
    if "pdf" in s and any(not r["identical_reuse"] for r in s["pdf"]["cases"]):
        yield "PDF reuse"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--pdf", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("positive rounds required")
    with closing(library.connect()) as db:
        result = evaluate(db, args.rounds)
    if args.pdf:
        result["pdf"] = print_benchmark()
    result["failed_gates"] = list(failures(result))
    output = json.dumps(result, indent=2)
    print(output)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf8")
    raise SystemExit(int(bool(result["failed_gates"])))
