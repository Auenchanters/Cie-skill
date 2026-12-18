#!/usr/bin/env python3
"""cie.py: rank exam question types from counted evidence and backtest the ranking on held-out past papers.

Contract: docs/v2-spec.md. Standard library only, Python >= 3.9.
Exit codes: 0 success, 1 validation failure, 2 usage error.
"""
import argparse
import bisect
import csv
import difflib
import hashlib
import itertools
import json
import math
import os
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone

COLUMNS = ["id", "doc", "source_type", "exam_kind", "session", "q", "part", "marks", "unit", "topic",
           "qtype", "format", "co", "bloom", "portion", "same_as", "text_quality", "text"]
REQUIRED = ["id", "doc", "source_type", "text"]
PAPER_REQUIRED = ["exam_kind", "session", "q", "marks"]
SOURCE_TYPES = ["paper", "assignment", "hint", "qb", "model", "tutorial", "lab", "notes", "syllabus"]
FORMATS = ["theory", "derivation", "numerical", "program", "output", "errors", "diagram", "differentiate",
           "short", "other"]
PORTIONS = ["in", "out", "uncertain"]
QUALITIES = ["verbatim", "summary"]
DRILL_FORMATS = ["numerical", "output", "errors", "program"]
NON_PRACTICE = {"paper", "syllabus", "hint"}
PRIORS = {"assignment": 0.31, "hint": 0.60, "past_same": 0.43, "past_other": 0.28, "tutorial": 0.39,
          "lab": 0.10, "qb": 0.28, "model": 0.37, "notes": 0.16, "syllabus": 0.23}  # = references/priors.json
KINDS = list(PRIORS)
DEFAULTS = {"default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]}, "papers": {},
            "half_life_years": 2.0, "prior_strength": 4, "tier_shares": [0.5, 0.85],
            "hint_cap": 5, "uncertain_weight": 0.5, "format_weights": {}}
COVERED = ("verbatim", "reworded", "new-numbers", "type")
HIT_LEVELS = ("verbatim", "reworded", "new-numbers", "type", "topic", "miss")
LINKS = {"same_as": 0, "verbatim": 1, "template": 2}  # relations that merge rows into items, strongest first
UK_US = {
    "initialise": "initialize", "initialised": "initialized", "initialising": "initializing",
    "initialisation": "initialization", "diagonalise": "diagonalize", "diagonalised": "diagonalized",
    "diagonalisation": "diagonalization", "normalise": "normalize", "normalised": "normalized",
    "normalisation": "normalization", "vapour": "vapor", "vaporisation": "vaporization",
    "colour": "color", "behaviour": "behavior", "centre": "center", "fibre": "fiber",
    "fibres": "fibers", "metre": "meter", "metres": "meters", "litre": "liter", "litres": "liters",
    "analyse": "analyze", "analysed": "analyzed", "prioritise": "prioritize", "recognise": "recognize",
    "minimise": "minimize", "maximise": "maximize", "programme": "program", "modelling": "modeling",
    "tunnelling": "tunneling", "travelling": "traveling", "characterise": "characterize",
}
DIAGRAM_PHRASES = (
    "with the help of a neat block diagram", "with the help of neat block diagram",
    "with the help of a neat sketch", "with the help of neat sketches", "with the help of neat sketch",
    "with the help of a neat diagram", "with the help of neat diagrams", "with the help of neat diagram",
    "with a neat block diagram", "with neat block diagram", "with a block diagram", "with block diagram",
    "with a neat sketch", "with a neat diagram", "with neat sketches", "with neat sketch",
    "with neat diagrams", "with neat diagram", "with a sketch", "with a diagram", "with sketch",
)
LEAD = [tuple(p.split()) for p in DIAGRAM_PHRASES + (
    "a short note on", "short note on", "a note on", "note on",
    "explain", "define", "describe", "discuss", "illustrate", "write", "state", "derive", "obtain",
    "briefly", "and")]
TAIL = [tuple(p.split()) for p in DIAGRAM_PHRASES]
NEG = {"not", "no", "never", "non"}
NEG_PREFIXES = ("non", "un", "in", "im", "ir", "il", "dis")
NOT_NEG_PAIRS = {
    ("inside", "side"), ("inline", "line"), ("inbuilt", "built"), ("income", "come"),
    ("inform", "form"), ("uniform", "form"), ("invert", "vert"), ("index", "dex"),
    ("input", "put"), ("integer", "teger"), ("union", "ion"), ("unit", "it"),
    ("until", "til"), ("under", "der"), ("import", "port"), ("impact", "pact"),
    ("include", "clude"), ("display", "play"), ("discuss", "cuss"), ("distance", "tance"),
    ("distinct", "tinct"), ("divide", "vide"), ("diagram", "gram"), ("diesel", "esel"),
    ("inlet", "let"), ("inset", "set"), ("inner", "ner"), ("infer", "fer"),
    ("intake", "take"), ("inflow", "flow"), ("inward", "ward"), ("insert", "sert"),
    ("indent", "dent"), ("intent", "tent"), ("invent", "vent"), ("invest", "vest"),
    ("image", "age"), ("imply", "ply"), ("iron", "ron"), ("unary", "ary"), ("unify", "ify"),
    ("dispatch", "patch"), ("displace", "place"), ("dispose", "pose"), ("distort", "tort"),
    ("distribute", "tribute"), ("distal", "tal"),
    ("improve", "prove"), ("impart", "part"), ("impose", "pose"), ("infix", "fix"), ("insure", "sure"),
}
SHORT_STOP = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "or", "is", "are", "was",
    "be", "as", "it", "its", "we", "if", "do", "so", "no", "not", "and", "but", "all",
    "any", "can", "may", "has", "had", "how", "why", "who", "you",
    "per", "via", "use", "get", "set", "out", "new", "own", "etc", "eg", "ie", "vs", "fig", "eq",
}
SUP_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
SUB_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-")
SUP_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+")
SUB_RUN = re.compile(r"[₀₁₂₃₄₅₆₇₈₉₊₋]+")
QUOTED_LIT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])\'')
C_ESC = re.compile(r"(?<!\\)((?:\\\\)*)\\([ntr0])")
STANDALONE_ESC = re.compile(r"(?<!\\)\\([ntr0])(?![a-zA-Z])")
LATEX_ENV = re.compile(r"\\(?:begin|end)\{[^}]*\}")
LATEX_CMD = re.compile(r"\\([a-zA-Z]{2,})")
LATEX_KEEP = {
    **{k: k for k in (
        "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
        "log", "ln", "exp", "det", "lim", "max", "min", "sup", "inf", "gcd", "lcm", "rank", "ker", "dim",
        "arg", "deg", "int", "iint", "iiint", "oint", "sum", "prod", "sqrt", "partial", "nabla", "infty",
        "approx", "equiv", "pm", "mp", "times", "div", "cap", "cup", "subset", "subseteq", "supset",
        "supseteq", "forall", "exists", "implies", "iff", "perp", "parallel",
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda",
        "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
    )},
    "varepsilon": "epsilon", "vartheta": "theta", "varpi": "pi", "varrho": "rho",
    "varsigma": "sigma", "varphi": "phi",
    "le": "leq", "leq": "leq", "ge": "geq", "geq": "geq", "in": "in",
    "neq": "not eq", "ne": "not eq", "notin": "not in", "nleq": "not leq", "ngeq": "not geq",
    "not": "not", "neg": "not", "lnot": "not", "land": "and", "lor": "or",
}
UNICODE_MATH = {
    "≠": " not eq ", "≤": " leq ", "≥": " geq ", "≈": " approx ", "≡": " equiv ",
    "≉": " not approx ", "≢": " not equiv ", "∈": " in ", "∉": " not in ",
    "⊄": " not subset ", "⊈": " not subseteq ", "⊅": " not supset ", "⊉": " not supseteq ",
    "∦": " not parallel ", "∤": " not div ",
    "±": " pm ", "∓": " mp ", "×": " times ", "÷": " div ", "∫": " int ", "∑": " sum ",
    "∏": " prod ", "√": " sqrt ", "∇": " nabla ", "∞": " infty ",
    "¬": " not ", "∩": " cap ", "∪": " cup ", "⊂": " subset ",
    "⊆": " subseteq ", "⊃": " supset ", "⊇": " supseteq ", "∀": " forall ", "∃": " exists ",
    "⊥": " perp ", "∥": " parallel ",
    "α": " alpha ", "β": " beta ", "γ": " gamma ", "δ": " delta ", "ε": " epsilon ", "ϵ": " epsilon ",
    "ζ": " zeta ", "η": " eta ", "θ": " theta ", "ϑ": " theta ", "ι": " iota ", "κ": " kappa ",
    "λ": " lambda ", "μ": " mu ", "ν": " nu ", "ξ": " xi ", "π": " pi ", "ϖ": " pi ",
    "ρ": " rho ", "ϱ": " rho ", "σ": " sigma ", "ς": " sigma ", "τ": " tau ", "υ": " upsilon ",
    "φ": " phi ", "ϕ": " phi ", "χ": " chi ", "ψ": " psi ", "ω": " omega ",
    "Γ": " gamma ", "Δ": " delta ", "Θ": " theta ", "Λ": " lambda ", "Ξ": " xi ",
    "Π": " pi ", "Σ": " sigma ", "Φ": " phi ", "Ψ": " psi ", "Ω": " omega ",
}
UNICODE_MATH_RE = re.compile("[" + "".join(re.escape(k) for k in UNICODE_MATH) + "]")
TOKEN = re.compile(r"(?<![\w.])-(?:\d+(?:\.\d+)?|\.\d+)|\d+(?:\.\d+)?|(?<![\w.])\.\d+|[^\W\d_]+")
SESSION = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
MARKS = re.compile(r"[0-9]+(?:\.[0-9]+)?")
ASCII_INT = re.compile(r"[0-9]+")
ASCII_SCORE = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
META_COLS = ("id", "doc", "source_type", "exam_kind", "session", "q", "part", "marks",
             "unit", "topic", "qtype", "format", "co", "bloom", "portion", "same_as", "text_quality")
COURSE_KEYS = {"course", "target"} | set(DEFAULTS)
TARGET_KEYS = {"exam_kind", "session"}
PAPER_CFG_KEYS = {"choice"}
CHOICE_KEYS = {"compulsory", "choose", "from"}
MAX_HIST_COUNT = 10**9
ORDER_DESC = {
    "v2": "this engine's score order",
    "stars": "the old star rule: past-paper, assignment and hint types tied in band 1, then bank, model, "
             "tutorial, lab and syllabus types tied in band 2, then notes-only tied in band 3",
    "bank_order": "the question bank in its own order, then everything else tied as one block",
    "count": "types found in the most documents first",
}
VERB = {"wins": "beats", "ties": "ties with", "loses": "loses to"}
IN_PORTION_YIELDS = ("Only in-portion types are counted: a type whose rows are all marked out of portion cannot "
                     "be asked, so it is left out of touched and asked.")


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def most_common(values):
    """Most frequent non-empty value, ties broken alphabetically; '' when there is none."""
    c = Counter(v for v in values if v)
    return min(c, key=lambda v: (-c[v], v)) if c else ""


def months(session):
    y, m = session.split("-")
    return int(y) * 12 + int(m)


def num(x):
    return "" if x is None else f"{round(x, 2):g}"


def pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def write_csv(path, header, rows):
    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
    except OSError as e:
        fail(f"cannot write {path}: {e}", 2)


def _reject_json_const(c):
    raise ValueError(f"invalid JSON constant: {c}")


def _load_json(f):
    return json.load(f, parse_constant=_reject_json_const)


def _finite_float(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} must be a number, got {v!r}")
    try:
        x = float(v)
    except OverflowError:
        raise ValueError(f"{name} overflows float: {v!r}")
    if not math.isfinite(x):
        raise ValueError(f"{name} must be finite, got {v!r}")
    return x


def _strict_int(v, name):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{name} must be an integer, got {v!r}")
    return v


def _qlabel(q, name):
    if isinstance(q, bool) or not isinstance(q, (str, int)):
        raise ValueError(f"{name} entry must be a string or integer, got {q!r}")
    raw_s = str(q)
    if CTRL_RE.search(raw_s):
        raise ValueError(f"{name} contains a control character")
    s = raw_s.strip()
    if not s:
        raise ValueError(f"{name} contains an empty question label")
    return s


def write_json(path, obj):
    text = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as e:
        fail(f"cannot write {path}: {e}", 2)


def write_md(path, lines):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines).rstrip() + "\n")
    except OSError as e:
        fail(f"cannot write {path}: {e}", 2)


def table(header, rows):
    cell = lambda v: re.sub(r"\\*\|", lambda m: "\\" * (2 * (len(m.group(0)) - 1) + 1) + "|",
                            str(v)).replace("\r", " ").replace("\n", " ")
    return (["| " + " | ".join(cell(h) for h in header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows] + [""])


def short(text, n=70):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 3].rstrip() + "..."


def outdir(path):
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        fail(f"cannot create output directory {path}: {e}", 2)
    return path


# ---------------------------------------------------------------- ledger (spec 3)

