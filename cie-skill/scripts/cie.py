#!/usr/bin/env python3
"""cie.py: rank exam question types from counted evidence and backtest the ranking on held-out past papers.

Contract: docs/v2-spec.md. Standard library only, Python >= 3.9.
Exit codes: 0 success, 1 validation failure, 2 usage error.
"""
import argparse
import csv
import difflib
import hashlib
import json
import math
import os
import re
import sys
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
PRIORS = {"assignment": 0.33, "hint": 0.60, "past_same": 0.33, "past_other": 0.24, "tutorial": 0.36,
          "lab": 0.08, "qb": 0.28, "model": 0.39, "notes": 0.11, "syllabus": 0.19}  # = references/priors.json
KINDS = list(PRIORS)
DEFAULTS = {"default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]}, "papers": {},
            "half_life_years": 2.0, "prior_strength": 4, "tier_shares": [0.5, 0.85]}
COVERED = ("verbatim", "reworded", "new-numbers", "type")
HIT_LEVELS = ("verbatim", "reworded", "new-numbers", "type", "topic", "miss")
LINKS = {"same_as": 0, "verbatim": 1, "template": 2}  # relations that merge rows into items, strongest first
LEAD = [tuple(p.split()) for p in (
    "with a neat sketch", "with a neat diagram", "with neat sketch", "with neat diagram", "with a sketch",
    "with a diagram", "a note on", "short note on", "note on", "explain", "define", "describe", "discuss",
    "write", "state", "derive", "obtain", "briefly", "and")]