def read_ledger(path):
    """Rows (every known column present, '' when missing) and the list of validation errors."""
    raw, errors = [], []
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:  # -sig: tolerate the BOM Excel writes
            reader = csv.reader(f)
            header_raw = next(reader, None)
            if header_raw is None:
                return [], ["ledger has no header row"]
            if any(CTRL_RE.search(h) for h in header_raw):
                errors.append("header contains a control character")
            header = [h.strip() for h in header_raw]
            if any(not h for h in header):
                errors.append("header contains an empty column name")
            for dup, cnt in sorted(Counter(h for h in header if h).items()):
                if cnt > 1:
                    errors.append(f"duplicate column '{dup}' in header")
            ncols = len(header)
            for i, vals in enumerate(reader):
                at = f"line {i + 2}"
                if len(vals) > ncols:
                    errors.append(f"{at}: extra column(s) {vals[ncols:]!r} (unquoted comma in a field?)")
                if len(vals) < ncols:
                    errors.append(f"{at}: fewer columns than header (truncated row?)")
                r = {}
                for k, v in zip(header, vals):
                    if k and k not in r:
                        if k in META_COLS and CTRL_RE.search(v):
                            errors.append(f"{at}: column '{k}' contains a control character")
                        r[k] = v.strip()
                raw.append(r)
    except OSError as e:
        fail(f"cannot read ledger {path}: {e}", 2)
    except (UnicodeDecodeError, csv.Error) as e:
        return [], [f"cannot parse ledger {path}: {e}"]
    errors += [f"missing required column '{c}'" for c in REQUIRED if c not in header]
    if not raw and not errors:
        errors.append("ledger has no rows")
    ids = {r.get("id", "") for r in raw}
    rows, seen = [], set()
    doc_st, doc_ek, doc_se, doc_marks = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(list)
    for i, r in enumerate(raw):
        row = {c: r.get(c, "") for c in COLUMNS}
        at = f"line {i + 2} ({row['id'] or 'no id'})"
        errors += [f"{at}: empty '{c}'" for c in REQUIRED if c in header and not row[c]]
        if row["id"] in seen:
            errors.append(f"{at}: duplicate id")
        seen.add(row["id"])
        if re.search(r"\s", row["id"]):
            errors.append(f"{at}: id contains a space")
        for col, allowed in (("source_type", SOURCE_TYPES), ("format", FORMATS), ("portion", PORTIONS),
                             ("text_quality", QUALITIES)):
            if row[col] and row[col] not in allowed:
                errors.append(f"{at}: unknown {col} '{row[col]}' (allowed: {', '.join(allowed)})")
        mv = None
        if row["marks"]:
            if not MARKS.fullmatch(row["marks"]):
                errors.append(f"{at}: marks '{row['marks']}' is not a number")
            else:
                val = float(row["marks"])
                if not math.isfinite(val):
                    errors.append(f"{at}: marks '{row['marks']}' is not a finite number")
                else:
                    mv = val
        if row["session"] and not SESSION.fullmatch(row["session"]):
            errors.append(f"{at}: session '{row['session']}' is not YYYY-MM")
        if row["source_type"] == "paper":
            errors += [f"{at}: paper row without '{c}'" for c in PAPER_REQUIRED if not row[c]]
            if row["doc"] and row["exam_kind"]:
                doc_ek[row["doc"]].add(row["exam_kind"])
            if row["doc"] and row["session"]:
                doc_se[row["doc"]].add(row["session"])
            if row["doc"] and mv is not None:
                doc_marks[row["doc"]].append(mv)
        elif row["source_type"] and row["exam_kind"]:
            errors.append(f"{at}: non-paper row ({row['source_type']}) must not set exam_kind '{row['exam_kind']}'")
        if row["doc"] and row["source_type"]:
            doc_st[row["doc"]].add(row["source_type"])
        if row["same_as"]:
            if row["same_as"] == row["id"]:
                errors.append(f"{at}: same_as points to its own id")
            elif row["same_as"] not in ids:
                errors.append(f"{at}: same_as '{row['same_as']}' is not an id in the ledger")
        row["_i"], row["_marks"] = i, mv
        rows.append(row)
    for d, vals in sorted(doc_st.items()):
        if len(vals) > 1:
            errors.append(f"doc '{d}': conflicting source_type values ({', '.join(sorted(vals))})")
    for d, vals in sorted(doc_ek.items()):
        if len(vals) > 1:
            errors.append(f"paper '{d}': conflicting exam_kind values ({', '.join(sorted(vals))})")
    for d, vals in sorted(doc_se.items()):
        if len(vals) > 1:
            errors.append(f"paper '{d}': conflicting session values ({', '.join(sorted(vals))})")
    for d, vals in sorted(doc_marks.items()):
        tot = sum(vals)
        if not math.isfinite(tot):
            errors.append(f"paper '{d}': total marks overflow")
        elif tot <= 0:
            errors.append(f"paper '{d}': total marks must be > 0")
    return rows, errors


def load(path):
    rows, errors = read_ledger(path)
    if errors:
        for e in errors:
            print("ERROR " + e, file=sys.stderr)
        fail(f"{len(errors)} problem(s) in {path}; run: python cie.py validate LEDGER", 1)
    for r in rows:
        prep(r)
    return rows, match(rows)


# ---------------------------------------------------------------- matching (spec 5)

def is_num(t):
    if not t:
        return False
    s = t[1:] if t[0] == "-" else t
    return bool(s) and (s[0].isdecimal() or (len(s) > 1 and s[0] == "." and s[1].isdecimal()))


def _canon_tok(t):
    if t.startswith("-."):
        return "-0" + t[1:]
    if t.startswith("."):
        return "0" + t
    return UK_US.get(t, t)


def normalise(text):
    """Token list, masked token list (numbers -> '#') and the numbers in order."""
    # NFC first so decomposed negated symbols (e.g. '=\u0338', '∈\u0338') recompose to '≠'/'∉', then map
    # superscript/subscript runs and Unicode math symbols BEFORE NFKD so '≠'/'∉' and '10⁻³'/'x₋₁' survive intact.
    s = unicodedata.normalize("NFC", text)
    s = SUP_RUN.sub(lambda m: "^" + m.group(0).translate(SUP_MAP) + " ", s)
    s = SUB_RUN.sub(lambda m: " " + m.group(0).translate(SUB_MAP) + " ", s)
    s = UNICODE_MATH_RE.sub(lambda m: UNICODE_MATH[m.group(0)], s)
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    # Preserve C string/char escape sequences (\n, \t, \r, \0) before processing LaTeX commands
    esc_tok = lambda ch: "escnull" if ch == "0" else "esc" + ch
    s = QUOTED_LIT.sub(lambda m: C_ESC.sub(lambda e: f"{e.group(1)} {esc_tok(e.group(2))} ", m.group(0)), s)
    s = STANDALONE_ESC.sub(lambda m: f" {esc_tok(m.group(1))} ", s)
    s = LATEX_ENV.sub(" ", s)
    s = LATEX_CMD.sub(lambda m: f" {LATEX_KEEP[m.group(1).lower()]} " if m.group(1).lower() in LATEX_KEEP else " ", s)
    s = s.lower()
    s = s.replace("\u2212", "-")
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'")
    s = s.replace("cannot", "can not").replace("n't", " not")
    # Unify 'non-ferrous' and 'non ferrous' -> 'nonferrous'; join hyphenated negative prefixes
    s = re.sub(r"\bnon(?:-(?=[^\W\d_])|\s+(?=(?!and\b|or\b|of\b|to\b|in\b|is\b|a\b|an\b|the\b)[^\W\d_]{3,}))", "non", s)
    s = re.sub(r"\b(un|in|im|ir|il|dis)-(?=[^\W\d_])", r"\1", s)
    # Distinguish unary/binary minus before numbers (- 4, = - 4, 2x-4, y1-2y2, (x+1)-4, 10-4) while leaving
    # prose dashes ('Unit - 2', 'Part - 1', 'CIE - 2'), '4-stroke', 'CIE1-2025', and '2025-10' unsigned.
    s = re.sub(r"(?:^|(?<=[()\[\]{}=,;:+*/^_]))\s*-\s*(?=\d|\.\d)", " -", s)
    s = re.sub(r"(?<![a-z0-9_])(\d*[a-z]_?\d?)\s*-\s*(?=\d|\.\d)", r"\1 -", s)
    s = re.sub(r"(?<![a-z0-9_.])(?!19\d\d(?=\s*-)|20\d\d(?=\s*-))(\d+(?:\.\d+)?)\s*-\s*(?=\d|\.\d)", r"\1 -", s)
    full = [_canon_tok(t) for t in TOKEN.findall(s)]
    toks = full
    while True:
        for p in LEAD:
            if tuple(toks[:len(p)]) == p:
                toks = toks[len(p):]
                break
        else:
            break
    while True:
        for p in TAIL:
            if len(toks) > len(p) and tuple(toks[-len(p):]) == p:
                toks = toks[:-len(p)]
                break
        else:
            break
    toks = toks or full  # a text made only of command words keeps them
    return toks, ["#" if is_num(t) else t for t in toks], [t for t in toks if is_num(t)]


def prep(r):
    r["_tok"], r["_mask"], r["_num"] = normalise(r["text"])
    r["_set"] = set(r["_mask"])
    r["_bag"] = Counter(r["_mask"])


def negation_differs(a, b):
    sa, sb = set(a), set(b)
    if sa & NEG != sb & NEG:
        return True
    for x, y in ((sa, sb), (sb, sa)):
        for t in x - y:
            for p in NEG_PREFIXES:
                if t.startswith(p) and len(t) - len(p) >= 3:
                    stem = t[len(p):]
                    if stem in y and (t, stem) not in NOT_NEG_PAIRS:
                        return True
    return False


def key_word_differs(a, b):
    """Both texts keep a non-stopword token (4+ letters, or 2-3 letter technical/content word like VCR/VAR,
    sin/tan, dt/dx, sum/product, hot/cold) that the other lacks, or shared content words appear in swapped order
    (e.g. 'convert decimal to binary' vs 'convert binary to decimal'); extra words on one side only do not count."""
    is_kw = lambda t: len(t) >= 4 or (len(t) >= 2 and t not in SHORT_STOP)
    ka = [t for t in a if not is_num(t) and is_kw(t)]
    kb = [t for t in b if not is_num(t) and is_kw(t)]
    ca, cb = Counter(ka), Counter(kb)
    if any(ca - cb) and any(cb - ca):
        return True
    shared = set(ca) & set(cb)
    fa = [t for t in ka if t in shared]
    fb = [t for t in kb if t in shared]
    if fa != fb and Counter(fa) == Counter(fb):
        return True
    uniq = {t for t in shared if ca[t] == cb[t] == 1}
    if [t for t in ka if t in uniq] != [t for t in kb if t in uniq]:
        return True
    return False


def relation(a, b):
    """(relation or None, sim, sim_masked, reason) for two prepared rows."""
    if not a["_tok"] or not b["_tok"]:
        return None, 0.0, 0.0, ""
    sim = round(100 * difflib.SequenceMatcher(None, a["_tok"], b["_tok"], autojunk=False).ratio(), 6)
    simm = round(100 * difflib.SequenceMatcher(None, a["_mask"], b["_mask"], autojunk=False).ratio(), 6)
    if sim >= 90 and a["_num"] == b["_num"]:
        rel, why = "verbatim", []
    elif simm >= 90 and a["_num"] != b["_num"]:
        rel, why = "template", []
    elif simm >= 60:
        rel, why = "near", ["similar wording"]
    else:
        return None, sim, simm, ""
    if negation_differs(a["_tok"], b["_tok"]):
        why.append("negation differs")
    if rel != "near" and key_word_differs(a["_tok"], b["_tok"]):
        why.append("different key word")
    if "summary" in (a["text_quality"], b["text_quality"]):
        why.append("summary text")
    return ("near" if why else rel), sim, simm, "; ".join(why)


def match(rows):
    """pairs {(id_a, id_b): (relation, sim, sim_masked, reason)}, merge links, and per-row adjacency."""
    pairs = {}
    srt = sorted(rows, key=lambda r: r["id"])
    inv = defaultdict(list)
    bags, lens = [], []
    for i, r in enumerate(srt):
        bag = r.get("_bag")
        if bag is None:
            bag = Counter(r["_mask"])
        bags.append(bag)
        lens.append(len(r["_mask"]))
        for tok, cnt in bag.items():
            inv[tok].append((i, cnt))
    for i, a in enumerate(srt):
        la = lens[i]
        if not la:
            continue
        cand = defaultdict(int)
        for tok, ca in bags[i].items():
            for j, cb in inv[tok]:
                if j > i:
                    cand[j] += ca if ca < cb else cb
        for j, inter in cand.items():
            # Mathematically lossless upper bound on SequenceMatcher ratio >= 0.60:
            # 2 * LCS(a, b) / (la + lb) <= 2 * sum(min(ca, cb)) / (la + lb)
            if 10 * inter >= 3 * (la + lens[j]) - 1:
                rel = relation(a, srt[j])
                if rel[0]:
                    pairs[a["id"], srt[j]["id"]] = rel
    for r in rows:
        if r["same_as"] and r["same_as"] != r["id"]:
            pairs[tuple(sorted((r["id"], r["same_as"])))] = ("same_as", None, None, "")
    links = [k for k, v in pairs.items() if v[0] in LINKS]
    adj = defaultdict(list)
    for (a, b), (rel, sim, simm, _) in pairs.items():
        if rel in LINKS:
            s = sim if rel == "verbatim" else simm  # the score that decided the link; None for same_as
            adj[a].append((LINKS[rel], -(s or 0), b, rel, s))
            adj[b].append((LINKS[rel], -(s or 0), a, rel, s))
    return pairs, links, adj


def group(rows, links):
    """Items (connected components over links inside these rows) and type keys."""
    parent = {r["id"]: r["id"] for r in rows}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        if a in parent and b in parent:
            parent[root(a)] = root(b)
    comps = defaultdict(list)
    for r in rows:
        comps[root(r["id"])].append(r)
    item, tkey = {}, {}
    for members in comps.values():
        iid = min(r["id"] for r in members)
        key = most_common(r["qtype"] for r in members) or "item:" + iid
        for r in members:
            item[r["id"]], tkey[r["id"]] = iid, key
    return item, tkey


# ---------------------------------------------------------------- evidence, yields, scores (spec 6)

def kind(r, target_kind):
    if r["source_type"] != "paper":
        return r["source_type"]
    return "past_same" if r["exam_kind"] == target_kind else "past_other"


def training(rows, cutoff, holdout=None):
    """Rows usable for a target at session `cutoff`: not the held-out document, nothing dated later, and no paper
    sat in the cutoff session itself (it cannot be known before the exam; this term's assignment can)."""
    return [r for r in rows if r["doc"] != holdout and (not r["session"] or r["session"] < cutoff
            or (r["session"] == cutoff and r["source_type"] != "paper"))]


def _mate_level(p, r):
    """Hit level of paper part p against one specific training mate r in its merged item."""
    rel = relation(p, r)[0]
    if rel == "verbatim":
        return "verbatim"
    if rel == "template":
        return "new-numbers"
    summary = "summary" in (p["text_quality"], r["text_quality"])
    neg = negation_differs(p["_tok"], r["_tok"])
    if p["format"] == "numerical":
        if not p["_num"] and not r["_num"]:
            return "reworded"
        if not summary and not neg and p["_num"] and Counter(p["_num"]) == Counter(r["_num"]):
            return "verbatim"
        return "new-numbers" if Counter(p["_num"]) != Counter(r["_num"]) else "reworded"
    return "reworded"


def _resolve_detail(train, paper, links, adj):
    """Internal resolver returning (ttype, hits, part_mates, part_directs) so paper_yield and score_paper
    can handle multi-type bridged parts accurately while keeping resolve()'s (ttype, hits) contract."""
    _, ttype = group(train, links)
    citem, ctype = group(train + paper, links)
    tset = set(ttype)
    mates, by_type, by_topic = defaultdict(list), {}, {}
    for r in sorted(train, key=lambda r: r["id"]):
        mates[citem[r["id"]]].append(r)
        by_type.setdefault(ttype[r["id"]], r["id"])
        if r["topic"]:
            by_topic.setdefault(r["topic"], r["id"])
    hits, part_mates, part_directs = {}, {}, {}
    lvl_rank = {lvl: i for i, lvl in enumerate(HIT_LEVELS)}
    for p in paper:
        m, g = mates.get(citem[p["id"]]), ctype[p["id"]]
        if m:
            dmap = {}
            for c in adj.get(p["id"], ()):
                if c[2] in tset:
                    prev = dmap.get(c[2])
                    if prev is None or c < prev:
                        dmap[c[2]] = c
            part_mates[p["id"]] = m
            part_directs[p["id"]] = dmap

            def mate_key(r):
                rel_t = relation(p, r)[0]
                lvl = _mate_level(p, r)
                d = dmap.get(r["id"])
                return (0 if rel_t == "verbatim" else 1,
                        0 if (p["qtype"] and ttype[r["id"]] == p["qtype"]) else 1,
                        0 if d else 1,
                        lvl_rank[lvl],
                        d[0] if d else 3,
                        d[1] if d else 0,
                        0 if ttype[r["id"]] == g else 1,
                        r["id"])

            best = min(m, key=mate_key)
            lvl = _mate_level(p, best)
            mid = best["id"]
            leak = all(not r["session"] for r in m)
            hits[p["id"]] = (lvl, mid, ttype[mid], leak)
        else:
            hit_g = p["qtype"] if p["qtype"] in by_type else (g if g in by_type else None)
            if hit_g is not None:
                lvl = "new-numbers" if p["format"] == "numerical" else "type"
                hits[p["id"]] = (lvl, by_type[hit_g], hit_g, False)
            elif p["topic"] in by_topic:
                hits[p["id"]] = ("topic", by_topic[p["topic"]], g, False)
            else:
                hits[p["id"]] = ("miss", "", g, False)
    return ttype, hits, part_mates, part_directs


def resolve(train, paper, links, adj):
    """Hit level, matched training id, type and leak flag of each part of a scored paper (spec 7).

    Training types come from the training rows alone, so the scored paper can never re-label them.
    Hit levels: verbatim (same question and numbers), reworded (same question and answer, wording changed),
    new-numbers (same numerical method or template with new numbers), type (same qtype, different wording),
    topic (only the topic was known), miss (nothing like it)."""
    ttype, hits, _, _ = _resolve_detail(train, paper, links, adj)
    return ttype, hits


def paper_yield(train, paper, target_kind, links, adj, in_portion=False, hint_cap=0):
    """{kind: (N types touched by training rows of that kind, H of those the paper asked)}. With in_portion,
    types whose training rows are all portion=out and out-of-portion paper parts count in neither: they cannot
    be asked in the target exam. When hint_cap > 0, broad hint documents (K > hint_cap kept types) contribute
    effective trial weight sum(min(1, hint_cap / min_K)) clamped >= H to match rank_types()'s dilution model."""
    ttype, hits, part_mates, _ = _resolve_detail(train, paper, links, adj)
    p_by_id = {p["id"]: p for p in paper}
    asked = set()
    for pid, h in hits.items():
        if in_portion and p_by_id[pid]["portion"] == "out":
            continue
        if h[0] in COVERED:
            if pid in part_mates:
                asked.update(ttype[r["id"]] for r in part_mates[pid])
            else:
                asked.add(h[2])
    touched, keep = defaultdict(set), set()
    for r in train:
        touched[kind(r, target_kind)].add(ttype[r["id"]])
        if r["portion"] != "out" or not in_portion:
            keep.add(ttype[r["id"]])
    out = {k: (len(v & keep), len(v & keep & asked)) for k, v in touched.items()}
    if hint_cap > 0 and "hint" in out and out["hint"][0]:
        hint_docs = defaultdict(set)
        type_docs = defaultdict(set)
        for r in train:
            if r["source_type"] == "hint":
                g = ttype[r["id"]]
                if g in keep:
                    hint_docs[r["doc"]].add(g)
                    type_docs[g].add(r["doc"])
        eff = math.fsum(min(1.0, hint_cap / min(len(hint_docs[d]) for d in type_docs[g]))
                        for g in touched["hint"] & keep)
        eff = round(eff, 9)
        if eff.is_integer():
            eff = int(eff)
        h = out["hint"][1]
        out["hint"] = (max(h, eff), h)
    return out


def is_target(cfg, target):
    """Portion labels describe the course target, so they apply only when scoring or ranking for it."""
    return (target["exam_kind"], target["session"]) == (cfg["target"]["exam_kind"], cfg["target"]["session"])


def load_history(path, course):
    """Scorecard lines of this course from a history.jsonl written by score, the last line per scored paper."""
    if not path:
        return []
    try:
        with open(path, encoding="utf-8-sig") as f:
            texts = f.read().splitlines()
    except OSError as e:
        fail(f"cannot read history {path}: {e}", 2)
    except UnicodeDecodeError as e:
        fail(f"{path} is not valid UTF-8: {e}", 1)
    last = {}
    for i, text in enumerate(texts, 1):
        if not text.strip():
            continue
        try:
            rec = json.loads(text, parse_constant=_reject_json_const)
            ok = (isinstance(rec, dict)
                  and isinstance(rec["doc"], str) and bool(rec["doc"].strip())
                  and rec["doc"] == rec["doc"].strip() and not CTRL_RE.search(rec["doc"])
                  and isinstance(rec["session"], str) and bool(SESSION.fullmatch(rec["session"]))
                  and isinstance(rec["yields_this_paper"], dict)
                  and all(k in PRIORS and isinstance(v, list) and len(v) == 2
                          and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
                          and 0 <= v[1] <= v[0] <= MAX_HIST_COUNT
                          for k, v in rec["yields_this_paper"].items())
                  and ("course" not in rec or (isinstance(rec["course"], str) and bool(rec["course"].strip())
                                               and not CTRL_RE.search(rec["course"])))
                  and ("in_portion_only" not in rec or isinstance(rec["in_portion_only"], bool)))
        except (ValueError, TypeError, KeyError, AttributeError):
            ok = False
        if not ok:
            fail(f"{path} line {i}: not a scorecard line written by cie.py score", 1)
        if rec.get("course", course) == course:  # old lines carry no course
            last[rec["doc"]] = rec
    return list(last.values())


def yields(train, target, priors, m, links, adj, in_portion=False, history=(), hint_cap=DEFAULTS["hint_cap"]):
    """Smoothed yields pooled over earlier papers of the target kind, each scored only against what existed
    before it, plus earlier scorecards from history.jsonl (each measured with the portion of its own exam).
    When in_portion=True, earlier papers with zero in-portion/uncertain parts (disjoint target portion) are
    skipped so they do not inject phantom zero-hit trials. When hint_cap > 0, broad hint counts use effective
    trials matching rank_types()'s dilution model."""
    papers = sorted({(r["session"], r["doc"]) for r in train if r["source_type"] == "paper"
                     and r["exam_kind"] == target["exam_kind"] and r["session"] < target["session"]})
    N, H = Counter(), Counter()
    used = []
    for sess, doc in papers:
        p_rows = [r for r in train if r["doc"] == doc]
        if in_portion and not any(r["portion"] != "out" for r in p_rows):
            continue
        used.append(doc)
        got = paper_yield(training(train, sess, doc), p_rows,
                          target["exam_kind"], links, adj, in_portion, hint_cap=hint_cap)
        for k, (n, h) in got.items():
            N[k] += n
            H[k] += h
    walked = set(used)  # their scorecards would count the same paper twice
    cards = sorted((c for c in history if c["session"] < target["session"] and c["doc"] not in walked
                    and (not in_portion or c.get("in_portion_only", True))),
                   key=lambda c: (c["session"], c["doc"]))
    eff_cap = int(hint_cap) if hint_cap > 0 and float(hint_cap).is_integer() else hint_cap
    for c in cards:
        for k, (n, h) in c["yields_this_paper"].items():
            if k == "hint" and hint_cap > 0 and n > eff_cap:
                n = max(h, eff_cap)
            N[k] += n
            H[k] += h
    Y = {}
    for k, pr in priors.items():
        n, h = N[k], H[k]
        if isinstance(n, float):
            n = round(n, 9)
            if n.is_integer():
                n = int(n)
        Y[k] = {"N": n, "H": h, "raw": h / n if n else None,
                "smoothed": (h + m * pr["pi0"]) / (n + m) if n + m else pr["pi0"],
                "prior": pr["pi0"], "basis": pr["basis"]}
        if not n:
            Y[k]["note"] = ("no earlier paper of the target kind; prior used" if not used
                            else "no type of this kind before the earlier papers; prior used")
    return Y, used, [c["doc"] for c in cards]


def cards_text(cards):
    return (f" Plus {len(cards)} earlier scorecard(s) from history: {', '.join(cards)}; their touched and asked "
            "counts are included." if cards else "")


def tiers(scores, shares):
    """Tier of each score (sorted descending). Each tier ends at the edge of a block of equal scores nearest to its
    share of the total mass (the earlier edge when both are equally near), so a tie block is never split; Tier 1
    holds at least the first block."""
    keys = [round(s, 9) for s in scores]
    ends = [i for i in range(1, len(keys) + 1) if i == len(keys) or keys[i] != keys[i - 1]]
    total, cuts, lo = sum(scores), [], ends[0] if ends else 0
    for share in shares:
        lo = min(((round(abs(sum(scores[:e]) - share * total), 9), e) for e in ends if e >= lo), default=(0, 0))[1]
        cuts.append(lo)
    return [1 if i < cuts[0] else 2 if i < cuts[1] else 3 for i in range(len(scores))]


def blocks(order, key):
    """Consecutive runs of equal key: the tie blocks of an order."""
    out = []
    for g in order:
        if out and key(out[-1][0]) == key(g):
            out[-1].append(g)
        else:
            out.append([g])
    return out


def weights(order_blocks, n):
    """Expected share of each type studied with a budget of n types: a tie block cut by the budget counts as
    studied in random order, so each of its B types gets k/B when k of them fit."""
    w, start = {}, 0
    for b in order_blocks:
        if isinstance(b, str):
            raise TypeError(f"tie block must be a sequence of type names, not str ({b!r})")
        for g in b:
            w[g] = min(max(n - start, 0), len(b)) / len(b)
        start += len(b)
    return w


def example(rs):
    """The most recent paper row of a type (ties broken by id), else its smallest-id row."""
    papers = [r for r in rs if r["source_type"] == "paper"]
    if papers:
        return min(papers, key=lambda r: (-months(r["session"]), r["id"]))
    return min(rs, key=lambda r: r["id"])


def signal(rs, kind_papers):
    """Trend across chronological exam sessions of the target kind (>= 3 sessions). Same-session papers count as one
    sitting; 'fading' takes precedence over 'fixed' so contradictory 'fixed, fading' is never emitted."""
    by_sess = defaultdict(set)
    for sess, doc in kind_papers:
        by_sess[sess].add(doc)
    sessions = [by_sess[s] for s in sorted(by_sess)]
    if len(sessions) < 3:
        return "insufficient data"
    docs = {r["doc"] for r in rs}
    seen = [bool(sdocs & docs) for sdocs in sessions]
    fading = any(seen[:-2]) and not any(seen[-2:])
    out = []
    if 10 * sum(seen) >= 7 * len(seen) and not fading:
        out.append("fixed")
    if fading:
        out.append("fading")
    if seen[-1] and not any(seen[:-1]):
        out.append("new")
    return ", ".join(out)


def rank_types(train, target, cfg, Y, links, use_portion):
    """(ranked types, types excluded as out of portion), each a dict; ranked ones carry rank and tier."""
    item, ttype = group(train, links)
    by = defaultdict(list)
    for r in train:
        by[ttype[r["id"]]].append(r)
    kind_papers = sorted({(r["session"], r["doc"]) for r in train if r["source_type"] == "paper"
                          and r["exam_kind"] == target["exam_kind"]})
    hint_cap = cfg.get("hint_cap", DEFAULTS["hint_cap"])
    unc_w = cfg.get("uncertain_weight", DEFAULTS["uncertain_weight"])
    fmt_w = cfg.get("format_weights", {})
    # Count non-excluded types tagged by each hint document so broad scope lists (K > hint_cap) dilute
    hint_doc_size = Counter()
    if hint_cap > 0:
        for g, rs in by.items():
            portions = {r["portion"] or "in" for r in rs}
            flag = "in" if "in" in portions else "uncertain" if "uncertain" in portions else "out"
            if use_portion and flag == "out":
                continue
            for d in {r["doc"] for r in rs if r["source_type"] == "hint"}:
                hint_doc_size[d] += 1
    ranked, out = [], []
    for g, rs in by.items():
        factors = []
        for sess, doc, k in sorted({(r["session"], r["doc"], kind(r, target["exam_kind"]))
                                    for r in rs if r["source_type"] == "paper"}):
            age = max(0, months(target["session"]) - months(sess)) / 12
            w = 0.5 ** (age / cfg["half_life_years"])
            factors.append((f"{k}: {doc} (w {w:.2f})", Y[k]["smoothed"] * w))
        for k in KINDS:
            docs = sorted({r["doc"] for r in rs if r["source_type"] == k})
            if docs:
                if k == "hint" and hint_cap > 0:
                    min_k = min(hint_doc_size.get(d, 1) for d in docs)
                    if min_k > hint_cap:
                        scale = hint_cap / min_k
                        factors.append((f"{k}: {', '.join(docs)} ({num(hint_cap)}/{min_k})", Y[k]["smoothed"] * scale))
                    else:
                        factors.append((f"{k}: {', '.join(docs)}", Y[k]["smoothed"]))
                else:
                    factors.append((f"{k}: {', '.join(docs)}", Y[k]["smoothed"]))
        portions = {r["portion"] or "in" for r in rs}
        flag = "in" if "in" in portions else "uncertain" if "uncertain" in portions else "out"
        score = 1 - math.prod(1 - f for _, f in factors)
        ev_parts = [e for e, _ in factors]
        if use_portion and flag == "uncertain" and unc_w < 1.0:
            score *= unc_w
            ev_parts.append(f"uncertain (x{unc_w:.2f})")
        if fmt_w:
            in_rs = [r for r in rs if r["portion"] != "out"] or rs
            dom_fmt = most_common(r["format"] for r in in_rs)
            if dom_fmt in fmt_w and fmt_w[dom_fmt] < 1.0:
                fw = fmt_w[dom_fmt]
                score *= fw
                ev_parts.append(f"format={dom_fmt} (x{fw:.2f})")
        t = {"type": g, "score": score, "docs": len({r["doc"] for r in rs}),
             "first": rs[0]["_i"],
             "evidence": "; ".join(ev_parts), "item_ids": sorted({item[r["id"]] for r in rs}),
             "topic": most_common(r["topic"] for r in rs), "unit": most_common(r["unit"] for r in rs),
             "portion_flag": flag if use_portion else "", "signal": signal(rs, kind_papers), "example": example(rs)}
        (out if use_portion and flag == "out" else ranked).append(t)
    ranked.sort(key=lambda t: (-round(t["score"], 9), -t["docs"], t["first"], t["type"]))
    for i, (t, tier) in enumerate(zip(ranked, tiers([t["score"] for t in ranked], cfg["tier_shares"])), 1):
        t["rank"], t["tier"] = i, tier
    return ranked, sorted(out, key=lambda t: t["type"])