NEG = {"not", "no", "never", "non"}
TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+")
SESSION = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
ORDER_DESC = {
    "v2": "this engine's score order",
    "stars": "the old star rule: past-paper and assignment types first, then bank, tutorial, lab and "
             "syllabus types, then notes-only, each in ledger order",
    "bank_order": "the question bank in its own order, then everything else in ledger order",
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
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def write_md(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")


def table(header, rows):
    cell = lambda v: str(v).replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    return (["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows] + [""])


def short(text, n=70):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 3].rstrip() + "..."


def outdir(path):
    os.makedirs(path, exist_ok=True)
    return path


# ---------------------------------------------------------------- ledger (spec 3)

def read_ledger(path):
    """Rows (every known column present, '' when missing) and the list of validation errors."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:  # -sig: tolerate the BOM Excel writes
            reader = csv.DictReader(f)
            header = [h.strip() for h in reader.fieldnames or []]
            raw = [{k.strip(): (v or "").strip() for k, v in r.items() if k is not None} for r in reader]
    except OSError as e:
        fail(f"cannot read ledger {path}: {e}", 2)
    errors = [f"missing required column '{c}'" for c in REQUIRED if c not in header]
    ids = {r.get("id", "") for r in raw}
    rows, seen = [], set()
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
        ok_marks = re.fullmatch(r"\d+(\.\d+)?", row["marks"])
        if row["marks"] and not ok_marks:
            errors.append(f"{at}: marks '{row['marks']}' is not a number")
        if row["session"] and not SESSION.fullmatch(row["session"]):
            errors.append(f"{at}: session '{row['session']}' is not YYYY-MM")
        if row["source_type"] == "paper":
            errors += [f"{at}: paper row without '{c}'" for c in PAPER_REQUIRED if not row[c]]
        if row["same_as"] and row["same_as"] not in ids:
            errors.append(f"{at}: same_as '{row['same_as']}' is not an id in the ledger")
        row["_i"], row["_marks"] = i, float(row["marks"]) if ok_marks else None
        rows.append(row)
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

def normalise(text):
    """Token list, masked token list (numbers -> '#') and the numbers in order."""
    s = re.sub(r"\\[a-zA-Z]+", " ", text).lower()  # LaTeX commands
    s = s.replace("cannot", "can not").replace("n't", " not")
    s = re.sub(r"\b(non|un|in)-(?=[^\W\d_])", r"\1", s)  # 'non-ferrous' -> 'nonferrous' so the prefix check sees it
    full = TOKEN.findall(s)
    toks = full
    while True:
        for p in LEAD:
            if tuple(toks[:len(p)]) == p:
                toks = toks[len(p):]
                break
        else:
            break
    toks = toks or full  # a text made only of command words keeps them
    return toks, ["#" if t[0].isdecimal() else t for t in toks], [t for t in toks if t[0].isdecimal()]


def prep(r):
    r["_tok"], r["_mask"], r["_num"] = normalise(r["text"])
    r["_set"] = set(r["_mask"])


def negation_differs(a, b):
    sa, sb = set(a), set(b)
    if sa & NEG != sb & NEG:
        return True
    for x, y in ((sa, sb), (sb, sa)):
        for t in x - y:
            for p in ("non", "un", "in"):
                if t.startswith(p) and len(t) - len(p) >= 4 and t[len(p):] in y:
                    return True
    return False


def key_word_differs(a, b):
    """Both texts keep a word of 4+ letters the other lacks ('petrol' vs 'diesel'); extra words on one side
    only do not count."""
    ca, cb = Counter(t for t in a if not t[0].isdecimal()), Counter(t for t in b if not t[0].isdecimal())
    return any(len(t) >= 4 for t in ca - cb) and any(len(t) >= 4 for t in cb - ca)


def relation(a, b):
    """(relation or None, sim, sim_masked, reason) for two prepared rows."""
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
    for i, a in enumerate(srt):
        for b in srt[i + 1:]:
            if len(a["_set"] & b["_set"]) >= 0.3 * len(a["_set"] | b["_set"]):
                rel = relation(a, b)
                if rel[0]:
                    pairs[a["id"], b["id"]] = rel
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


def resolve(train, paper, links, adj):
    """Hit level, matched training id, type and leak flag of each part of a scored paper (spec 7).

    Training types come from the training rows alone, so the scored paper can never re-label them.
    Hit levels: verbatim (same question and numbers), reworded (same question and answer, wording changed),
    new-numbers (same numerical method or template with new numbers), type (same qtype, different wording),
    topic (only the topic was known), miss (nothing like it)."""
    _, ttype = group(train, links)
    citem, ctype = group(train + paper, links)
    tset = set(ttype)
    by_id = {r["id"]: r for r in train + paper}
    mates, by_type, by_topic = defaultdict(list), {}, {}
    for r in train:
        mates[citem[r["id"]]].append(r)
        by_type.setdefault(ttype[r["id"]], r["id"])
        if r["topic"]:
            by_topic.setdefault(r["topic"], r["id"])
    hits = {}
    for p in paper:
        m, g = mates.get(citem[p["id"]]), ctype[p["id"]]
        if m:
            directs = [c for c in adj.get(p["id"], ()) if c[2] in tset]
            direct = min(directs, default=None)
            mid = direct[2] if direct else min(r["id"] for r in m)
            leak = all(r["source_type"] in ("qb", "model", "tutorial") and not r["session"] for r in m)
            if any(relation(p, r)[0] == "verbatim" for r in m):
                lvl = "verbatim"
            elif direct and direct[3] == "template":
                lvl = "new-numbers"
            elif any(c[3] == "same_as" for c in directs) or not directs:
                if p["format"] == "numerical":
                    lvl = "verbatim" if p["_num"] == by_id[mid]["_num"] else "new-numbers"
                else:
                    lvl = "reworded"
            else:
                lvl = "new-numbers"
            hits[p["id"]] = (lvl, mid, ttype[mid], leak)
        elif g in by_type:
            lvl = "new-numbers" if p["format"] == "numerical" else "type"
            hits[p["id"]] = (lvl, by_type[g], g, False)
        elif p["topic"] in by_topic:
            hits[p["id"]] = ("topic", by_topic[p["topic"]], g, False)
        else:
            hits[p["id"]] = ("miss", "", g, False)
    return ttype, hits


def paper_yield(train, paper, target_kind, links, adj, in_portion=False):
    """{kind: (N types touched by training rows of that kind, H of those the paper asked)}. With in_portion,
    types whose training rows are all portion=out count in neither: they cannot be asked in the target exam."""
    ttype, hits = resolve(train, paper, links, adj)
    asked = {h[2] for h in hits.values() if h[0] in COVERED}
    touched, keep = defaultdict(set), set()
    for r in train:
        touched[kind(r, target_kind)].add(ttype[r["id"]])
        if r["portion"] != "out" or not in_portion:
            keep.add(ttype[r["id"]])
    return {k: (len(v & keep), len(v & keep & asked)) for k, v in touched.items()}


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
    last = {}
    for i, text in enumerate(texts, 1):
        if not text.strip():
            continue
        try:
            rec = json.loads(text)
            ok = (isinstance(rec["doc"], str) and rec["doc"] and SESSION.fullmatch(rec["session"])
                  and all(k in PRIORS and len(v) == 2 and all(isinstance(x, int) for x in v) and 0 <= v[1] <= v[0]
                          for k, v in rec["yields_this_paper"].items()))
        except (ValueError, TypeError, KeyError, AttributeError):
            ok = False
        if not ok:
            fail(f"{path} line {i}: not a scorecard line written by cie.py score", 1)
        if rec.get("course", course) == course:  # old lines carry no course
            last[rec["doc"]] = rec
    return list(last.values())


def yields(train, target, priors, m, links, adj, in_portion=False, history=()):
    """Smoothed yields pooled over earlier papers of the target kind, each scored only against what existed
    before it, plus earlier scorecards from history.jsonl (each measured with the portion of its own exam)."""
    papers = sorted({(r["session"], r["doc"]) for r in train if r["source_type"] == "paper"
                     and r["exam_kind"] == target["exam_kind"] and r["session"] < target["session"]})
    N, H = Counter(), Counter()
    for sess, doc in papers:
        got = paper_yield(training(train, sess, doc), [r for r in train if r["doc"] == doc],
                          target["exam_kind"], links, adj, in_portion)
        for k, (n, h) in got.items():
            N[k] += n
            H[k] += h
    walked = {d for _, d in papers}  # their scorecards would count the same paper twice
    cards = sorted((c for c in history if c["session"] < target["session"] and c["doc"] not in walked),
                   key=lambda c: (c["session"], c["doc"]))
    for c in cards:
        for k, (n, h) in c["yields_this_paper"].items():
            N[k] += n
            H[k] += h
    Y = {}
    for k, pr in priors.items():
        n, h = N[k], H[k]
        Y[k] = {"N": n, "H": h, "raw": h / n if n else None,
                "smoothed": (h + m * pr["pi0"]) / (n + m) if n + m else pr["pi0"],
                "prior": pr["pi0"], "basis": pr["basis"]}
        if not n:
            Y[k]["note"] = ("no earlier paper of the target kind; prior used" if not papers
                            else "no type of this kind before the earlier papers; prior used")
    return Y, [d for _, d in papers], [c["doc"] for c in cards]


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
        for g in b:
            w[g] = min(max(n - start, 0), len(b)) / len(b)
        start += len(b)
    return w


def example(rs):
    """The most recent paper row of a type, else its first row in ledger order."""
    return max((r for r in rs if r["source_type"] == "paper"), key=lambda r: r["session"], default=rs[0])


def signal(rs, kind_papers):
    if len(kind_papers) < 3:
        return "insufficient data"
    docs = {r["doc"] for r in rs}
    seen = [d in docs for _, d in kind_papers]
    out = []
    if 10 * sum(seen) >= 7 * len(seen):
        out.append("fixed")
    if any(seen[:-2]) and not any(seen[-2:]):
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
                factors.append((f"{k}: {', '.join(docs)}", Y[k]["smoothed"]))
        portions = {r["portion"] or "in" for r in rs}
        flag = "in" if "in" in portions else "uncertain" if "uncertain" in portions else "out"
        t = {"type": g, "score": 1 - math.prod(1 - f for _, f in factors), "docs": len({r["doc"] for r in rs}),
             "first": rs[0]["_i"],
             "evidence": "; ".join(e for e, _ in factors), "item_ids": sorted({item[r["id"]] for r in rs}),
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
            raw = list(csv.DictReader(f))
        out = [{"type": r["type"], "rank": int(r["rank"]), "tier": int(r["tier"]), "score": float(r["score"])}
               for r in raw]
    except OSError as e:
        fail(f"cannot read ranking {path}: {e}", 2)
    except (KeyError, ValueError, TypeError):
        fail(f"{path} is not a ranking.csv written by cie.py", 1)
    return sorted(out, key=lambda t: t["rank"])


# ---------------------------------------------------------------- config

def choice_rule(c):
    """A list of rule groups; one object in course.json is a list of one (a SEE has one group per unit)."""
    return [{"compulsory": [str(q) for q in r.get("compulsory", [])], "choose": int(r["choose"]),
             "from": [str(q) for q in r["from"]]} for r in (c if isinstance(c, list) else [c])]


def load_course(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
    except OSError as e:
        fail(f"cannot read course file {path}: {e}", 2)
    except ValueError as e:
        fail(f"{path} is not valid JSON: {e}", 1)
    if not isinstance(raw, dict):
        fail(f"{path} must hold a JSON object", 1)
    cfg = dict(DEFAULTS, **raw)
    t = cfg.get("target")
    if not cfg.get("course") or not isinstance(t, dict) or not t.get("exam_kind") \
            or not SESSION.fullmatch(str(t.get("session", ""))):
        fail(f"{path}: needs \"course\" and \"target\": {{\"exam_kind\": ..., \"session\": \"YYYY-MM\"}}", 1)
    try:
        cfg["default_choice"] = choice_rule(cfg["default_choice"])
        cfg["papers"] = {d: {"choice": choice_rule(p["choice"])} for d, p in cfg["papers"].items() if "choice" in p}
        cfg["half_life_years"] = float(cfg["half_life_years"])
        cfg["prior_strength"] = float(cfg["prior_strength"])
        cfg["tier_shares"] = [float(x) for x in cfg["tier_shares"]]
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        fail(f"{path}: bad value ({e!r}); see docs/v2-spec.md section 4", 1)
    s = cfg["tier_shares"]
    if cfg["half_life_years"] <= 0 or cfg["prior_strength"] < 0 or len(s) != 2 or not 0 < s[0] <= s[1] <= 1:
        fail(f"{path}: need half_life_years > 0, prior_strength >= 0 and 0 < tier_shares[0] <= tier_shares[1] <= 1", 1)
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
            data = json.load(f)["yields"]
        for k, v in data.items():
            if k not in priors or not isinstance(v, dict) or not 0 <= float(v["pi0"]) <= 1:
                raise ValueError(k)
            priors[k] = {"pi0": float(v["pi0"]), "basis": str(v.get("basis", ""))}
    except OSError as e:
        fail(f"cannot read priors {src}: {e}", 2)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        fail(f"{src}: bad priors file ({e}); expected {{\"yields\": {{kind: {{\"pi0\": 0..1}}}}}}", 1)
    return priors, path or "references/priors.json"


def paper_rows(rows, doc):
    paper = [r for r in rows if r["doc"] == doc]
    if not paper or paper[0]["source_type"] != "paper":
        fail(f"'{doc}' is not a paper document in the ledger", 2)
    if not sum(r["_marks"] for r in paper):
        fail(f"paper {doc} has 0 marks in total; nothing to score", 1)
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


def evaluate(parts, rule, problem, orders, n1, n12):
    """All metrics for one set of parts. orders: {method: tie blocks}; every method is scored at the same budgets,
    with a covered part counting by the weight of its type (1 studied, 0 not, k/B inside a cut tie block)."""
    total = sum(p["marks"] for p in parts)

    def by_q(w=None, everything=False):
        d = defaultdict(float)
        for p in parts:
            if everything or p["level"] in COVERED:
                d[p["q"]] += p["marks"] * (1 if everything or w is None else w.get(p["type"], 0))
        return d

    def cov(w=None):
        return sum(by_q(w).values()) / total

    def att(w=None):
        return None if problem else best_of(by_q(w), rule)

    share = lambda lvl: sum(p["marks"] for p in parts if p["level"] == lvl) / total
    methods = {}
    for name, bl in orders.items():
        n = sum(len(b) for b in bl)
        curve = [cov(weights(bl, (i * n + 9) // 10)) for i in range(1, 11)]  # ceil(i*n/10) in integers
        w1, w12 = weights(bl, n1), weights(bl, n12)
        methods[name] = {"coverage_t1": cov(w1), "coverage_t12": cov(w12), "attainable_t1": att(w1),
                         "attainable_t12": att(w12), "curve": curve, "auc": sum(curve) / 10}
    for name, m in methods.items():
        if name != "v2":
            m["verdict"] = verdict(methods["v2"]["auc"] - m["auc"])
    v2 = methods["v2"]
    return {"parts": len(parts), "marks": total, "coverage_all": cov(), "coverage_t1": v2["coverage_t1"],
            "coverage_t12": v2["coverage_t12"], "verbatim_share": share("verbatim"),
            "reworded_share": share("reworded"), "new_numbers_share": share("new-numbers"),
            "type_share": share("type"), "topic_only_share": share("topic"), "miss_share": share("miss"),
            "attainable": {"tier1": v2["attainable_t1"], "tier12": v2["attainable_t12"], "all": att(),
                           "max": None if problem else best_of(by_q(everything=True), rule), "note": problem},
            "auc": v2["auc"], "methods": methods}


def baselines(train, ttype, universe):
    """The three simple orders of spec 7 as tie blocks, over the same types the ranking holds. stars and
    bank_order are strict orders; count ties types found in the same number of documents."""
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

    count = sorted(universe, key=lambda g: (-len(docs[g]), first.get(g, inf), g))
    return {"stars": [[g] for g in sorted(universe, key=lambda g: (band(g), first.get(g, inf), g))],
            "bank_order": [[g] for g in sorted(universe, key=lambda g: (g not in first_qb,
                                                                        first_qb.get(g, first.get(g, inf)), g))],
            "count": blocks(count, lambda g: len(docs[g]))}


def score_paper(rows, M, cfg, P, doc, ranking, title, ranking_info, history=()):
    pairs, links, adj = M
    priors, psrc = P
    paper = paper_rows(rows, doc)
    target = {"exam_kind": paper[0]["exam_kind"], "session": paper[0]["session"]}
    train = training(rows, target["session"], doc)
    ttype, hits = resolve(train, paper, links, adj)
    rk = {t["type"]: t for t in ranking}
    parts = []
    for p in paper:
        lvl, mid, g, leak = hits[p["id"]]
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
    metrics = {"all": evaluate(parts, rule, problem, orders, n1, n12), "in_portion": None}
    inp = [p for p in parts if p["portion"] != "out"]
    if len(inp) < len(parts) and sum(p["marks"] for p in inp):
        metrics["in_portion"] = evaluate(inp, rule, problem, orders, n1, n12)
    current = is_target(cfg, target)
    Y, used, cards = yields(train, target, priors, cfg["prior_strength"], links, adj, current, history)
    here = paper_yield(train, paper, target["exam_kind"], links, adj, current)
    for k in Y:
        n, h = here.get(k, (0, 0))
        Y[k].update({"this_paper_N": n, "this_paper_H": h, "this_paper_rate": h / n if n else None})
    by = defaultdict(list)
    for r in train:
        by[ttype[r["id"]]].append(r)
    bank_only = {g for g, rs in by.items()
                 if all(not r["session"] and r["source_type"] in ("qb", "model", "tutorial") for r in rs)}
    out_only = {g for g, rs in by.items() if all(r["portion"] == "out" for r in rs)}
    covered = [p for p in parts if p["level"] in COVERED]
    misses = []
    for p in parts:
        why = ("type not in ledger" if p["level"] == "miss" else "topic known, type new" if p["level"] == "topic"
               else ("type marked out of portion" if p["type"] in out_only else "type not in the ranking")
               if p["tier"] is None else "type in Tier 3" if p["tier"] == 3 else "")
        if why:
            misses.append(dict(p, reason=why))
    misses.sort(key=lambda p: -p["marks"])  # stable: paper order inside equal marks
    return {"title": title, "doc": doc, "exam_kind": target["exam_kind"], "session": target["session"],
            "ranking": dict(ranking_info, types=len(ranking), tier1=n1, tier12=n12),
            "training": {"rows": len(train), "documents": sorted({r["doc"] for r in train})},
            "choice": rule, "parts": parts, "metrics": metrics,
            "yields": {"earlier_papers": used, "scorecards": cards, "prior_strength": cfg["prior_strength"],
                       "priors": psrc,
                       "in_portion_only": current, "kinds": Y},
            "leaks": [{"id": p["id"], "q": p["q"], "part": p["part"], "matched": p["matched"]}
                      for p in parts if p["leak"]],
            "undated_only": {"marks": sum(p["marks"] for p in covered if p["type"] in bank_only),
                             "covered_marks": sum(p["marks"] for p in covered),
                             "parts": [p["id"] for p in covered if p["type"] in bank_only]},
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
              f"Ranking: {rk['file']} ({rk['types']} types; {rk['freeze']}).", "",
              "Hit levels: verbatim = same question and same numbers; reworded = same question and same answer, "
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
                   [[k, f"{v['prior']:.3f}", v["N"], v["H"], "n/a" if v["raw"] is None else f"{v['raw']:.3f}",
                     f"{v['smoothed']:.3f}", v["this_paper_N"], v["this_paper_H"],
                     "n/a" if v["this_paper_rate"] is None else f"{v['this_paper_rate']:.3f}"]
                    for k, v in y["kinds"].items()])
    lines += ["## Against simpler orders", "",
              f"Every order studies the same number of types: {rk['tier1']} (the size of Tier 1) and "
              f"{rk['tier12']} (Tier 1+2). Area under the curve = average coverage after studying the top 10%, "
              "20%, ... 100% of types (0 to 1, higher is better). v2 wins or loses only by more than 0.02. "
              "Tied types (equal v2 score, or for count the same number of documents) count as studied in random "
              "order, so a budget that cuts through a tie gets a fair share of each tied type.", ""]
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
        lines += [f"{num(u['marks'])} of the {num(u['covered_marks'])} covered marks rest only on undated bank, model "
                  f"or tutorial rows (exact or type hits). If those documents were written after the paper, coverage "
                  f"is overstated by up to {num(u['marks'])} marks.", ""]
    if rep["leaks"]:
        lines += ["These matched hits rely only on an undated bank, model or tutorial row. If that document was "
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
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def freeze(path):
    rec = {"file": os.path.basename(path), "sha256": sha256(path),
           "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    write_json(path + ".freeze.json", rec)
    return rec


def check_freeze(path):
    """'ok', 'absent' or 'mismatch' for FILE against FILE.freeze.json."""
    try:
        with open(path + ".freeze.json", encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        return "absent"
    except ValueError:
        return "mismatch"
    return "ok" if rec.get("sha256") == sha256(path) else "mismatch"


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
    qtypes, topics = defaultdict(set), defaultdict(set)
    for r in rows:
        if r["qtype"]:
            qtypes[item[r["id"]]].add(r["qtype"])
            if r["topic"]:
                topics[r["qtype"]].add(r["topic"])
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
        n = len({r["doc"] for r in train if r["source_type"] == "paper" and r["exam_kind"] == kd})
        lines += [f"Signals (fixed, fading, new) need at least 3 past {kd} papers; this ledger has {n}.", ""]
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
                   [[k, v["N"], v["H"], "n/a" if v["raw"] is None else f"{v['raw']:.3f}", f"{v['smoothed']:.3f}",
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
                            history=load_history(a.history, cfg["course"]))
    ranked, outs = rank_types(train, target, cfg, Y, links, use_portion=True)
    out = outdir(a.out)
    write_ranking(os.path.join(out, "ranking.csv"), ranked)
    write_md(os.path.join(out, "ranking.md"), ranking_md(cfg, target, ranked, outs, Y, used, cards, train, psrc,
                                                         note))
    cnt = Counter(t["tier"] for t in ranked)
    write_json(os.path.join(out, "profile.json"), {
        "course": cfg["course"], "target": target, "priors": psrc, "prior_strength": cfg["prior_strength"],
        "half_life_years": cfg["half_life_years"], "tier_shares": cfg["tier_shares"],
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
    print(verdict_lines(rep)[0].replace("**", ""))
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
    Y, _, _ = yields(train, target, priors, cfg["prior_strength"], M[1], M[2], current, history)
    ranked, _ = rank_types(train, target, cfg, Y, M[1], use_portion=current)
    out = outdir(a.out)
    path = os.path.join(out, "ranking.csv")
    write_ranking(path, ranked)
    rec = freeze(path)
    rep = score_paper(rows, M, cfg, P, a.holdout, read_ranking(path), "Backtest",
                      {"file": "ranking.csv", "sha256": rec["sha256"], "freeze": "frozen by this backtest; portion "
                       + ("labels applied, as this paper is the course target" if current else
                          "labels ignored, as they describe the current target, not this paper")}, history)
    write_report(out, "backtest", rep)


def cmd_score(a):
    rows, M = load(a.ledger)
    cfg = load_course(a.course)
    P = load_priors(a.priors)
    status = check_freeze(a.ranking)
    if status == "mismatch":
        fail(f"{a.ranking} does not match {a.ranking}.freeze.json: the ranking changed after it was frozen", 1)
    if status == "absent":
        print(f"warning: no {a.ranking}.freeze.json, so nothing proves this ranking was made before the exam")
    ranking = read_ranking(a.ranking)
    info = {"file": os.path.basename(a.ranking), "sha256": sha256(a.ranking),
            "freeze": "freeze file verified" if status == "ok" else "no freeze file"}
    rep = score_paper(rows, M, cfg, P, a.actual, ranking, "Scorecard", info, load_history(a.history, cfg["course"]))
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
    with open(os.path.join(out, "history.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")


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
        fmt = most_common(r["format"] for r in rs)
        n = len({item[r["id"]] for r in rs if r["source_type"] != "paper"})
        flags = (["no practice item outside papers"] if n == 0 else []) + \
                ([f"{fmt} type with {n} drill(s), want {a.min_drills}"] if fmt in DRILL_FORMATS and n < a.min_drills
                 else [])
        label = g + (" (uncertain portion)" if "in" not in portions else "")
        recs.append((label, fmt, ", ".join(sorted({r["doc"] for r in rs if r["source_type"] == "paper"})), n, flags))
    recs.sort(key=lambda x: (not x[4], x[0]))
    known = {r["topic"] for r in rows if r["source_type"] != "syllabus" and r["portion"] != "out" and r["topic"]}
    syl = [r for r in rows if r["source_type"] == "syllabus" and r["portion"] != "out"]
    lonely = [r for r in syl if r["topic"] and r["topic"] not in known]
    untagged = [r for r in syl if not r["topic"]]
    flagged = [x for x in recs if x[4]]
    lines = [f"**{len(flagged)} of {len(recs)} question types asked in past papers need more practice items; "
             f"{len(lonely)} of {len(syl)} in-portion syllabus lines have no question in any other source.**", "",
             "# Gaps", "",
             f"Checked {len(rows)} rows from {len({r['doc'] for r in rows})} documents. A drill type (numerical, "
             f"output, errors, program) needs at least {a.min_drills} practice items: one bank example is not "
             "enough when the paper can ask five at once."
             + (f" {skipped} paper question type(s) marked out of portion were not checked." if skipped else ""), "",
             "## (a) Question types from past papers", ""]
    lines += table(["Type", "Format", "Asked in", "Practice items outside papers", "Gap"],
                   [[g, fmt, papers, n, "; ".join(f) or "ok"] for g, fmt, papers, n, f in recs])
    lines += ["## (b) Syllabus topics with no question", ""]
    lines += (table(["Syllabus row", "Topic", "Text"], [[r["id"], r["topic"], short(r["text"])] for r in lonely])
              if lonely else ["None.", ""])
    if untagged:
        lines += [f"{len(untagged)} syllabus row(s) have no topic, so they could not be checked: "
                  + ", ".join(r["id"] for r in untagged) + ".", ""]
    out = outdir(a.out)
    write_md(os.path.join(out, "gaps.md"), lines)
    print(lines[0].replace("**", "") + f" Written to {os.path.join(out, 'gaps.md')}")


def cmd_mock(a):
    rows, (pairs, links, adj) = load(a.ledger)
    cfg = load_course(a.course)
    target = cfg["target"]
    ranking = read_ranking(a.ranking)
    papers = sorted({(r["session"], r["doc"]) for r in rows if r["source_type"] == "paper"
                     and r["exam_kind"] == target["exam_kind"] and r["session"] <= target["session"]})
    if not papers:
        fail(f"no {target['exam_kind']} paper on or before {target['session']} to copy the layout from", 1)
    latest = papers[-1][1]
    train = training(rows, target["session"])
    _, ttype = group(train, links)
    by = defaultdict(list)
    for r in train:
        by[ttype[r["id"]]].append(r)
    fmt = {g: most_common(r["format"] for r in rs) for g, rs in by.items()}
    unit = {g: most_common(r["unit"] for r in rs) for g, rs in by.items()}
    used, recs = set(), []
    for s in (r for r in rows if r["doc"] == latest):
        free = [t for t in ranking if t["type"] not in used]
        slot = [s["q"], s["part"], s["marks"], s["format"], s["co"], s["bloom"], s["unit"]]
        if not free:
            recs.append(slot + ["", "", "", "", "no unused type left in the ranking"])
            continue
        # Tier 1 and 2 first; inside that, format match, then unit match, then rank
        t = min(free, key=lambda t: (t["tier"] == 3, bool(s["format"]) and fmt.get(t["type"], "") != s["format"],
                                     bool(s["unit"]) and unit.get(t["type"], "") != s["unit"], t["rank"]))
        used.add(t["type"])
        ex = example(by[t["type"]]) if by[t["type"]] else {"id": "", "text": ""}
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