RANK_COLS = ["rank", "type", "tier", "score", "evidence", "n_items", "item_ids", "topic", "unit", "portion_flag",
             "signal", "example_text"]


def write_ranking(path, ranked):
    # 9 decimals: scoring rebuilds the tie blocks from this file, and blocks are equal scores at 9 decimals
    write_csv(path, RANK_COLS, [[t["rank"], t["type"], t["tier"], f"{t['score']:.9f}", t["evidence"],
                                 len(t["item_ids"]), " ".join(t["item_ids"]), t["topic"], t["unit"],
                                 t["portion_flag"], t["signal"], t["example"]["text"]] for t in ranked])


def read_ranking(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header_raw = next(reader, None)
            if header_raw is None:
                fail(f"{path} has no ranked types", 1)
            if any(CTRL_RE.search(h) for h in header_raw):
                fail(f"{path}: header contains a control character", 1)
            header = [h.strip() for h in header_raw]
            if any(not h for h in header) or len(header) != len(set(header)):
                fail(f"{path}: blank or duplicate column in header", 1)
            req = ("rank", "type", "tier", "score")
            if any(c not in header for c in req):
                fail(f"{path} is not a ranking.csv written by cie.py", 1)
            idx = {c: header.index(c) for c in req}
            ncols = len(header)
            out = []
            for line_no, vals in enumerate(reader, 2):
                if len(vals) != ncols:
                    fail(f"{path} line {line_no}: expected {ncols} columns, got {len(vals)}", 1)
                raw_type = vals[idx["type"]]
                if CTRL_RE.search(raw_type):
                    fail(f"{path} line {line_no}: type contains a control character", 1)
                rs, ts, ss = vals[idx["rank"]].strip(), vals[idx["tier"]].strip(), vals[idx["score"]].strip()
                if not (ASCII_INT.fullmatch(rs) and ASCII_INT.fullmatch(ts) and ASCII_SCORE.fullmatch(ss)):
                    fail(f"{path} line {line_no}: rank/tier/score must be ASCII numbers", 1)
                out.append({"type": raw_type.strip(), "rank": int(rs), "tier": int(ts), "score": float(ss)})
    except OSError as e:
        fail(f"cannot read ranking {path}: {e}", 2)
    except (UnicodeDecodeError, csv.Error, KeyError, ValueError, TypeError):
        fail(f"{path} is not a ranking.csv written by cie.py", 1)
    if not out:
        fail(f"{path} has no ranked types", 1)
    seen_t, seen_r = set(), set()
    for t in out:
        if not t["type"] or t["type"] in seen_t:
            fail(f"{path}: empty or duplicate type '{t['type']}'", 1)
        if t["rank"] < 1 or t["rank"] in seen_r:
            fail(f"{path}: invalid or duplicate rank {t['rank']}", 1)
        if t["tier"] not in (1, 2, 3):
            fail(f"{path}: tier {t['tier']} for '{t['type']}' must be 1, 2 or 3", 1)
        if not (math.isfinite(t["score"]) and 0.0 <= t["score"] <= 1.0):
            fail(f"{path}: score {t['score']} for '{t['type']}' must be between 0 and 1", 1)
        seen_t.add(t["type"])
        seen_r.add(t["rank"])
    out.sort(key=lambda t: t["rank"])
    if [t["rank"] for t in out] != list(range(1, len(out) + 1)):
        fail(f"{path}: ranks must be contiguous 1..{len(out)}", 1)
    for prev, cur in zip(out, out[1:]):
        sp, sc = round(prev["score"], 9), round(cur["score"], 9)
        if sc > sp:
            fail(f"{path}: scores must be non-increasing by rank (rank {prev['rank']} has {sp}, "
                 f"rank {cur['rank']} has {sc})", 1)
        if cur["tier"] < prev["tier"]:
            fail(f"{path}: tiers must be non-decreasing by rank (rank {prev['rank']} has tier {prev['tier']}, "
                 f"rank {cur['rank']} has tier {cur['tier']})", 1)
        if sc == sp and cur["tier"] != prev["tier"]:
            fail(f"{path}: tied score {sp} is split across tiers {prev['tier']} and {cur['tier']}", 1)
    if out[0]["tier"] != 1:
        fail(f"{path}: rank 1 must be Tier 1 (got Tier {out[0]['tier']})", 1)
    return out


# ---------------------------------------------------------------- config

def choice_rule(c):
    """A list of rule groups; one object in course.json is a list of one (a SEE has one group per unit)."""
    if isinstance(c, dict):
        groups = [c]
    elif isinstance(c, list) and c:
        groups = c
    else:
        raise ValueError("choice must be an object or non-empty list of objects")
    rules = []
    for r in groups:
        if not isinstance(r, dict):
            raise ValueError(f"choice group must be an object, got {r!r}")
        unknown = set(r) - CHOICE_KEYS
        if unknown:
            raise ValueError(f"unknown choice key(s): {', '.join(sorted(unknown))}")
        comp = r.get("compulsory", [])
        if not isinstance(comp, list):
            raise ValueError(f"compulsory must be a list, got {comp!r}")
        if "choose" not in r or "from" not in r:
            raise ValueError("choice group needs 'choose' and 'from'")
        frm = r["from"]
        if not isinstance(frm, list):
            raise ValueError(f"from must be a list, got {frm!r}")
        ch = _strict_int(r["choose"], "choose")
        if not 0 <= ch <= len(frm):
            raise ValueError(f"choose ({ch}) must be between 0 and len(from) ({len(frm)})")
        rules.append({"compulsory": [_qlabel(q, "compulsory") for q in comp],
                      "choose": ch,
                      "from": [_qlabel(q, "from") for q in frm]})
    named = [q for g in rules for q in g["compulsory"] + g["from"]]
    if len(named) != len(set(named)):
        raise ValueError("a question is named twice in the choice rule")
    return rules


def load_course(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = _load_json(f)
    except OSError as e:
        fail(f"cannot read course file {path}: {e}", 2)
    except (UnicodeDecodeError, ValueError) as e:
        fail(f"{path} is not valid JSON: {e}", 1)
    if not isinstance(raw, dict):
        fail(f"{path} must hold a JSON object", 1)
    unknown_top = set(raw) - COURSE_KEYS
    if unknown_top:
        fail(f"{path}: unknown key(s): {', '.join(sorted(unknown_top))}; see docs/v2-spec.md section 4", 1)
    cfg = dict(DEFAULTS, **raw)
    t = cfg.get("target")
    if not isinstance(t, dict):
        fail(f"{path}: needs \"course\" and \"target\": {{\"exam_kind\": ..., \"session\": \"YYYY-MM\"}}", 1)
    unknown_t = set(t) - TARGET_KEYS
    if unknown_t:
        fail(f"{path}: unknown target key(s): {', '.join(sorted(unknown_t))}", 1)
    course_raw, ek_raw, sess_raw = cfg.get("course"), t.get("exam_kind"), t.get("session")
    if (not isinstance(course_raw, str) or CTRL_RE.search(course_raw) or not course_raw.strip()
            or not isinstance(ek_raw, str) or CTRL_RE.search(ek_raw) or not ek_raw.strip()
            or not isinstance(sess_raw, str) or CTRL_RE.search(sess_raw)
            or not SESSION.fullmatch(sess_raw.strip())):
        fail(f"{path}: needs \"course\" and \"target\": {{\"exam_kind\": ..., \"session\": \"YYYY-MM\"}}", 1)
    cfg["course"] = course_raw.strip()
    cfg["target"] = {"exam_kind": ek_raw.strip(), "session": sess_raw.strip()}
    try:
        cfg["default_choice"] = choice_rule(cfg["default_choice"])
        if not isinstance(cfg["papers"], dict):
            raise ValueError("papers must be an object")
        papers, seen_papers = {}, set()
        for d, p in cfg["papers"].items():
            if not isinstance(d, str) or CTRL_RE.search(d) or not d.strip() or not isinstance(p, dict):
                raise ValueError(f"papers[{d!r}] must be an object")
            dk = d.strip()
            if dk in seen_papers:
                raise ValueError(f"duplicate paper key {dk!r} after stripping whitespace")
            seen_papers.add(dk)
            unknown_p = set(p) - PAPER_CFG_KEYS
            if unknown_p:
                raise ValueError(f"papers[{dk!r}] has unknown key(s): {', '.join(sorted(unknown_p))}")
            if "choice" in p:
                papers[dk] = {"choice": choice_rule(p["choice"])}
        cfg["papers"] = papers
        cfg["half_life_years"] = _finite_float(cfg["half_life_years"], "half_life_years")
        cfg["prior_strength"] = _finite_float(cfg["prior_strength"], "prior_strength")
        if not isinstance(cfg["tier_shares"], list):
            raise ValueError("tier_shares must be a list of two numbers")
        cfg["tier_shares"] = [_finite_float(x, "tier_shares") for x in cfg["tier_shares"]]
        cfg["hint_cap"] = _finite_float(cfg["hint_cap"], "hint_cap")
        cfg["uncertain_weight"] = _finite_float(cfg["uncertain_weight"], "uncertain_weight")
        fw_raw = cfg["format_weights"]
        if not isinstance(fw_raw, dict):
            raise ValueError("format_weights must be an object mapping format to weight in (0, 1]")
        fw_clean = {}
        for fk, fv in fw_raw.items():
            if not isinstance(fk, str) or fk not in FORMATS:
                raise ValueError(f"format_weights unknown format {fk!r} (allowed: {', '.join(FORMATS)})")
            w = _finite_float(fv, f"format_weights[{fk!r}]")
            if not 0 < w <= 1.0:
                raise ValueError(f"format_weights[{fk!r}] ({w}) must be in (0, 1]")
            fw_clean[fk] = w
        cfg["format_weights"] = dict(sorted(fw_clean.items()))
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as e:
        fail(f"{path}: bad value ({e!r}); see docs/v2-spec.md section 4", 1)
    s = cfg["tier_shares"]
    if (cfg["half_life_years"] <= 0 or cfg["prior_strength"] < 0 or len(s) != 2 or not 0 < s[0] <= s[1] <= 1
            or cfg["hint_cap"] < 0 or not 0 < cfg["uncertain_weight"] <= 1):
        fail(f"{path}: need half_life_years > 0, prior_strength >= 0, hint_cap >= 0, "
             "0 < uncertain_weight <= 1 and 0 < tier_shares[0] <= tier_shares[1] <= 1", 1)
    return cfg


def load_priors(path=None):
    """--priors, else ../references/priors.json next to this script, else the built-in values."""
    default = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "priors.json")
    src = path or (default if os.path.exists(default) else None)
    priors = {k: {"pi0": v, "basis": "assumed (built in)"} for k, v in PRIORS.items()}
    if not src:
        return priors, "built-in"
    try:
        with open(src, encoding="utf-8-sig") as f:
            root = _load_json(f)
        if not isinstance(root, dict) or not isinstance(root.get("yields"), dict):
            raise ValueError("missing yields object")
        for k, v in root["yields"].items():
            if k not in priors or not isinstance(v, dict) or "pi0" not in v:
                raise ValueError(k)
            pi0 = _finite_float(v["pi0"], f"yields.{k}.pi0")
            if not 0.0 <= pi0 <= 1.0:
                raise ValueError(k)
            priors[k] = {"pi0": pi0, "basis": str(v.get("basis", ""))}
    except OSError as e:
        fail(f"cannot read priors {src}: {e}", 2)
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
        fail(f"{src}: bad priors file ({e}); expected {{\"yields\": {{kind: {{\"pi0\": 0..1}}}}}}", 1)
    return priors, path or "references/priors.json"


def paper_rows(rows, doc):
    paper = [r for r in rows if r["doc"] == doc]
    if not paper or paper[0]["source_type"] != "paper":
        fail(f"'{doc}' is not a paper document in the ledger", 2)
    total = sum(r["_marks"] for r in paper)
    if not total:
        fail(f"paper {doc} has 0 marks in total; nothing to score", 1)
    if not math.isfinite(total):
        fail(f"paper {doc} has non-finite total marks; nothing to score", 1)
    return paper


# ---------------------------------------------------------------- scoring a paper (spec 7)

def best_of(marks_by_q, rules):
    return sum(sum(marks_by_q[q] for q in r["compulsory"])
               + sum(sorted((marks_by_q[q] for q in r["from"]), reverse=True)[:r["choose"]]) for r in rules)


def rule_problem(rules, qs):
    named = [q for r in rules for q in r["compulsory"] + r["from"]]
    if len(named) != len(set(named)):
        return "a question is named twice in the choice rule"
    if any(not 0 <= r["choose"] <= len(r["from"]) for r in rules):
        return "choose is larger than the number of questions to choose from"
    if set(named) != qs:
        return (f"the choice rule names questions {', '.join(sorted(set(named)))} but the paper has "
                f"{', '.join(sorted(qs))}; set papers.<doc>.choice in course.json")
    return ""


def rule_text(rules):
    def one(r):
        opt = f"best {r['choose']} of Q{', Q'.join(r['from'])}" if r["from"] else ""
        comp = f"Q{', Q'.join(r['compulsory'])} compulsory" if r["compulsory"] else ""
        return " + ".join(x for x in (comp, opt) if x)
    return "; ".join(one(r) for r in rules)


def verdict(diff):
    d = round(diff, 9)
    return "wins" if d > 0.02 else "loses" if d < -0.02 else "ties"


def _budget_split(order_blocks, n):
    """Split tie blocks at budget n into (fixed_types_set, cut_block_list, k_slots_in_cut)."""
    fixed, cut, k, start = set(), [], 0, 0
    for b in order_blocks:
        if isinstance(b, str):
            raise TypeError(f"tie block must be a sequence of type names, not str ({b!r})")
        bl = list(b)
        end = start + len(bl)
        if n >= end:
            fixed.update(bl)
        elif n > start:
            cut, k = bl, n - start
        start = end
    return fixed, cut, k


def _hypergeom_cdf(B, a, k, lo, hi):
    """Exact O(a) CDF of Hypergeometric(B, a, k) over s in [lo, hi], overflow-free via mode-anchored ratio recurrence."""
    u = B - a
    n = hi - lo + 1
    if n <= 1:
        return [1.0] if n == 1 else []
    mode = max(lo, min(hi, int((a + 1) * (k + 1) / (B + 2))))
    pmf = [0.0] * n
    pmf[mode - lo] = 1.0
    for s in range(mode, hi):
        pmf[s + 1 - lo] = pmf[s - lo] * (((a - s) * (k - s)) / ((s + 1) * (u - k + s + 1)))
    for s in range(mode, lo, -1):
        pmf[s - 1 - lo] = pmf[s - lo] * ((s * (u - k + s)) / ((a - s + 1) * (k - s + 1)))
    tot = math.fsum(pmf)
    cdf, acc = [], 0.0
    for p in pmf:
        acc += p / tot
        cdf.append(acc)
    cdf[-1] = 1.0
    return cdf


def _hit_prob(B, k, r):
    """Probability that a uniform random k-subset of B items contains at least one of r target items."""
    if r <= 0 or k <= 0:
        return 0.0
    if k > B - r:
        return 1.0
    if r == 1:
        return k / B
    return 1.0 - math.comb(B - r, k) / math.comb(B, k)


def _expected_top_c_vectors(base, items, c, B, k, u):
    """Exact E[sum of top c entries of base + sum(x_i * v_i)] under multivariate hypergeometric (x_i)
    where items = [(vec, count_n), ...], a = sum(count_n), B = a + u, choosing k of B without replacement."""
    a = sum(ni for _, ni in items)
    lo, hi = max(0, k - u), min(a, k)
    dp = [1] + [0] * hi
    for _, ni in items:
        ndp = [0] * (hi + 1)
        for s in range(hi + 1):
            if dp[s]:
                for x in range(min(ni, hi - s) + 1):
                    ndp[s + x] += dp[s]
        dp = ndp
    n_states = sum(dp[lo:hi + 1])
    nf = len(base)
    if n_states <= 100_000:
        denom = math.comb(B, k)
        max_val = max(base, default=0.0) + sum(max(v) * ni for v, ni in items)
        scale = denom <= 10**150 and max_val <= 10**100
        d = len(items)
        suffix = [0] * (d + 1)
        for i in range(d - 1, -1, -1):
            suffix[i] = suffix[i + 1] + items[i][1]
        cur = list(base)
        terms = []

        def dfs(idx, s, ways):
            if idx == d:
                w = ways * math.comb(u, k - s)
                top_c = sum(sorted(cur, reverse=True)[:c])
                terms.append(w * top_c if scale else (w / denom) * top_c)
                return
            vec, ni = items[idx]
            rem = suffix[idx + 1]
            xmin = max(0, lo - s - rem)
            xmax = min(ni, hi - s)
            for x in range(xmin, xmax + 1):
                if x:
                    for j in range(nf):
                        cur[j] += x * vec[j]
                dfs(idx + 1, s + x, ways * math.comb(ni, x))
                if x:
                    for j in range(nf):
                        cur[j] -= x * vec[j]

        dfs(0, 0, 1)
        return math.fsum(terms) / denom if scale else math.fsum(terms)
    # Pathological synthetic single rule group (> 100k exact states): O(trials * a) exact hypergeometric sampling
    pool = []
    for vec, ni in items:
        pool.extend([vec] * ni)
    cdf = _hypergeom_cdf(B, a, k, lo, hi)
    rng = random.Random(0)
    trials = 20_000
    acc = 0.0
    for _ in range(trials):
        s = lo + min(bisect.bisect_right(cdf, rng.random()), len(cdf) - 1)
        cur = list(base)
        for idx in rng.sample(range(a), s):
            v = pool[idx]
            for j in range(nf):
                cur[j] += v[j]
        acc += sum(sorted(cur, reverse=True)[:c])
    return acc / trials


def _expected_top_c_parts(base, group_parts, active, c, B, k, u):
    """Exact E[sum of top c entries] when some parts in a rule group bridge multiple types inside the cut block."""
    a = len(active)
    lo, hi = max(0, k - u), min(a, k)
    bit = {g: 1 << i for i, g in enumerate(active)}
    coded = [(qi, pm, sum(bit[g] for g in pts)) for qi, pm, pts in group_parts]
    n_states = sum(math.comb(a, s) for s in range(lo, hi + 1))
    if n_states <= 100_000:
        denom = math.comb(B, k)
        max_val = max(base, default=0.0) + sum(pm for _, pm, _ in group_parts)
        scale = denom <= 10**150 and max_val <= 10**100
        terms = []
        for s in range(lo, hi + 1):
            w = math.comb(u, k - s)
            for sub in itertools.combinations(range(a), s):
                mask = 0
                for idx in sub:
                    mask |= 1 << idx
                cur = list(base)
                for qi, pm, pmask in coded:
                    if mask & pmask:
                        cur[qi] += pm
                top_c = sum(sorted(cur, reverse=True)[:c])
                terms.append(w * top_c if scale else (w / denom) * top_c)
        return math.fsum(terms) / denom if scale else math.fsum(terms)
    cdf = _hypergeom_cdf(B, a, k, lo, hi)
    rng = random.Random(0)
    trials = 20_000
    acc = 0.0
    for _ in range(trials):
        s = lo + min(bisect.bisect_right(cdf, rng.random()), len(cdf) - 1)
        mask = 0
        for idx in rng.sample(range(a), s):
            mask |= 1 << idx
        cur = list(base)
        for qi, pm, pmask in coded:
            if mask & pmask:
                cur[qi] += pm
        acc += sum(sorted(cur, reverse=True)[:c])
    return acc / trials


def evaluate(parts, rule, problem, orders, n1, n12, part_types=None):
    """All metrics for one set of parts. orders: {method: tie blocks}; every method is scored at the same budgets
    under uniform random tie-breaking inside any tie block cut by the budget (exact E[coverage] and exact
    E[best_of(M_q)] for attainable marks)."""
    total = sum(p["marks"] for p in parts)

    def ptypes(p):
        if part_types and "id" in p and p["id"] in part_types:
            return part_types[p["id"]]
        return frozenset((p["type"],))

    covered_parts = [(p, ptypes(p)) for p in parts if p["level"] in COVERED]

    def by_q(everything=False):
        d = defaultdict(float)
        for p in parts:
            if everything or p["level"] in COVERED:
                d[p["q"]] += p["marks"]
        return d

    def cov_all():
        return sum(p["marks"] for p, _ in covered_parts) / total

    def cov_at(order_blocks, n):
        fixed, cut, k = _budget_split(order_blocks, n)
        cut_set, B = set(cut), len(cut)
        got = 0.0
        for p, ts in covered_parts:
            if ts & fixed:
                got += p["marks"]
            elif cut:
                r = len(ts & cut_set)
                if r:
                    got += p["marks"] * _hit_prob(B, k, r)
        return got / total

    def att_all():
        return None if problem else best_of(by_q(), rule)

    def att_at(order_blocks, n):
        if problem:
            return None
        fixed, cut, k = _budget_split(order_blocks, n)
        cut_set, B = set(cut), len(cut)
        base_by_q = defaultdict(float)
        uncertain = []
        for p, ts in covered_parts:
            if ts & fixed:
                base_by_q[p["q"]] += p["marks"]
            elif cut:
                hit = ts & cut_set
                if hit:
                    uncertain.append((p["q"], p["marks"], hit))
        if not uncertain:
            return best_of(base_by_q, rule)
        ans = 0.0
        for rg in rule:
            for q in rg["compulsory"]:
                ans += base_by_q[q] + sum(pm * _hit_prob(B, k, len(pts)) for pq, pm, pts in uncertain if pq == q)
            F, c = rg["from"], rg["choose"]
            if c <= 0 or not F:
                continue
            if c >= len(F):
                for q in F:
                    ans += base_by_q[q] + sum(pm * _hit_prob(B, k, len(pts)) for pq, pm, pts in uncertain if pq == q)
                continue
            f_idx = {q: i for i, q in enumerate(F)}
            gparts = [(f_idx[pq], pm, pts) for pq, pm, pts in uncertain if pq in f_idx]
            base = [base_by_q[q] for q in F]
            if not gparts:
                ans += sum(sorted(base, reverse=True)[:c])
                continue
            active = sorted({g for _, _, pts in gparts for g in pts})
            u = B - len(active)
            if all(len(pts) == 1 for _, _, pts in gparts):
                g_vec = {g: [0.0] * len(F) for g in active}
                for qi, pm, pts in gparts:
                    g_vec[next(iter(pts))][qi] += pm
                items = sorted(Counter(tuple(v) for v in g_vec.values()).items())
                ans += _expected_top_c_vectors(base, items, c, B, k, u)
            else:
                ans += _expected_top_c_parts(base, gparts, active, c, B, k, u)
        return ans

    share = lambda lvl: sum(p["marks"] for p in parts if p["level"] == lvl) / total
    methods = {}
    for name, bl in orders.items():
        n = sum(len(b) for b in bl)
        curve = [cov_at(bl, (i * n + 9) // 10) for i in range(1, 11)]  # ceil(i*n/10) in integers
        methods[name] = {"coverage_t1": cov_at(bl, n1), "coverage_t12": cov_at(bl, n12),
                         "attainable_t1": att_at(bl, n1), "attainable_t12": att_at(bl, n12),
                         "curve": curve, "auc": sum(curve) / 10}
    for name, m in methods.items():
        if name != "v2":
            m["verdict"] = verdict(methods["v2"]["auc"] - m["auc"])
    v2 = methods["v2"]
    return {"parts": len(parts), "marks": total, "coverage_all": cov_all(), "coverage_t1": v2["coverage_t1"],
            "coverage_t12": v2["coverage_t12"], "verbatim_share": share("verbatim"),
            "reworded_share": share("reworded"), "new_numbers_share": share("new-numbers"),
            "type_share": share("type"), "topic_only_share": share("topic"), "miss_share": share("miss"),
            "attainable": {"tier1": v2["attainable_t1"], "tier12": v2["attainable_t12"], "all": att_all(),
                           "max": None if problem else best_of(by_q(everything=True), rule), "note": problem},
            "auc": v2["auc"], "methods": methods}


def baselines(train, ttype, universe):
    """The three simple orders of spec 7 as tie blocks, over the same types the ranking holds. stars ties types in
    the same band (row-order invariant); bank_order keeps qb types in bank order and ties non-qb types in one
    block; count ties types found in the same number of documents."""
    first, first_qb, kinds, docs = {}, {}, defaultdict(set), defaultdict(set)
    for r in train:
        g = ttype[r["id"]]
        first.setdefault(g, r["_i"])
        if r["source_type"] == "qb":
            first_qb.setdefault(g, r["_i"])
        kinds[g].add(r["source_type"])
        docs[g].add(r["doc"])
    inf = float("inf")

    def band(g):  # hint counted with assignments: both are this term's teacher signals
        k = kinds[g]
        return (0 if k & {"paper", "assignment", "hint"} else 1 if k & {"qb", "model", "tutorial", "lab", "syllabus"}
                else 2 if k else 3)

    stars = sorted(universe, key=lambda g: (band(g), first.get(g, inf), g))
    qb_types = sorted((g for g in universe if g in first_qb), key=lambda g: (first_qb[g], g))
    non_qb = sorted((g for g in universe if g not in first_qb), key=lambda g: (first.get(g, inf), g))
    bank_blocks = [[g] for g in qb_types] + ([non_qb] if non_qb else [])
    count = sorted(universe, key=lambda g: (-len(docs[g]), first.get(g, inf), g))
    return {"stars": blocks(stars, band),
            "bank_order": bank_blocks,
            "count": blocks(count, lambda g: len(docs[g]))}


def score_paper(rows, M, cfg, P, doc, ranking, title, ranking_info, history=()):
    pairs, links, adj = M
    priors, psrc = P
    paper = paper_rows(rows, doc)
    target = {"exam_kind": paper[0]["exam_kind"], "session": paper[0]["session"]}
    train = training(rows, target["session"], doc)
    ttype, hits, part_mates, part_directs = _resolve_detail(train, paper, links, adj)
    rk = {t["type"]: t for t in ranking}
    parts, part_types = [], {}
    lvl_rank = {lvl: i for i, lvl in enumerate(HIT_LEVELS)}
    for p in paper:
        lvl, mid, g, leak = hits[p["id"]]
        m = part_mates.get(p["id"])
        if m:
            mtypes = frozenset(ttype[r["id"]] for r in m)
            if len(mtypes) > 1:
                dmap = part_directs[p["id"]]

                def rank_mate_key(r):
                    rt = rk.get(ttype[r["id"]])
                    rlvl = _mate_level(p, r)
                    d = dmap.get(r["id"])
                    return (rt["tier"] if rt else 4,
                            -round(rt["score"], 9) if rt else 1.0,
                            0 if relation(p, r)[0] == "verbatim" else 1,
                            0 if (p["qtype"] and ttype[r["id"]] == p["qtype"]) else 1,
                            0 if d else 1,
                            lvl_rank[rlvl],
                            d[0] if d else 3,
                            d[1] if d else 0,
                            r["id"])

                best = min(m, key=rank_mate_key)
                lvl, mid, g = _mate_level(p, best), best["id"], ttype[best["id"]]
            part_types[p["id"]] = mtypes
        elif lvl in COVERED:
            part_types[p["id"]] = frozenset((g,))
        t = rk.get(g, {})
        parts.append({"id": p["id"], "q": p["q"], "part": p["part"], "marks": p["_marks"], "level": lvl,
                      "matched": mid, "type": g, "tier": t.get("tier"), "score": t.get("score"),
                      "portion": p["portion"] or "in", "leak": leak})
    universe = [t["type"] for t in ranking]
    orders = {"v2": blocks(universe, lambda g: round(rk[g]["score"], 9)), **baselines(train, ttype, universe)}
    n1 = sum(t["tier"] == 1 for t in ranking)
    n12 = sum(t["tier"] <= 2 for t in ranking)
    rule = cfg["papers"].get(doc, {}).get("choice", cfg["default_choice"])
    problem = rule_problem(rule, {p["q"] for p in parts})
    metrics = {"all": evaluate(parts, rule, problem, orders, n1, n12, part_types=part_types), "in_portion": None}
    inp = [p for p in parts if p["portion"] != "out"]
    if len(inp) < len(parts) and sum(p["marks"] for p in inp):
        metrics["in_portion"] = evaluate(inp, rule, problem, orders, n1, n12, part_types=part_types)
    current = is_target(cfg, target)
    Y, used, cards = yields(train, target, priors, cfg["prior_strength"], links, adj, current, history,
                            hint_cap=cfg["hint_cap"])
    here = paper_yield(train, paper, target["exam_kind"], links, adj, current)
    for k in Y:
        n, h = here.get(k, (0, 0))
        Y[k].update({"this_paper_N": n, "this_paper_H": h, "this_paper_rate": h / n if n else None})
    by = defaultdict(list)
    for r in train:
        by[ttype[r["id"]]].append(r)
    undated_only = {g for g, rs in by.items() if all(not r["session"] for r in rs)}
    out_only = {g for g, rs in by.items() if all(r["portion"] == "out" for r in rs)}
    covered = [p for p in parts if p["level"] in COVERED]
    misses = []
    for p in parts:
        pts = part_types.get(p["id"], frozenset((p["type"],)))
        why = ("type not in ledger" if p["level"] == "miss" else "topic known, type new" if p["level"] == "topic"
               else ("type marked out of portion" if all(g in out_only for g in pts) else "type not in the ranking")
               if p["tier"] is None else "type in Tier 3" if p["tier"] == 3 else "")
        if why:
            misses.append(dict(p, reason=why))
    misses.sort(key=lambda p: -p["marks"])  # stable: paper order inside equal marks
    undated_parts = [p for p in covered if all(g in undated_only for g in part_types.get(p["id"], frozenset((p["type"],))))]
    return {"title": title, "doc": doc, "exam_kind": target["exam_kind"], "session": target["session"],
            "ranking": dict(ranking_info, types=len(ranking), tier1=n1, tier12=n12),
            "training": {"rows": len(train), "documents": sorted({r["doc"] for r in train})},
            "choice": rule, "parts": parts, "metrics": metrics,
            "yields": {"earlier_papers": used, "scorecards": cards, "prior_strength": cfg["prior_strength"],
                       "priors": psrc,
                       "in_portion_only": current, "kinds": Y},
            "leaks": [{"id": p["id"], "q": p["q"], "part": p["part"], "matched": p["matched"]}
                      for p in parts if p["leak"]],
            "undated_only": {"marks": sum(p["marks"] for p in undated_parts),
                             "covered_marks": sum(p["marks"] for p in covered),
                             "parts": [p["id"] for p in undated_parts]},
            "misses": misses}


def verdict_lines(rep):
    m = rep["metrics"]["all"]
    meth = m["methods"]
    lines = []
    losers = sorted((k for k in ("stars", "count") if meth[k]["verdict"] == "loses"), key=lambda k: -meth[k]["auc"])
    if losers:
        lines += [f"**A simpler order beat the v2 ranking on this paper: "
                  + ", ".join(f"{k} (area {meth[k]['auc']:.3f})" for k in losers)
                  + f" vs v2 (area {meth['v2']['auc']:.3f}). Study in the {losers[0]} order "
                  f"({ORDER_DESC[losers[0]]}) instead of the v2 tiers.**", ""]
    a, T = m["attainable"], m["marks"]
    att = (f"Tier 1 {num(a['tier1'])}/{num(a['max'])}, Tier 1+2 {num(a['tier12'])}/{num(a['max'])}, "
           f"everything {num(a['all'])}/{num(a['max'])}" if a["max"] is not None else f"not computed ({a['note']})")
    rk = rep["ranking"]
    held = "held-out" if rep["title"] == "Backtest" else "scored"
    split = (f"verbatim {num(m['verbatim_share'] * T)}, reworded {num(m['reworded_share'] * T)}, "
             f"new-numbers {num(m['new_numbers_share'] * T)}, type {num(m['type_share'] * T)}, "
             f"topic {num(m['topic_only_share'] * T)}, miss {num(m['miss_share'] * T)}")
    lines.append(
        f"**Verdict ({rep['title'].lower()} of {rep['doc']}: 1 {held} paper, {m['parts']} parts, {num(T)} marks):** "
        f"material from before this paper covered {num(m['coverage_all'] * T)} of {num(T)} marks "
        f"({pct(m['coverage_all'])}) of the whole sheet ({split}). Tier 1 ({rk['tier1']} types) covered "
        f"{pct(m['coverage_t1'])}, Tier 1+2 ({rk['tier12']} types) {pct(m['coverage_t12'])}. "
        f"Best marks if you answer only covered parts ({rule_text(rep['choice'])}): {att}. "
        f"Against simpler orders (area under the coverage curve, v2 {m['auc']:.3f}): "
        + ", ".join(f"{VERB[meth[k]['verdict']]} {k} ({meth[k]['auc']:.3f})" for k in meth if k != "v2") + ".")
    return lines


def report_md(rep):
    m = rep["metrics"]["all"]
    rk = rep["ranking"]
    lines = verdict_lines(rep) + [""]
    lines += [f"# {rep['title']}: {rep['doc']} ({rep['exam_kind']} {rep['session']})", "",
              f"Training: {rep['training']['rows']} rows from {len(rep['training']['documents'])} documents, "
              f"everything except {rep['doc']} itself, any other paper sat in {rep['session']}, and anything dated "
              f"after {rep['session']}. "
              f"Ranking: {rk['file']} ({rk['types']} types; {rk['freeze']}).", ""]
    if rep.get("provenance_warnings"):
        lines += ["**Provenance warning (ranking profile differs from this score run):** "
                  + "; ".join(rep["provenance_warnings"]) + ".", ""]
    lines += ["Hit levels: verbatim = same question and same numbers; reworded = same question and same answer, "
              "wording changed; new-numbers = same method or template with new numbers; type = same question type, "
              "different wording; topic = only the topic was known; miss = nothing like it. Covered = verbatim, "
              "reworded, new-numbers or type.", "",
              "## Part by part", "",
              f"By marks: verbatim {pct(m['verbatim_share'])} ({num(m['verbatim_share'] * m['marks'])}), "
              f"reworded {pct(m['reworded_share'])} ({num(m['reworded_share'] * m['marks'])}), "
              f"new-numbers {pct(m['new_numbers_share'])} ({num(m['new_numbers_share'] * m['marks'])}), "
              f"type {pct(m['type_share'])} ({num(m['type_share'] * m['marks'])}), "
              f"topic {pct(m['topic_only_share'])} ({num(m['topic_only_share'] * m['marks'])}), "
              f"miss {pct(m['miss_share'])} ({num(m['miss_share'] * m['marks'])}).", ""]
    lines += table(["Q", "Part", "Marks", "Hit", "Matched training id", "Type", "Tier", "Score"],
                   [[p["q"], p["part"], num(p["marks"]), p["level"], p["matched"], p["type"],
                     p["tier"] or "not ranked", "" if p["score"] is None else f"{p['score']:.3f}"]
                    for p in rep["parts"]])
    y = rep["yields"]
    lines += ["## How each source did (yields)", "",
              f"Used for this ranking: {len(y['earlier_papers'])} earlier {rep['exam_kind']} paper(s)"
              + (f" ({', '.join(y['earlier_papers'])})" if y["earlier_papers"] else "")
              + ", each checked only against material that existed before it; touched and asked are summed over "
              "those papers." + cards_text(y["scorecards"]) + " "
              f"Smoothed = (asked + {num(y['prior_strength'])} x prior) / (touched + {num(y['prior_strength'])}), "
              f"priors from {y['priors']}. On this paper: of the types each source touched, how many this paper "
              "asked. " + (IN_PORTION_YIELDS if y["in_portion_only"] else "Every type is counted, in portion or "
                           "not: the portion labels describe the current exam, not this older paper."), ""]
    lines += table(["Source", "Prior", "Earlier: touched", "Earlier: asked", "Earlier: raw", "Smoothed (used)",
                    "This paper: touched", "This paper: asked", "This paper: rate"],
                   [[k, f"{v['prior']:.3f}", num(v["N"]), v["H"], "n/a" if v["raw"] is None else f"{v['raw']:.3f}",
                     f"{v['smoothed']:.3f}", v["this_paper_N"], v["this_paper_H"],
                     "n/a" if v["this_paper_rate"] is None else f"{v['this_paper_rate']:.3f}"]
                    for k, v in y["kinds"].items()])
    lines += ["## Against simpler orders", "",
              f"Every order studies the same number of types: {rk['tier1']} (the size of Tier 1) and "
              f"{rk['tier12']} (Tier 1+2). Area under the curve = average coverage after studying the top 10%, "
              "20%, ... 100% of types (0 to 1, higher is better). v2 wins or loses only by more than 0.02. "
              "Tied types (equal v2 score, same stars band, non-bank tail in bank_order, or equal document count) "
              "count as studied in random order, so a budget that cuts through a tie gets a fair share of each "
              "tied type.", ""]
    lines += table(["Order", f"Coverage, top {rk['tier1']}", f"Coverage, top {rk['tier12']}",
                    f"Attainable, top {rk['tier1']}", f"Attainable, top {rk['tier12']}", "Area", "Result"],
                   [[k, pct(v["coverage_t1"]), pct(v["coverage_t12"]), num(v["attainable_t1"]) or "n/a",
                     num(v["attainable_t12"]) or "n/a", f"{v['auc']:.3f}",
                     f"v2 {VERB[v['verdict']]} {k}" if "verdict" in v else ""]
                    for k, v in m["methods"].items()])
    lines += [f"- {k}: {d}." for k, d in ORDER_DESC.items()] + [""]
    lines += table(["Order"] + [f"{10 * i}%" for i in range(1, 11)],
                   [[k] + [pct(c) for c in v["curve"]] for k, v in m["methods"].items()])
    u = rep["undated_only"]
    if rep["leaks"] or u["marks"]:
        lines += ["## Possible leaks", ""]
    if u["marks"]:
        lines += [f"{num(u['marks'])} of the {num(u['covered_marks'])} covered marks rest only on undated "
                  f"training rows (verbatim, reworded, new-numbers or type hits). If those documents were written "
                  f"after the paper, coverage is overstated by up to {num(u['marks'])} marks.", ""]
    if rep["leaks"]:
        lines += ["These matched hits rely only on undated training rows. If any of those documents were "
                  "written after the paper, this report looks better than the ranking really is.", ""]
        lines += table(["Q", "Part", "Part id", "Matched (undated)"],
                       [[x["q"], x["part"], x["id"], x["matched"]] for x in rep["leaks"]])
    ip = rep["metrics"]["in_portion"]
    if ip:
        lines += ["## In-portion view", "",
                  "Some parts of this paper are marked out of portion for the current exam. Same metrics, "
                  "counting in-portion parts only:", ""]
        rows = [["Parts", m["parts"], ip["parts"]], ["Marks", num(m["marks"]), num(ip["marks"])]]
        for label, key in (("Coverage, whole sheet", "coverage_all"), ("Coverage, Tier 1", "coverage_t1"),
                           ("Coverage, Tier 1+2", "coverage_t12"), ("Verbatim share", "verbatim_share"),
                           ("Reworded share", "reworded_share"), ("New-numbers share", "new_numbers_share"),
                           ("Type share", "type_share"), ("Topic-only share", "topic_only_share"),
                           ("Miss share", "miss_share")):
            rows.append([label, pct(m[key]), pct(ip[key])])
        for label, key in (("Attainable, Tier 1", "tier1"), ("Attainable, Tier 1+2", "tier12"),
                           ("Attainable, everything", "all")):
            rows.append([label] + [f"{num(v['attainable'][key])}/{num(v['attainable']['max'])}"
                                   if v["attainable"]["max"] is not None else "n/a" for v in (m, ip)])
        for k in m["methods"]:
            rows.append([f"Area, {k}"] + [f"{v['methods'][k]['auc']:.3f}"
                                          + (f" (v2 {VERB[v['methods'][k]['verdict']]} {k})" if k != "v2" else "")
                                          for v in (m, ip)])
        lines += table(["Metric", "All parts", "In-portion parts"], rows)
    lines += ["## Biggest misses", ""]
    lines += (table(["Q", "Part", "Marks", "Hit", "Type", "Why"],
                    [[p["q"], p["part"], num(p["marks"]), p["level"], p["type"], p["reason"]]
                     for p in rep["misses"]])
              if rep["misses"] else ["None: every part was covered by a Tier 1 or Tier 2 type.", ""])
    return lines


# ---------------------------------------------------------------- freeze

def sha256(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError as e:
        fail(f"cannot read {path}: {e}", 2)


def freeze(path):
    rec = {"file": os.path.basename(path), "sha256": sha256(path),
           "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    write_json(path + ".freeze.json", rec)
    return rec


def check_freeze(path):
    """'ok', 'absent' or 'mismatch' for FILE against FILE.freeze.json."""
    fpath = path + ".freeze.json"
    try:
        with open(fpath, encoding="utf-8-sig") as f:
            rec = _load_json(f)
    except FileNotFoundError:
        return "absent"
    except OSError as e:
        fail(f"cannot read freeze file {fpath}: {e}", 2)
    except (UnicodeDecodeError, ValueError):
        return "mismatch"
    return "ok" if isinstance(rec, dict) and rec.get("sha256") == sha256(path) else "mismatch"


# ---------------------------------------------------------------- commands

def cmd_validate(a):
    rows, errors = read_ledger(a.ledger)
    if errors:
        print(f"FAILED: {len(errors)} problem(s) in {a.ledger}")
        for e in errors:
            print("  " + e)
        raise SystemExit(1)
    for r in rows:
        prep(r)
    _, links, _ = match(rows)
    item, tkey = group(rows, links)
    warns = []
    empty = sum(not r["qtype"] for r in rows)
    if empty:
        warns.append(f"{empty} row(s) have no qtype; each such item becomes its own type (item:<id>)")
    qtypes, topics, nonpaper_se = defaultdict(set), defaultdict(set), defaultdict(set)
    qp_seen = Counter()
    for r in rows:
        if r["source_type"] == "paper":
            qp_seen[r["doc"], r["q"], r["part"]] += 1
        elif r["doc"]:
            nonpaper_se[r["doc"]].add(r["session"])
        if r["qtype"]:
            qtypes[item[r["id"]]].add(r["qtype"])
            if r["topic"]:
                topics[r["qtype"]].add(r["topic"])
    warns += [f"doc '{d}' has mixed session values ({', '.join(s or '(undated)' for s in sorted(vals))})"
              for d, vals in sorted(nonpaper_se.items()) if len(vals) > 1]
    warns += [f"paper {d} Q{q}{f'({p})' if p else ''} appears {n} times (use distinct part labels like a-i, a-ii)"
              for (d, q, p), n in sorted(qp_seen.items()) if n > 1]
    warns += [f"item {i} merges rows with different qtypes ({', '.join(sorted(q))}); using {tkey[i]}"
              for i, q in sorted(qtypes.items()) if len(q) > 1]
    warns += [f"qtype {q} is used with {len(t)} topics ({', '.join(sorted(t))})"
              for q, t in sorted(topics.items()) if len(t) > 1]
    print(f"OK: {len(rows)} rows, {len({r['doc'] for r in rows})} documents, {len(set(item.values()))} items, "
          f"{len(set(tkey.values()))} types; {len(warns)} warning(s)")
    for w in warns:
        print("  warning: " + w)


def cmd_match(a):
    rows, (pairs, links, adj) = load(a.ledger)
    item, tkey = group(rows, links)
    out = outdir(a.out)
    recs = []
    for r in sorted(rows, key=lambda r: (item[r["id"]], r["id"])):
        b = min(adj.get(r["id"], ()), default=None)
        recs.append([r["id"], item[r["id"]], tkey[r["id"]], b[3] if b else "none", b[2] if b else "",
                     "" if not b or b[4] is None else f"{b[4]:.1f}"])
    write_csv(os.path.join(out, "items.csv"), ["id", "item", "type", "relation", "matched_to", "sim"], recs)
    text = {r["id"]: r["text"] for r in rows}
    near = sorted(((k, v) for k, v in pairs.items() if v[0] == "near" and item[k[0]] != item[k[1]]),
                  key=lambda kv: (-kv[1][2], kv[0]))
    write_csv(os.path.join(out, "review_pairs.csv"),
              ["id_a", "id_b", "sim", "sim_masked", "reason", "text_a", "text_b"],
              [[x, y, f"{v[1]:.1f}", f"{v[2]:.1f}", v[3], text[x], text[y]] for (x, y), v in near])
    n = Counter(v[0] for v in pairs.values())
    print(f"{len(rows)} rows -> {len(set(item.values()))} items -> {len(set(tkey.values()))} types. Links: "
          f"{n['verbatim']} verbatim, {n['template']} template, {n['same_as']} same_as. "
          f"{len(near)} near pair(s) to judge in review_pairs.csv (add same_as to merge). Written to {out}")


def ranking_md(cfg, target, ranked, outs, Y, used, cards, train, priors_src, note):
    kd = target["exam_kind"]
    cnt = Counter(t["tier"] for t in ranked)
    docs = sorted({r["doc"] for r in train})
    lines = [f"**Study order for {kd} {target['session']} ({cfg['course']}): {len(ranked)} question types ranked "
             f"into Tier 1 ({cnt[1]} types, study first), Tier 2 ({cnt[2]}) and Tier 3 ({cnt[3]}). Built from "
             f"{len(train)} rows in {len(docs)} documents; source yields measured on {len(used)} earlier {kd} "
             f"paper(s)" + (f" and {len(cards)} earlier scorecard(s)" if cards else "") + ".**", "",
             f"# Ranking: {cfg['course']} {kd} {target['session']}", "",
             "Score (0 to 1) says how strongly the evidence points at a question type. It sets the order of "
             "study; it is not a promise, and nothing in portion is dropped: study Tier 1, then Tier 2, then "
             "Tier 3. Run `cie.py backtest` on a past paper to see how well this kind of ranking worked before "
             "trusting it. Types with equal scores are listed most-documents-first and always share a tier.",
             ""] + ([note[0].upper() + note[1:], ""] if note else [])
    signals = {t["signal"] for t in ranked}
    if signals <= {"insufficient data"}:
        n = len({r["session"] for r in train if r["source_type"] == "paper" and r["exam_kind"] == kd})
        lines += [f"Signals (fixed, fading, new) need at least 3 past {kd} sessions; this ledger has {n}.", ""]
    flags = lambda t: ", ".join(x for x in ("uncertain portion" if t["portion_flag"] == "uncertain" else "",
                                            "" if t["signal"] == "insufficient data" else t["signal"]) if x)
    lines += ["## Ranking", ""]
    lines += table(["Rank", "Tier", "Score", "Type", "Topic", "Evidence", "Flags", "Example"],
                   [[t["rank"], t["tier"], f"{t['score']:.3f}", t["type"], t["topic"], t["evidence"], flags(t),
                     short(t["example"]["text"])] for t in ranked])
    if outs:
        lines += ["## Out of portion (not ranked)", "", "Every row of these types is marked portion=out.", ""]
        lines += table(["Type", "Topic", "Evidence"], [[t["type"], t["topic"], t["evidence"]] for t in outs])
    m = cfg["prior_strength"]
    lines += ["## How often each source came in the paper (yields)", "",
              (f"Measured on {len(used)} earlier {kd} paper(s): {', '.join(used)}. Each was checked only against "
               "material that existed before it." if used else f"No earlier {kd} paper in the ledger." if cards
               else f"No earlier {kd} paper, so every yield is its prior.") + cards_text(cards)
              + f" Smoothed = (asked + {num(m)} x prior) / (touched + {num(m)}). Priors from {priors_src}. "
              + IN_PORTION_YIELDS, ""]
    lines += table(["Source", "Types touched (N)", "Asked (H)", "Raw rate", "Smoothed (used)", "Prior", "Basis"],
                   [[k, num(v["N"]), v["H"], "n/a" if v["raw"] is None else f"{v['raw']:.3f}", f"{v['smoothed']:.3f}",
                     f"{v['prior']:.3f}", v["basis"]] for k, v in Y.items()])
    return lines


def cmd_rank(a):
    rows, (pairs, links, adj) = load(a.ledger)
    cfg = load_course(a.course)
    priors, psrc = load_priors(a.priors)
    target = cfg["target"]
    train = training(rows, target["session"])
    left = sorted({r["doc"] for r in rows if r["source_type"] == "paper" and r["session"] == target["session"]})
    note = (f"note: left out {', '.join(left)}: a paper sat in the target session {target['session']} cannot be "
            "known before the exam, so it is never evidence." if left else "")
    if note:
        print(note)
    Y, used, cards = yields(train, target, priors, cfg["prior_strength"], links, adj, in_portion=True,
                            history=load_history(a.history, cfg["course"]), hint_cap=cfg["hint_cap"])
    ranked, outs = rank_types(train, target, cfg, Y, links, use_portion=True)
    if not ranked:
        fail(f"no in-portion types to rank for {target['exam_kind']} {target['session']} "
             f"({len(train)} training rows, {len(outs)} excluded out of portion)", 1)
    out = outdir(a.out)
    write_ranking(os.path.join(out, "ranking.csv"), ranked)
    write_md(os.path.join(out, "ranking.md"), ranking_md(cfg, target, ranked, outs, Y, used, cards, train, psrc,
                                                         note))
    cnt = Counter(t["tier"] for t in ranked)
    write_json(os.path.join(out, "profile.json"), {
        "course": cfg["course"], "target": target, "priors": psrc, "prior_strength": cfg["prior_strength"],
        "half_life_years": cfg["half_life_years"], "tier_shares": cfg["tier_shares"],
        "hint_cap": cfg["hint_cap"], "uncertain_weight": cfg["uncertain_weight"],
        "format_weights": cfg["format_weights"],
        "training": {"rows": len(train), "documents": sorted({r["doc"] for r in train})},
        "left_out_same_session": left, "papers_used": used, "scorecards_used": cards, "yields": Y,
        "types_ranked": len(ranked),
        "tiers": {str(k): cnt[k] for k in (1, 2, 3)}, "excluded_out_of_portion": [t["type"] for t in outs]})
    print(f"Ranked {len(ranked)} types for {target['exam_kind']} {target['session']}: Tier 1 {cnt[1]}, "
          f"Tier 2 {cnt[2]}, Tier 3 {cnt[3]}; {len(outs)} out of portion. Yields from {len(used)} earlier "
          f"paper(s)" + (f" and {len(cards)} scorecard(s)" if cards else "") + f". Written to {out}")


def write_report(out, name, rep):
    write_json(os.path.join(out, name + ".json"), rep)
    write_md(os.path.join(out, name + ".md"), report_md(rep))
    m = rep["metrics"]["all"]
    for ln in verdict_lines(rep):
        if ln:
            print(ln.replace("**", ""))
    print(f"Written to {os.path.join(out, name)}.md and .json")
    return m


def cmd_backtest(a):
    rows, M = load(a.ledger)
    cfg = load_course(a.course)
    P = load_priors(a.priors)
    priors = P[0]
    paper = paper_rows(rows, a.holdout)
    target = {"exam_kind": paper[0]["exam_kind"], "session": paper[0]["session"]}
    train = training(rows, target["session"], a.holdout)
    current = is_target(cfg, target)
    history = load_history(a.history, cfg["course"])
    Y, _, _ = yields(train, target, priors, cfg["prior_strength"], M[1], M[2], current, history,
                     hint_cap=cfg["hint_cap"])
    ranked, outs = rank_types(train, target, cfg, Y, M[1], use_portion=current)
    if not ranked:
        fail(f"no training types available before {a.holdout} ({target['session']}) to rank "
             f"({len(train)} training rows, {len(outs)} excluded out of portion)", 1)
    out = outdir(a.out)
    path = os.path.join(out, "ranking.csv")
    write_ranking(path, ranked)
    rec = freeze(path)
    rep = score_paper(rows, M, cfg, P, a.holdout, read_ranking(path), "Backtest",
                      {"file": "ranking.csv", "sha256": rec["sha256"], "freeze": "frozen by this backtest; portion "
                       + ("labels applied, as this paper is the course target" if current else
                          "labels ignored, as they describe the current target, not this paper")}, history)
    write_report(out, "backtest", rep)


def check_profile_provenance(ranking_path, rep, cfg=None):
    """Warn if sibling profile.json next to ranking.csv is unreadable or disagrees with score's config/priors/training."""
    prof_path = os.path.join(os.path.dirname(os.path.abspath(ranking_path)), "profile.json")
    if not os.path.exists(prof_path):
        return []
    try:
        with open(prof_path, encoding="utf-8-sig") as f:
            prof = _load_json(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return [f"unreadable sibling profile.json ({e})"]
    if not isinstance(prof, dict):
        return ["invalid sibling profile.json (not a JSON object)"]
    warns = []
    if cfg and "course" in prof and prof["course"] != cfg["course"]:
        warns.append(f"course mismatch: ranking used {prof['course']!r}, score used {cfg['course']!r}")
    if "target" in prof and prof["target"] != {"exam_kind": rep["exam_kind"], "session": rep["session"]}:
        warns.append(f"target mismatch: ranking used {prof['target']!r}, score used "
                     f"{ {'exam_kind': rep['exam_kind'], 'session': rep['session']}!r}")
    if "training" in prof and prof["training"] != rep["training"]:
        warns.append(f"training mismatch: ranking used {prof['training']!r}, score used {rep['training']!r}")
    def _num_eq(val, ref):
        try:
            return round(_finite_float(val, "v"), 9) == round(float(ref), 9)
        except (ValueError, TypeError, OverflowError):
            return False

    if cfg:
        for k in ("half_life_years", "prior_strength", "hint_cap", "uncertain_weight"):
            if k in prof and not _num_eq(prof[k], cfg[k]):
                warns.append(f"{k} mismatch: ranking used {prof[k]!r}, score used {cfg[k]!r}")
        if "tier_shares" in prof:
            ps = prof["tier_shares"]
            if (not isinstance(ps, list) or len(ps) != len(cfg["tier_shares"])
                    or not all(_num_eq(x, y) for x, y in zip(ps, cfg["tier_shares"]))):
                warns.append(f"tier_shares mismatch: ranking used {ps!r}, score used {cfg['tier_shares']!r}")
        if "format_weights" in prof:
            pfw, cfw = prof["format_weights"], cfg["format_weights"]
            if (not isinstance(pfw, dict) or set(pfw) != set(cfw)
                    or not all(_num_eq(pfw[k], cfw[k]) for k in cfw)):
                warns.append(f"format_weights mismatch: ranking used {pfw!r}, score used {cfw!r}")
    prof_y = prof.get("yields")
    rep_y = rep["yields"].get("kinds")
    if isinstance(prof_y, dict) and isinstance(rep_y, dict):
        diffs = []
        for k in sorted(set(prof_y) | set(rep_y)):
            pv = prof_y.get(k, {}).get("prior") if isinstance(prof_y.get(k), dict) else None
            rv = rep_y.get(k, {}).get("prior") if isinstance(rep_y.get(k), dict) else None
            if rv is None or not _num_eq(pv, rv):
                diffs.append(f"{k} {pv!r} vs {rv!r}")
        if diffs:
            warns.append("priors mismatch: " + ", ".join(diffs))
    elif prof.get("priors") and prof["priors"] != rep["yields"]["priors"]:
        warns.append(f"priors mismatch: ranking used {prof['priors']!r}, score used {rep['yields']['priors']!r}")
    if "scorecards_used" in prof and prof["scorecards_used"] != rep["yields"]["scorecards"]:
        warns.append(f"history mismatch: ranking used {prof['scorecards_used']}, score used {rep['yields']['scorecards']}")
    if "papers_used" in prof and prof["papers_used"] != rep["yields"]["earlier_papers"]:
        warns.append(f"earlier papers mismatch: ranking used {prof['papers_used']}, score used {rep['yields']['earlier_papers']}")
    return warns


def cmd_score(a):
    rows, M = load(a.ledger)
    cfg = load_course(a.course)
    P = load_priors(a.priors)
    if not os.path.isfile(a.ranking):
        fail(f"cannot read ranking {a.ranking}: no such file", 2)
    status = check_freeze(a.ranking)
    if status == "mismatch":
        fail(f"{a.ranking} does not match {a.ranking}.freeze.json: the ranking changed after it was frozen", 1)
    if status == "absent":
        print(f"warning: no {a.ranking}.freeze.json, so nothing proves this ranking was made before the exam")
    ranking = read_ranking(a.ranking)
    info = {"file": os.path.basename(a.ranking), "sha256": sha256(a.ranking),
            "freeze": "freeze file verified" if status == "ok" else "no freeze file"}
    rep = score_paper(rows, M, cfg, P, a.actual, ranking, "Scorecard", info, load_history(a.history, cfg["course"]))
    pwarns = check_profile_provenance(a.ranking, rep, cfg)
    if pwarns:
        rep["provenance_warnings"] = pwarns
        for w in pwarns:
            print("warning: " + w, file=sys.stderr)
    out = outdir(a.out)
    m = write_report(out, "scorecard", rep)
    line = {"course": cfg["course"], "doc": rep["doc"], "exam_kind": rep["exam_kind"], "session": rep["session"],
            "in_portion_only": rep["yields"]["in_portion_only"],
            "ranking_sha256": info["sha256"], "parts": m["parts"], "marks": m["marks"],
            "coverage_all": m["coverage_all"], "coverage_t1": m["coverage_t1"], "coverage_t12": m["coverage_t12"],
            "attainable": m["attainable"], "auc": {k: v["auc"] for k, v in m["methods"].items()},
            "verdicts": {k: v["verdict"] for k, v in m["methods"].items() if k != "v2"},
            "yields_this_paper": {k: [v["this_paper_N"], v["this_paper_H"]] for k, v in rep["yields"]["kinds"].items()
                                  if v["this_paper_N"]}}
    hist_out = os.path.join(out, "history.jsonl")
    hist_line = json.dumps(line, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        need_nl = False
        if os.path.isfile(hist_out) and os.path.getsize(hist_out) > 0:
            with open(hist_out, "rb") as rf:
                rf.seek(-1, os.SEEK_END)
                need_nl = rf.read(1) != b"\n"
        with open(hist_out, "a", encoding="utf-8") as f:
            f.write(("\n" if need_nl else "") + hist_line)
    except OSError as e:
        fail(f"cannot write {hist_out}: {e}", 2)
    if a.history and os.path.abspath(a.history) != os.path.abspath(hist_out):
        print(f"note: appended to {hist_out}; merge into {a.history} to keep one canonical history file",
              file=sys.stderr)


def cmd_freeze(a):
    if not os.path.isfile(a.file):
        fail(f"no such file: {a.file}", 2)
    if a.verify:
        status = check_freeze(a.file)
        if status != "ok":
            fail(f"{a.file}: {'no freeze file' if status == 'absent' else 'does not match its freeze file'}", 1)
        print(f"{a.file} matches {a.file}.freeze.json")
    else:
        rec = freeze(a.file)
        print(f"Froze {a.file}: sha256 {rec['sha256']} at {rec['utc']} -> {a.file}.freeze.json")


def cmd_gaps(a):
    if a.min_drills < 1:
        fail(f"--min-drills must be at least 1 (got {a.min_drills})", 2)
    rows, (pairs, links, adj) = load(a.ledger)
    item, tkey = group(rows, links)
    by = defaultdict(list)
    for r in rows:
        by[tkey[r["id"]]].append(r)
    recs, skipped = [], 0
    for g in sorted({tkey[r["id"]] for r in rows if r["source_type"] == "paper"}):
        rs = by[g]
        portions = {r["portion"] or "in" for r in rs}
        if portions == {"out"}:  # a drill gap in a topic that is out of portion is not worth the student's time
            skipped += 1
            continue
        in_rs = [r for r in rs if r["portion"] != "out"]
        fmt = most_common(r["format"] for r in in_rs) or most_common(r["format"] for r in rs)
        n = len({item[r["id"]] for r in in_rs if r["source_type"] not in NON_PRACTICE})
        flags = (["no practice item outside papers"] if n == 0 else []) + \
                ([f"{fmt} type with {n} drill(s), want {a.min_drills}"] if fmt in DRILL_FORMATS and n < a.min_drills
                 else [])
        label = g + (" (uncertain portion)" if "in" not in portions else "")
        recs.append((label, fmt, ", ".join(sorted({r["doc"] for r in rs if r["source_type"] == "paper"})), n, flags))
    recs.sort(key=lambda x: (not x[4], x[0]))
    known_topics = {r["topic"] for r in rows if r["source_type"] not in ("syllabus", "hint")
                    and r["portion"] != "out" and r["topic"]}
    known_types = {tkey[r["id"]] for r in rows if r["source_type"] not in ("syllabus", "hint")
                   and r["portion"] != "out"}
    syl = [r for r in rows if r["source_type"] == "syllabus" and r["portion"] != "out"]
    lonely = [r for r in syl if (r["topic"] and r["topic"] not in known_topics)
              or (r["qtype"] and tkey[r["id"]] not in known_types)]
    untagged = [r for r in syl if not r["topic"] and not r["qtype"]]
    flagged = [x for x in recs if x[4]]
    lines = [f"**{len(flagged)} of {len(recs)} question types asked in past papers need more practice items; "
             f"{len(lonely)} of {len(syl)} in-portion syllabus lines have no question in any other source.**", "",
             "# Gaps", "",
             f"Checked {len(rows)} rows from {len({r['doc'] for r in rows})} documents. Practice items exclude "
             f"papers, syllabus bullets and hint lines. A drill type (numerical, output, errors, program) needs at "
             f"least {a.min_drills} practice items: one bank example is not enough when the paper can ask five at once."
             + (f" {skipped} paper question type(s) marked out of portion were not checked." if skipped else ""), "",
             "## (a) Question types from past papers", ""]
    lines += table(["Type", "Format", "Asked in", "Practice items outside papers", "Gap"],
                   [[g, fmt, papers, n, "; ".join(f) or "ok"] for g, fmt, papers, n, f in recs])
    lines += ["## (b) Syllabus topics with no question", ""]
    lines += (table(["Syllabus row", "Topic", "Type", "Text"],
                    [[r["id"], r["topic"], r["qtype"], short(r["text"])] for r in lonely])
              if lonely else ["None.", ""])
    if untagged:
        lines += [f"{len(untagged)} syllabus row(s) have no topic or qtype, so they could not be checked: "
                  + ", ".join(r["id"] for r in untagged) + ".", ""]
    out = outdir(a.out)
    write_md(os.path.join(out, "gaps.md"), lines)
    print(lines[0].replace("**", "") + f" Written to {os.path.join(out, 'gaps.md')}")


def _nat_key(s):
    """Natural sort key so Q2 sorts before Q10 and part 'a-i' before 'a-ii', independent of CSV row order."""
    return tuple((0, int(p), "") if p.isdecimal() else (1, 0, p.lower()) for p in re.findall(r"[0-9]+|[^0-9]+", s))


def cmd_mock(a):
    rows, (pairs, links, adj) = load(a.ledger)
    cfg = load_course(a.course)
    target = cfg["target"]
    ranking = read_ranking(a.ranking)
    papers = sorted({(r["session"], r["doc"]) for r in rows if r["source_type"] == "paper"
                     and r["exam_kind"] == target["exam_kind"] and r["session"] < target["session"]})
    if not papers:
        fail(f"no {target['exam_kind']} paper before {target['session']} to copy the layout from", 1)
    latest = papers[-1][1]
    train = training(rows, target["session"])
    _, ttype = group(train, links)
    by = defaultdict(list)
    for r in train:
        by[ttype[r["id"]]].append(r)
    unknown = [t["type"] for t in ranking if t["type"] not in by]
    if len(unknown) == len(ranking):
        fail(f"none of the {len(ranking)} type(s) in {a.ranking} exist in training rows before "
             f"{target['session']} (wrong ranking file?)", 1)
    if unknown:
        print(f"warning: {len(unknown)} ranked type(s) not found in training data "
              f"({', '.join(unknown[:5])}{', ...' if len(unknown) > 5 else ''})", file=sys.stderr)
    in_by = {g: ([r for r in rs if r["portion"] != "out"] or rs) for g, rs in by.items()}
    fmt = {g: most_common(r["format"] for r in rs) for g, rs in in_by.items()}
    unit = {g: most_common(r["unit"] for r in rs) for g, rs in in_by.items()}
    co = {g: most_common(r["co"] for r in rs) for g, rs in in_by.items()}
    slots = sorted((r for r in rows if r["doc"] == latest),
                   key=lambda s: (_nat_key(s["q"]), _nat_key(s["part"]), s["id"]))
    used, recs = set(), []
    for s in slots:
        free = [t for t in ranking if t["type"] not in used]
        out_slot = s["portion"] == "out"
        if not free:
            slot = [s["q"], s["part"], s["marks"], s["format"],
                    "" if out_slot else s["co"], s["bloom"], "" if out_slot else s["unit"]]
            recs.append(slot + ["", "", "", "", "no unused type left in the ranking"])
            continue
        want_unit = "" if out_slot else s["unit"]
        # Tier 1 and 2 first; inside that, format match, then unit match (ignored if prior slot is out), then rank
        t = min(free, key=lambda t: (t["tier"] == 3, bool(s["format"]) and fmt.get(t["type"], "") != s["format"],
                                     bool(want_unit) and unit.get(t["type"], "") != want_unit, t["rank"]))
        used.add(t["type"])
        g_rows = in_by.get(t["type"], [])
        ex = example(g_rows) if g_rows else {"id": "", "text": ""}
        slot_unit = unit.get(t["type"], "") if out_slot else s["unit"]
        slot_co = co.get(t["type"], "") if out_slot else s["co"]
        slot = [s["q"], s["part"], s["marks"], s["format"], slot_co, s["bloom"], slot_unit]
        recs.append(slot + [t["type"], t["tier"], f"{t['score']:.9f}", ex["id"], ex["text"]])
    out = outdir(a.out)
    write_csv(os.path.join(out, "mock_blueprint.csv"), ["q", "part", "marks", "format", "co", "bloom", "unit", "type",
                                                         "tier", "score", "example_id", "example_text"], recs)
    print(f"Practice paper blueprint (a practice paper, not a prediction): {len(recs)} slots in the layout of "
          f"{latest}, filled from {os.path.basename(a.ranking)}. Written to {os.path.join(out, 'mock_blueprint.csv')}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="cie.py", description="Rank exam question types from counted evidence (a ledger of every question "
        "from every source) and check the ranking on held-out past papers. Contract: docs/v2-spec.md.")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def cmd(name, func, help_, ledger=True, course=False, out=True, priors=False):
        p = sub.add_parser(name, help=help_, description=help_)
        if ledger:
            p.add_argument("ledger", metavar="LEDGER", help="ledger.csv (spec section 3)")
        if course:
            p.add_argument("--course", required=True, metavar="COURSE.json", help="course.json (spec section 4)")
        if out:
            p.add_argument("--out", required=True, metavar="DIR",
                           help="folder for the output files (created if missing)")
        if priors:  # the commands that measure yields
            p.add_argument("--priors", metavar="PRIORS.json", help="prior yields (default: ../references/priors.json "
                           "next to this script, else built-in values)")
            p.add_argument("--history", metavar="history.jsonl", help="earlier scorecards written by score; their "
                           "per-source counts are added to the yields")
        p.set_defaults(func=func)
        return p

    cmd("validate", cmd_validate, "Check the ledger. Exit 1 on errors; warnings keep exit 0.", out=False)
    cmd("match", cmd_match, "Link repeated questions: writes items.csv and review_pairs.csv.")
    cmd("rank", cmd_rank, "Score and tier every question type for the target exam: writes ranking.csv, "
        "ranking.md and profile.json.", course=True, priors=True)
    p = cmd("freeze", cmd_freeze, "Record the sha256 of FILE in FILE.freeze.json, or check it with --verify.",
            ledger=False, out=False)
    p.add_argument("file", metavar="FILE", help="the file to freeze or check, e.g. ranking.csv")
    p.add_argument("--verify", action="store_true", help="exit 1 if FILE no longer matches FILE.freeze.json")
    p = cmd("backtest", cmd_backtest, "Rank blind as if before past paper DOC, freeze that ranking, then score DOC "
            "against it: writes ranking.csv (+freeze), backtest.json and backtest.md.", course=True, priors=True)
    p.add_argument("--holdout", required=True, metavar="DOC", help="doc id of the past paper to hold out")
    p = cmd("score", cmd_score, "Score the real paper DOC against a frozen ranking: writes scorecard.json, "
            "scorecard.md and appends a line to history.jsonl.", course=True, priors=True)
    p.add_argument("--actual", required=True, metavar="DOC", help="doc id of the paper that was set")
    p.add_argument("--ranking", required=True, metavar="ranking.csv", help="the ranking made before the exam")
    p = cmd("gaps", cmd_gaps, "List paper question types with too few practice items, and syllabus topics with "
            "no question: writes gaps.md.")
    p.add_argument("--min-drills", type=int, default=8, metavar="N", help="practice items wanted per drill type "
                   "(default 8)")
    p = cmd("mock", cmd_mock, "Fill the layout of the latest paper of the target kind with top-ranked types "
            "(a practice paper, not a prediction): writes mock_blueprint.csv.", course=True)
    p.add_argument("--ranking", required=True, metavar="ranking.csv", help="ranking.csv from rank or backtest")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a Windows pipe uses the ANSI code page: a path like 'λ' must not crash
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    a.func(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
