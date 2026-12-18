"""Tests for cie-skill/scripts/cie.py (docs/v2-spec.md section 11).

The fixtures are invented courses (dragon care, basilisk studies). Every expected number below is worked out by
hand from the fixture rows; the comments show the arithmetic.
"""
import csv
import importlib.util
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "cie-skill" / "scripts" / "cie.py"
FIX = ROOT / "tests" / "fixtures"
_spec = importlib.util.spec_from_file_location("cie", SCRIPT)
cie = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cie)

W1 = 0.5 ** 0.5  # decay weight of a paper 1 year old with half-life 2 years
PRIORS = FIX / "priors.json"  # frozen spec values: editing the shipped priors must not move any expectation


def run(*args):
    args = [str(a) for a in args]
    if args and args[0] in ("rank", "backtest", "score") and "--priors" not in args:
        args += ["--priors", str(PRIORS)]
    try:
        return cie.main(args)
    except SystemExit as e:
        return e.code


def row(rid, text, **kw):
    r = {c: "" for c in cie.COLUMNS}
    r.update({"id": rid, "doc": "D", "source_type": "qb", "text": text, "_i": 0, "_marks": None})
    r.update(kw)
    cie.prep(r)
    return r


def write_rows(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def dragon(tmp_path_factory):
    """Dragon fixture copied into a folder whose path has spaces, plus a pre-exam ledger without CIE1-2026."""
    d = tmp_path_factory.mktemp("cie") / "dragon course data"
    shutil.copytree(FIX / "dragon", d)
    rows = read_csv(d / "ledger.csv")
    write_rows(d / "pre exam ledger.csv", [r for r in rows if r["doc"] != "CIE1-2026"])
    return d


@pytest.fixture(scope="module")
def bt2025(dragon):
    out = dragon / "backtest 2025"
    assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout", "CIE1-2025",
               "--out", out) == 0
    return out


@pytest.fixture(scope="module")
def ranked(dragon):
    out = dragon / "rank 2026"
    assert run("rank", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--out", out) == 0
    return out


# ---------------------------------------------------------------- normalisation and relations

def test_normalise_strips_latex_punctuation_and_command_words():
    # Formatting LaTeX (\mathrm, \left, \right) is stripped; semantic math/Greek (\lambda == λ) is preserved
    toks, masked, nums = cie.normalise(r"Explain, with a neat sketch, the $\lambda$ = 632.8 \mathrm{nm} line of a He-Ne "
                                       r"laser (2 marks).")
    assert toks == ["the", "lambda", "632.8", "nm", "line", "of", "a", "he", "ne", "laser", "2", "marks"]
    assert masked == ["the", "lambda", "#", "nm", "line", "of", "a", "he", "ne", "laser", "#", "marks"]
    assert nums == ["632.8", "2"]
    assert cie.normalise("the λ = 632.8 nm line of a He-Ne laser (2 marks).")[0] == toks
    assert cie.normalise("Define and explain   population inversion.")[0] == ["population", "inversion"]
    assert cie.normalise("Explain.")[0] == ["explain"]  # nothing but command words: keep them


def test_relation_verbatim_and_template():
    a = row("A", "A dragon of mass 500 kg glides at 20 m/s. Find its lift coefficient.")
    b = row("B", "a dragon of mass 500 KG glides at 20 m/s; find its lift coefficient")
    c = row("C", "A dragon of mass 650 kg glides at 25 m/s. Find its lift coefficient.")
    assert cie.relation(a, b)[:3] == ("verbatim", 100.0, 100.0)
    assert cie.relation(a, c)[0] == "template"


def test_relation_near_is_not_merged():
    a = row("A", "Describe the three layers of dragon scale armour and the role of each layer.")
    b = row("B", "Describe the three layers of dragon scale armour.")
    rel, sim, simm, why = cie.relation(a, b)
    assert (rel, simm, why) == ("near", 70.0, "similar wording")  # 2*7/(13+7) = 0.70
    pairs, links, _ = cie.match([a, b])
    item, _ = cie.group([a, b], links)
    assert item["A"] != item["B"]


def test_negation_demotes_to_near():
    base = "Explain in detail why the outer scales of an adult fire dragon are {} in the dry season."
    a, b = row("A", base.format("flammable")), row("B", base.format("inflammable"))
    assert cie.relation(a, b)[0] == "near" and "negation differs" in cie.relation(a, b)[3]
    c = row("C", "Which metals in a dragon hoard are magnetic? Give two examples of each kind found there.")
    d = row("D", "Which metals in a dragon hoard are not magnetic? Give two examples of each kind found there.")
    rel, sim, _, why = cie.relation(c, d)
    assert sim >= 90 and rel == "near" and why == "negation differs"
    e = row("E", "Differentiate between ferrous and non-ferrous metals found in a dragon hoard with examples.")
    f = row("F", "Differentiate between ferrous and ferrous metals found in a dragon hoard with examples.")
    assert cie.relation(e, f)[0] == "near"


def test_key_word_guard():
    base = "Explain the working of a 4 stroke internal combustion {} engine cycle."
    a, b = row("A", base.format("petrol")), row("B", base.format("diesel"))
    rel, sim, _, why = cie.relation(a, b)
    assert sim == pytest.approx(100 * 20 / 22, abs=1e-6)  # 11 tokens each, 10 shared: would be verbatim
    assert (rel, why) == ("near", "different key word")
    # extra words on one side only: the longer question still merges
    c = row("C", "Explain the construction and working of a 4 stroke petrol engine used in small dragon carts.")
    d = row("D", "Explain the construction and working of a 4 stroke petrol engine used in small dragon carts today.")
    assert cie.relation(c, d)[0] == "verbatim"
    # differing filler stopwords do not trigger the key-word guard
    e = row("E", "Find the work done by a dragon gliding from 2 km to 5 km at a constant altitude of 3 km.")
    f = row("F", "Find the work done in the dragon gliding from 2 km to 5 km at a constant altitude of 3 km.")
    assert cie.relation(e, f)[0] == "verbatim"
    # short non-stopword antonyms / acronyms (hot vs cold, VCR vs VAR) MUST trigger it
    g = row("G", "Find the work done by a hot gas expanding from 2 litres to 5 litres at a constant pressure of 3 atm.")
    h = row("H", "Find the work done by a cold gas expanding from 2 litres to 5 litres at a constant pressure of 3 atm.")
    assert cie.relation(g, h)[0] == "near" and "different key word" in cie.relation(g, h)[3]


def test_summary_rows_never_auto_merge():
    a = row("A", "Explain the working of the flame gland of a fire dragon.")
    b = row("B", "Explain the working of the flame gland of a fire dragon.", text_quality="summary")
    assert cie.relation(a, b)[0] == "near" and cie.relation(a, b)[3] == "summary text"


def test_unrelated_rows_have_no_relation():
    assert cie.relation(row("A", "Describe a basilisk lair."), row("B", "Explain smoke venting in caves."))[0] is None


def test_items_with_same_as_and_type_keys():
    rows = [row("Q2", "Explain the flame gland.", qtype="flame"),
            row("Q1", "Describe the dragon cave.", qtype=""),
            row("Q3", "Totally different wording about fire organs.", same_as="Q2", qtype="flame-b"),
            row("Q4", "Explain the flame gland!", qtype="flame-b"),
            row("Q5", "Name three metals in a hoard.")]
    pairs, links, _ = cie.match(rows)
    assert pairs["Q2", "Q3"][0] == "same_as" and pairs["Q2", "Q4"][0] == "verbatim"
    item, tkey = cie.group(rows, links)
    assert item["Q2"] == item["Q3"] == item["Q4"] == "Q2"  # item id = smallest id in the component
    assert tkey["Q2"] == "flame-b"  # flame x1, flame-b x2: the most common qtype wins
    assert tkey["Q1"] == "item:Q1" and tkey["Q5"] == "item:Q5"  # empty qtype: own type per item
    assert cie.most_common(["b", "a", "b", "a", ""]) == "a"  # ties broken alphabetically


# ---------------------------------------------------------------- tiers, attainable, training window

def test_tier_cutoffs_at_the_nearest_tie_block_edge():
    # blocks [0.5] [0.3] [0.1 0.1], edges at mass 0.5, 0.8, 1.0: 0.5 is exactly Tier 1; 0.8 is nearest to 0.85
    assert cie.tiers([0.5, 0.3, 0.1, 0.1], [0.5, 0.85]) == [1, 2, 3, 3]
    assert cie.tiers([0.25, 0.25, 0.25, 0.25], [0.5, 0.85]) == [1, 1, 1, 1]  # one block: never split
    # edges 0.3, 0.9, 1.0: target 0.5 -> 0.3 (0.2 away, 0.9 is 0.4 away); target 0.85 -> 0.9
    assert cie.tiers([0.3, 0.2, 0.2, 0.2, 0.1], [0.5, 0.85]) == [1, 2, 2, 2, 3]
    # edges 0.4 and 1.0 are both 0.3 from 0.7: the earlier edge wins, the tied block goes to Tier 2
    assert cie.tiers([0.4, 0.2, 0.2, 0.2], [0.7, 0.85]) == [1, 2, 2, 2]
    # target 0.1 is nearest to the empty prefix, but Tier 1 holds at least the first block
    assert cie.tiers([0.3, 0.3, 0.2, 0.2], [0.1, 0.85]) == [1, 1, 2, 2]
    assert cie.tiers([], [0.5, 0.85]) == []


def test_weights_split_a_cut_tie_block():
    bl = [["a", "b"], ["c"], ["d", "e", "f", "g"]]
    assert cie.weights(bl, 1) == {"a": 0.5, "b": 0.5, "c": 0, "d": 0, "e": 0, "f": 0, "g": 0}
    assert cie.weights(bl, 6) == {"a": 1, "b": 1, "c": 1, "d": 0.75, "e": 0.75, "f": 0.75, "g": 0.75}
    assert cie.blocks(["x", "y", "z"], {"x": 2, "y": 2, "z": 1}.get) == [["x", "y"], ["z"]]


def _part(q, marks, level, typ):
    return {"q": q, "marks": marks, "level": level, "type": typ}


def test_attainable_compulsory_plus_best_of():
    parts = [_part("1", 10, "verbatim", "a"), _part("1", 5, "miss", "x"), _part("2", 5, "type", "b"),
             _part("2", 10, "topic", "y"), _part("3", 12, "reworded", "c"), _part("3", 3, "miss", "z")]
    rule = [{"compulsory": ["1"], "choose": 1, "from": ["2", "3"]}]
    m = cie.evaluate(parts, rule, cie.rule_problem(rule, {"1", "2", "3"}), {"v2": [["a"], ["b"], ["c"]]}, 1, 2)
    assert m["attainable"] == {"tier1": 10, "tier12": 15, "all": 22, "max": 30, "note": ""}
    # Q1 10 + best of Q2 (5) / Q3 (12) = 22, out of 15 + 15. Tier 1 = {a}: 10 + 0. Tier 1+2 = {a, b}: 10 + 5.
    any2 = [{"compulsory": [], "choose": 2, "from": ["1", "2", "3"]}]
    m = cie.evaluate(parts, any2, "", {"v2": [["a"], ["b"], ["c"]]}, 1, 2)
    assert (m["attainable"]["all"], m["attainable"]["max"]) == (22, 30)  # 12 + 10 of 15 + 15
    assert "set papers.<doc>.choice" in cie.rule_problem(any2, {"1", "2", "3", "4"})
    m = cie.evaluate(parts, any2, "mismatch", {"v2": []}, 0, 0)
    assert m["attainable"]["all"] is None and m["attainable"]["max"] is None


def test_choice_rule_with_one_group_per_unit(tmp_path):
    course = {"course": "X", "target": {"exam_kind": "SEE", "session": "2026-01"},
              "papers": {"SEE-2026": {"choice": [{"choose": 1, "from": [1, 2]}, {"choose": 1, "from": [3, 4]}]}}}
    (tmp_path / "c.json").write_text(json.dumps(course), encoding="utf-8")
    rules = cie.load_course(tmp_path / "c.json")["papers"]["SEE-2026"]["choice"]
    assert cie.rule_text(rules) == "best 1 of Q1, Q2; best 1 of Q3, Q4"
    assert cie.rule_text(cie.choice_rule({"compulsory": ["1"], "choose": 1, "from": ["2", "3"]})) == \
        "Q1 compulsory + best 1 of Q2, Q3"
    parts = [_part("1", 12, "verbatim", "a"), _part("1", 8, "miss", "x"), _part("2", 18, "type", "b"),
             _part("2", 2, "miss", "y"), _part("3", 5, "new-numbers", "c"), _part("3", 15, "miss", "z"),
             _part("4", 20, "miss", "w")]
    qs = {"1", "2", "3", "4"}
    m = cie.evaluate(parts, rules, cie.rule_problem(rules, qs), {"v2": [["a"], ["b"], ["c"]]}, 1, 2)
    # unit 1: best of Q1 (12) / Q2 (18) = 18; unit 2: best of Q3 (5) / Q4 (0) = 5. Max 20 + 20.
    assert (m["attainable"]["all"], m["attainable"]["max"]) == (23, 40)
    assert m["attainable"]["tier1"] == 12  # only type a studied: unit 1 gives 12, unit 2 gives 0
    assert cie.rule_problem(rules + [{"compulsory": ["4"], "choose": 0, "from": []}], qs) == \
        "a question is named twice in the choice rule"
    assert "set papers.<doc>.choice" in cie.rule_problem(rules[:1], qs)


def test_training_window_excludes_holdout_same_session_papers_and_later_rows():
    rows = [row("A", "x", doc="QB"), row("B", "y", doc="P1", source_type="paper", session="2025-12"),
            row("C", "z", doc="P2", source_type="paper", session="2025-12"),
            row("D", "w", doc="ASG", source_type="assignment", session="2025-12"),
            row("E", "v", doc="P0", source_type="paper", session="2025-10"),
            row("F", "u", doc="ASG2", source_type="assignment", session="2026-01")]
    # P1 sat in the same session as the held-out P2: never evidence. This term's assignment (D) stays.
    assert [r["id"] for r in cie.training(rows, "2025-12", "P2")] == ["A", "D", "E"]


def test_curve_auc_and_verdict_margin():
    assert cie.verdict(0.0201) == "wins" and cie.verdict(0.02) == "ties" and cie.verdict(-0.0201) == "loses"
    assert cie.verdict(0.62 - 0.60) == "ties"  # 0.020000000000000018 must not count as a win


# ---------------------------------------------------------------- validate

GOOD = [{"id": "P-1", "doc": "P", "source_type": "paper", "exam_kind": "CIE1", "session": "2025-10", "q": "1",
         "part": "a", "marks": "5", "qtype": "t1", "topic": "x", "format": "theory", "portion": "in",
         "same_as": "", "text": "Explain alpha."},
        {"id": "Q-1", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "", "q": "", "part": "",
         "marks": "", "qtype": "t1", "topic": "x", "format": "", "portion": "", "same_as": "P-1",
         "text": "Explain alpha again."}]


def _bad(field, value, i=0):
    rows = [dict(r) for r in GOOD]
    rows[i][field] = value
    return rows


@pytest.mark.parametrize("rows, message", [
    ([{k: v for k, v in r.items() if k != "text"} for r in GOOD], "missing required column 'text'"),
    (_bad("doc", ""), "empty 'doc'"),
    (_bad("id", "P-1", 1), "duplicate id"),
    (_bad("source_type", "book"), "unknown source_type 'book'"),
    (_bad("format", "essay"), "unknown format 'essay'"),
    (_bad("portion", "maybe"), "unknown portion 'maybe'"),
    (_bad("marks", "five"), "marks 'five' is not a number"),
    (_bad("exam_kind", ""), "paper row without 'exam_kind'"),
    (_bad("session", ""), "paper row without 'session'"),
    (_bad("q", ""), "paper row without 'q'"),
    (_bad("marks", ""), "paper row without 'marks'"),
    (_bad("session", "2025-13"), "session '2025-13' is not YYYY-MM"),
    (_bad("session", "Oct 2025"), "session 'Oct 2025' is not YYYY-MM"),
    (_bad("same_as", "NOPE", 1), "same_as 'NOPE' is not an id"),
])
def test_validate_failures(tmp_path, capsys, rows, message):
    write_rows(tmp_path / "ledger.csv", rows)
    assert run("validate", tmp_path / "ledger.csv") == 1
    assert message in capsys.readouterr().out
    # every other command refuses an invalid ledger too
    assert run("match", tmp_path / "ledger.csv", "--out", tmp_path / "o") == 1


def test_validate_ok_and_warnings(tmp_path, capsys):
    write_rows(tmp_path / "ok.csv", GOOD)
    assert run("validate", tmp_path / "ok.csv") == 0
    assert "0 warning(s)" in capsys.readouterr().out
    rows = [dict(GOOD[0]), dict(GOOD[1], same_as="P-1", qtype="t2"), dict(GOOD[1], id="Q-2", same_as="",
            qtype="t2", topic="other"), dict(GOOD[1], id="Q-3", same_as="", qtype="", text="Unrelated words here.")]
    write_rows(tmp_path / "warn.csv", rows)
    assert run("validate", tmp_path / "warn.csv") == 0
    out = capsys.readouterr().out
    assert "3 warning(s)" in out
    assert "1 row(s) have no qtype" in out
    assert "item P-1 merges rows with different qtypes (t1, t2)" in out
    assert "qtype t2 is used with 2 topics (other, x)" in out


def test_usage_errors_exit_2(tmp_path, dragon):
    assert run("validate", tmp_path / "missing.csv") == 2
    assert run("rank", dragon / "ledger.csv", "--out", tmp_path) == 2  # --course missing
    assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout", "QB",
               "--out", tmp_path) == 2  # not a paper


# ---------------------------------------------------------------- freeze

def test_freeze_and_verify(tmp_path):
    f = tmp_path / "ranking.csv"
    f.write_text("rank,type\n1,a\n", encoding="utf-8")
    assert run("freeze", "--verify", f) == 1  # no freeze file yet
    assert run("freeze", f) == 0
    rec = read_json(tmp_path / "ranking.csv.freeze.json")
    assert rec["file"] == "ranking.csv" and len(rec["sha256"]) == 64 and rec["utc"].endswith("Z")
    assert run("freeze", "--verify", f) == 0
    f.write_text("rank,type\n1,b\n", encoding="utf-8")
    assert run("freeze", "--verify", f) == 1


# ---------------------------------------------------------------- end to end: dragon fixture, backtest of CIE1-2025

def test_backtest_hit_levels(bt2025):
    rep = read_json(bt2025 / "backtest.json")
    got = [(p["q"], p["part"], p["level"], p["matched"], p["type"], p["tier"]) for p in rep["parts"]]
    assert got == [
        ("1", "a", "new-numbers", "CIE1-2024-1b", "wing-lift-numerical", 1),     # template of TUT-1 and 2024-1b
        ("1", "b", "verbatim", "QB-06", "flame-colour-differentiate", 3),        # verbatim QB-06
        ("2", "a", "type", "CIE1-2024-2a", "scale-armour-layers", 1),            # min(id) of type (CSV-order invariant)
        ("2", "b", "new-numbers", "CIE1-2024-3b", "roar-decibel-numerical", 1),  # template of TUT-3 and 2024-3b
        ("3", "a", "topic", "CIE1-2024-1a", "flame-temperature-numerical", None),# min(id) of topic 'flame'
        ("3", "b", "miss", "", "tail-balance-theory", None)]


def test_backtest_excludes_future_rows(bt2025):
    rep = read_json(bt2025 / "backtest.json")
    assert rep["training"]["documents"] == ["CIE1-2024", "QB", "TUT1"]  # ASG1 (2026-09) and CIE1-2026 left out
    ranking = read_csv(bt2025 / "ranking.csv")
    assert not any("ASG1" in r["evidence"] or "CIE1-2026" in r["evidence"] for r in ranking)
    assert "egg-shell-strength-theory" not in {r["type"] for r in ranking}  # only the 2026 assignment has it
    assert all(r["portion_flag"] == "" for r in ranking)  # portion is ignored when ranking a backtest


def test_backtest_yields_walk_forward(bt2025):
    y = read_json(bt2025 / "backtest.json")["yields"]
    assert y["earlier_papers"] == ["CIE1-2024"]
    k = y["kinds"]
    # CIE1-2024 scored against QB + TUT1 only. QB touches 6 types, 2024 asked 2 of them (flame-gland, scale-armour).
    assert (k["qb"]["N"], k["qb"]["H"]) == (6, 2)
    assert k["qb"]["smoothed"] == pytest.approx((2 + 4 * 0.10) / (6 + 4))  # 0.24
    # TUT1 touches 3 types, 2024 asked 2 (wing-lift, roar-decibel).
    assert (k["tutorial"]["N"], k["tutorial"]["H"]) == (3, 2)
    assert k["tutorial"]["smoothed"] == pytest.approx((2 + 4 * 0.15) / (3 + 4))  # 0.3714
    # No CIE1 paper before 2024: past_same stays at its prior.
    assert (k["past_same"]["N"], k["past_same"]["smoothed"], k["past_same"]["raw"]) == (0, 0.45, None)
    # On CIE1-2025 itself: 2024 touched 6 types, 2025 asked 3 of them (wing-lift, scale-armour, roar-decibel).
    assert (k["past_same"]["this_paper_N"], k["past_same"]["this_paper_H"]) == (6, 3)


def test_backtest_scores_and_tiers(bt2025):
    ranking = read_csv(bt2025 / "ranking.csv")
    ps = 0.45 * W1                                  # past_same factor for CIE1-2024, one year before 2025-10
    tut, qb = 2.6 / 7, 0.24
    num_ = 1 - (1 - ps) * (1 - tut)                 # 0.5714: 2024 paper + tutorial
    theo = 1 - (1 - ps) * (1 - qb)                  # 0.4818: 2024 paper + bank
    # Inside a tie: more documents first, then earliest ledger row. wing-lift (TUT-1, row 6) before roar (TUT-3,
    # row 8); scale-colour (2024-2b) before dragon-sleep (2024-3a); the 0.24 block in QB order 03, 04, 05, 06.
    # Block edges at mass 1.1429 (2 types), 2.1065 (4), 2.4780 (5), 3.1144 (7), 4.0744 (11). Tier 1 target
    # 0.5 x 4.0744 = 2.0372 -> edge 4. Tier 2 target 3.4632 -> edge 7 (0.349 away; edge 11 is 0.611 away).
    expected = [
        ("wing-lift-numerical", 1, num_), ("roar-decibel-numerical", 1, num_),
        ("flame-gland-working", 1, theo), ("scale-armour-layers", 1, theo),
        ("egg-incubation-numerical", 2, tut), ("scale-colour-camouflage", 2, ps),
        ("dragon-sleep-cycle", 2, ps), ("hoard-assay-method", 3, qb),
        ("wing-bone-structure", 3, qb), ("cave-ventilation", 3, qb),
        ("flame-colour-differentiate", 3, qb)]
    assert [(r["type"], int(r["tier"])) for r in ranking] == [(t, tier) for t, tier, _ in expected]
    assert [float(r["score"]) for r in ranking] == pytest.approx([p for _, _, p in expected], abs=5e-5)
    assert ranking[0]["evidence"] == "past_same: CIE1-2024 (w 0.71); tutorial: TUT1"


def test_backtest_metrics_and_baselines(bt2025):
    m = read_json(bt2025 / "backtest.json")["metrics"]["all"]
    assert (m["parts"], m["marks"]) == (6, 45)
    assert m["coverage_all"] == pytest.approx(30 / 45)      # 1a 10 + 1b 5 + 2a 10 + 2b 5
    assert m["coverage_t1"] == pytest.approx(25 / 45)
    assert m["coverage_t12"] == pytest.approx(25 / 45)      # 1b (flame-colour) sits in the Tier 3 block
    assert (m["verbatim_share"], m["reworded_share"], m["new_numbers_share"], m["type_share"]) == \
        pytest.approx((5 / 45, 0.0, 15 / 45, 10 / 45))
    assert (m["topic_only_share"], m["miss_share"]) == pytest.approx((10 / 45, 5 / 45))
    assert m["attainable"] == {"tier1": 25, "tier12": 25, "all": 30, "max": 30, "note": ""}  # best 2 of 3 x 15
    meth = m["methods"]
    # 11 types; curve budgets ceil(11 i / 10) = 2,3,4,5,6,7,8,9,10,11. Asked types and marks:
    # wing-lift 10, roar 5, scale-armour 10, flame-colour 5.
    # v2 blocks [wing-lift roar] [flame-gland scale-armour] [egg] [scale-colour dragon-sleep] [4 x 0.24, flame-colour
    # last]. Budget 3 cuts block 2 in half: scale-armour counts 0.5 x 10. Budgets 8..10 take 1..3 of the 4-block.
    assert [c * 45 for c in meth["v2"]["curve"]] == pytest.approx([15, 20, 25, 25, 25, 25, 26.25, 27.5, 28.75, 30])
    assert meth["v2"]["auc"] == pytest.approx(247.5 / 450)
    # stars tie-blocked by band: band 0 [6 paper types, 25 marks], band 1 [5 qb/tut types, 5 marks]:
    # budgets 2..6 give 25*(2+3+4+5+6)/6 = 250/3; budgets 7..11 give 25*5 + 5*(1+2+3+4+5)/5 = 140 -> 670/3.
    assert meth["stars"]["auc"] == pytest.approx(670 / 3 / 450)
    # bank_order: 6 qb types in strict order (10,10,10,10,15), then 5 non-qb types tied (15 marks): 55 + 120 = 175.
    assert meth["bank_order"]["auc"] == pytest.approx(175 / 450)
    # count blocks: 2 documents [flame-gland scale-armour wing-lift roar] (25 marks), 1 document [7 types incl.
    # flame-colour] (5 marks): 12.5, 18.75, 25, then 25 + 5 x 1/7 ... 6/7, then 30.
    assert meth["count"]["auc"] == pytest.approx((12.5 + 18.75 + 25 + 25 * 6 + 5 * 21 / 7 + 30) / 450)  # 251.25
    assert [meth[k]["verdict"] for k in ("stars", "bank_order", "count")] == ["wins", "wins", "ties"]
    # same budgets (4 and 7 types) for every order; count's Tier 1+2 budget cuts its 7-type block after 3
    assert meth["bank_order"]["coverage_t1"] == pytest.approx(10 / 45)
    assert meth["count"]["coverage_t12"] == pytest.approx((25 + 5 * 3 / 7) / 45)
    assert meth["count"]["attainable_t12"] == pytest.approx(15 + 10 + 5 * 3 / 7)  # Q2 15, Q1 10 + 3/7 of 1b
    assert meth["stars"]["attainable_t12"] == pytest.approx(26.0)  # band 0 (25) + 1/5 of band 1's 5M flame-colour


def test_backtest_in_portion_leaks_and_misses(bt2025):
    rep = read_json(bt2025 / "backtest.json")
    ip = rep["metrics"]["in_portion"]                      # 3b (5 marks) is portion=out
    assert (ip["parts"], ip["marks"], ip["coverage_all"]) == (5, 40, pytest.approx(30 / 40))
    assert ip["methods"]["v2"]["auc"] == pytest.approx(247.5 / 400)
    assert rep["leaks"] == [{"id": "CIE1-2025-1b", "q": "1", "part": "b", "matched": "QB-06"}]
    # flame-colour (5 marks) rests only on undated QB-06; the other covered types also have a dated 2024 paper row
    assert rep["undated_only"] == {"marks": 5, "covered_marks": 30, "parts": ["CIE1-2025-1b"]}
    assert "5 of the 30 covered marks rest only on undated training rows" in (bt2025 / "backtest.md").read_text(encoding="utf-8")
    assert [(p["id"], p["reason"]) for p in rep["misses"]] == [
        ("CIE1-2025-3a", "topic known, type new"), ("CIE1-2025-1b", "type in Tier 3"),
        ("CIE1-2025-3b", "type not in ledger")]


def test_backtest_report_reads(bt2025):
    md = (bt2025 / "backtest.md").read_text(encoding="utf-8")
    first = md.splitlines()[0]
    assert first.startswith("**Verdict (backtest of CIE1-2025: 1 held-out paper, 6 parts, 45 marks):**")
    assert "Tier 1 (4 types) covered 56%, Tier 1+2 (7 types) 56%" in first
    assert "Tier 1 25/30, Tier 1+2 25/30, everything 30/30" in first
    assert "beats stars (0.496), beats bank_order (0.389), ties with count (0.558)" in first
    assert "count as studied in random order" in md
    for heading in ("## Part by part", "## How each source did", "## Against simpler orders", "## Possible leaks",
                    "## In-portion view", "## Biggest misses"):
        assert heading in md
    assert "\N{EM DASH}" not in md
    assert (bt2025 / "ranking.csv.freeze.json").exists()
    assert run("freeze", "--verify", bt2025 / "ranking.csv") == 0


def test_priors_option_on_backtest_and_score(dragon, ranked, tmp_path):
    data = read_json(PRIORS)
    data["yields"]["qb"] = {"pi0": 0.2, "basis": "test"}
    pri = tmp_path / "my priors.json"
    pri.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "bt"
    assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout", "CIE1-2025",
               "--out", out, "--priors", pri) == 0
    y = read_json(out / "backtest.json")["yields"]
    assert y["priors"] == str(pri)
    assert y["kinds"]["qb"]["smoothed"] == pytest.approx((2 + 4 * 0.2) / (6 + 4))  # 0.28 instead of 0.24
    assert y["kinds"]["tutorial"]["prior"] == 0.15
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", ranked / "ranking.csv", "--out", tmp_path / "sc", "--priors", pri) == 0
    assert read_json(tmp_path / "sc" / "scorecard.json")["yields"]["kinds"]["qb"]["prior"] == 0.2


def test_default_priors_lookup_finds_the_shipped_file():
    priors, src = cie.load_priors()
    assert src == "references/priors.json"
    assert set(priors) == set(cie.KINDS) and all(0 <= v["pi0"] <= 1 for v in priors.values())


def test_yields_count_in_portion_types_only_when_portion_applies():
    rows = [row("QB-X", "Explain the working of the flame gland of a fire dragon.", qtype="x"),
            row("QB-Y", "Describe the moulting cycle of a young basilisk in winter.", qtype="y", portion="out"),
            row("QB-Z", "List the foods that a captive basilisk will accept.", qtype="z")]
    paper = dict(doc="P1", source_type="paper", exam_kind="CIE1", session="2024-10", q="1", marks="5")
    rows += [row("P1-a", "Explain the working of the flame gland of a fire dragon.", qtype="x", **paper),
             row("P1-b", "Describe the moulting cycle of a young basilisk in winter.", qtype="y", **paper)]
    _, links, adj = cie.match(rows)
    priors = cie.load_priors(str(PRIORS))[0]
    target = {"exam_kind": "CIE1", "session": "2025-10"}
    # P1 asked x (in portion) and y (out of portion). The bank touches x, y, z.
    every, _, _ = cie.yields(rows, target, priors, 4, links, adj)
    assert (every["qb"]["N"], every["qb"]["H"]) == (3, 2)
    assert every["qb"]["smoothed"] == pytest.approx((2 + 4 * 0.10) / (3 + 4))   # 0.343
    inp, _, _ = cie.yields(rows, target, priors, 4, links, adj, in_portion=True)
    assert (inp["qb"]["N"], inp["qb"]["H"]) == (2, 1)                          # y left out of both
    assert inp["qb"]["smoothed"] == pytest.approx((1 + 4 * 0.10) / (2 + 4))     # 0.233


def test_history_adds_earlier_scorecards(dragon, ranked, tmp_path, capsys):
    course = read_json(dragon / "course.json")["course"]
    lines = [
        {"course": course, "doc": "CIE2-2025", "session": "2025-11", "yields_this_paper": {"assignment": [4, 3]}},
        {"course": course, "doc": "CIE1-2026", "session": "2026-10", "yields_this_paper": {"qb": [10, 10]}},
        {"course": course, "doc": "CIE1-2025", "session": "2025-10", "yields_this_paper": {"qb": [5, 5]}},
        {"course": "OTHER", "doc": "CIE2-2024", "session": "2024-11", "yields_this_paper": {"tutorial": [9, 9]}},
        {"doc": "SEE-2025", "session": "2026-01", "yields_this_paper": {"past_other": [3, 1]}},
        {"doc": "SEE-2025", "session": "2026-01", "yields_this_paper": {"past_other": [5, 2]}}]
    hist = tmp_path / "history.jsonl"
    hist.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    out = tmp_path / "rank"
    assert run("rank", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--out", out,
               "--history", hist) == 0
    prof = read_json(out / "profile.json")
    # used: CIE2-2025, and SEE-2025's last line (no course field: an old line). Ignored: CIE1-2026 (not before
    # 2026-10), CIE1-2025 (the walk-forward already scores it), CIE2-2024 (another course).
    assert prof["scorecards_used"] == ["CIE2-2025", "SEE-2025"]
    Y = prof["yields"]
    assert (Y["assignment"]["N"], Y["assignment"]["H"]) == (4, 3)
    assert Y["assignment"]["smoothed"] == pytest.approx((3 + 4 * 0.45) / (4 + 4))   # 0.45 -> 0.60
    assert (Y["past_other"]["N"], Y["past_other"]["H"]) == (5, 2)                   # last SEE-2025 line only
    assert Y["past_other"]["smoothed"] == pytest.approx((2 + 4 * 0.15) / (5 + 4))  # 0.289
    assert (Y["qb"]["N"], Y["qb"]["H"], Y["tutorial"]["N"]) == (12, 4, 6)           # unchanged by ignored lines
    hoard = {r["type"]: r for r in read_csv(out / "ranking.csv")}["hoard-assay-method"]
    assert float(hoard["score"]) == pytest.approx(1 - (1 - 0.6) * (1 - 0.275))     # 0.71, was 0.60125
    md = (out / "ranking.md").read_text(encoding="utf-8")
    assert "Plus 2 earlier scorecard(s) from history: CIE2-2025, SEE-2025" in md
    # backtest of the course target with the same history ranks the same way and reports the scorecards
    assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout", "CIE1-2026",
               "--out", tmp_path / "bt", "--history", hist) == 0
    assert (tmp_path / "bt" / "ranking.csv").read_bytes() == (out / "ranking.csv").read_bytes()
    assert read_json(tmp_path / "bt" / "backtest.json")["yields"]["scorecards"] == ["CIE2-2025", "SEE-2025"]
    # a malformed line is a validation failure naming its line; a missing file is a usage error
    hist.write_text(json.dumps(lines[0]) + "\n" + '{"doc": "X"}\n', encoding="utf-8")
    assert run("rank", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--out", out,
               "--history", hist) == 1
    assert "line 2: not a scorecard line" in capsys.readouterr().err
    assert run("rank", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--out", out,
               "--history", tmp_path / "missing.jsonl") == 2


def test_baseline_win_is_the_first_line(tmp_path):
    out = tmp_path / "basilisk out"
    assert run("backtest", FIX / "basilisk" / "ledger.csv", "--course", FIX / "basilisk" / "course.json",
               "--holdout", "CIE1-2025", "--out", out) == 0
    rep = read_json(out / "backtest.json")
    meth = rep["metrics"]["all"]["methods"]
    # Old paper asked none of the bank, so qb = 0.4 / 8 = 0.05 and the 3 old-paper types (0.318) lead v2.
    # The held-out paper asked 2 bank types (10 marks each) of 30 marks; 7 types, budgets 1,2,3,3,4,5,5,6,7,7.
    assert rep["yields"]["kinds"]["qb"]["smoothed"] == pytest.approx(0.05)
    # v2 blocks [3 old-paper types] [4 bank types, 20 marks]: 0,0,0,0, then 1/4, 2/4, 2/4, 3/4, 4/4, 4/4 of 20
    assert meth["v2"]["auc"] == pytest.approx(80 / 300)
    # count: every type is in exactly 1 document, one block of 7, so each budget n covers n/7 of the 20 marks
    assert meth["count"]["auc"] == pytest.approx(20 * (1 + 2 + 3 + 3 + 4 + 5 + 5 + 6 + 7 + 7) / 7 / 300)
    # stars tie-blocked by band has the exact same [3 paper] [4 bank] blocks as v2 (no ledger-order luck)
    assert meth["stars"]["auc"] == pytest.approx(80 / 300)
    assert (rep["ranking"]["tier1"], rep["ranking"]["tier12"]) == (3, 3)  # edges 0.955 and 1.155: Tier 2 empty
    assert meth["count"]["verdict"] == "loses" and meth["stars"]["verdict"] == "ties"
    assert rep["undated_only"]["marks"] == 20  # both covered types exist only in the undated bank
    first = (out / "backtest.md").read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("**A simpler order beat the v2 ranking on this paper: count (area 0.410) "
                            "vs v2 (area 0.267).")
    assert "Study in the count order" in first


# ---------------------------------------------------------------- end to end: rank for 2026, then score the real 2026 paper

def test_rank_yields_scores_and_tiers(ranked):
    prof = read_json(ranked / "profile.json")
    Y = prof["yields"]
    assert prof["papers_used"] == ["CIE1-2024", "CIE1-2025"]
    # 2024 vs QB+TUT1: qb 6/2, tutorial 3/2. 2025 vs QB+TUT1+2024: qb 6/2, tutorial 3/2, past_same 6/3.
    assert (Y["qb"]["N"], Y["qb"]["H"], Y["qb"]["smoothed"]) == (12, 4, pytest.approx(4.4 / 16))
    assert (Y["tutorial"]["N"], Y["tutorial"]["H"], Y["tutorial"]["smoothed"]) == (6, 4, pytest.approx(0.46))
    assert (Y["past_same"]["N"], Y["past_same"]["H"], Y["past_same"]["smoothed"]) == (6, 3, pytest.approx(0.48))
    assert Y["assignment"]["smoothed"] == 0.45 and Y["assignment"]["raw"] is None
    p25, p24 = 0.48 * W1, 0.48 * 0.5      # CIE1-2025 is 1 year old, CIE1-2024 is 2 years old
    expected = [
        ("wing-lift-numerical", 1 - (1 - p24) * (1 - p25) * (1 - 0.46), 1),     # tie: TUT-1 is ledger row 6
        ("roar-decibel-numerical", 1 - (1 - p24) * (1 - p25) * (1 - 0.46), 1),  # TUT-3 is row 8
        ("flame-temperature-numerical", 1 - (1 - p25) * (1 - 0.45), 1),
        ("scale-armour-layers", 1 - (1 - p24) * (1 - p25) * (1 - 0.275), 1),
        ("hoard-assay-method", 1 - (1 - 0.45) * (1 - 0.275), 1),
        ("flame-colour-differentiate", 1 - (1 - p25) * (1 - 0.275), 2),
        ("egg-incubation-numerical", 0.46, 2),
        ("egg-shell-strength-theory", 0.45, 2),
        ("flame-gland-working", 1 - (1 - p24) * (1 - 0.275), 2),
        ("cave-ventilation", 0.275, 3),
        ("scale-colour-camouflage", p24, 3),                                    # 2024-2b before 2024-3a
        ("dragon-sleep-cycle", p24, 3),
        ("wing-bone-structure", 0.275 * 0.5, 3)]                                # uncertain portion: x0.50
    # total 6.1043. Tier 1 target 3.0522: edge after 5 types (3.3317, 0.280 away) beats edge 4 (2.7305, 0.322).
    # Tier 2 target 5.1887: edge after 9 types (5.2118, 0.023 away) beats edge 10 (5.4868, 0.298).
    total = sum(p for _, p, _ in expected)
    assert total == pytest.approx(6.1043, abs=1e-4)
    ranking = read_csv(ranked / "ranking.csv")
    assert [(r["type"], int(r["tier"])) for r in ranking] == [(t, tier) for t, _, tier in expected]
    assert [float(r["score"]) for r in ranking] == pytest.approx([p for _, p, _ in expected], abs=5e-5)
    by = {r["type"]: r for r in ranking}
    assert by["scale-armour-layers"]["evidence"] == \
        "past_same: CIE1-2024 (w 0.50); past_same: CIE1-2025 (w 0.71); qb: QB"
    assert by["hoard-assay-method"]["evidence"] == "assignment: ASG1; qb: QB"
    assert by["wing-bone-structure"]["portion_flag"] == "uncertain"
    assert by["roar-decibel-numerical"]["signal"] == "insufficient data"  # only 2 CIE1 papers
    assert prof["excluded_out_of_portion"] == ["tail-balance-theory"]
    md = (ranked / "ranking.md").read_text(encoding="utf-8")
    assert md.startswith("**Study order for CIE1 2026-10")
    assert "## Out of portion (not ranked)" in md and "tail-balance-theory" in md


def test_rank_leaves_out_the_target_session_paper(dragon, ranked, tmp_path, capsys):
    assert run("rank", dragon / "ledger.csv", "--course", dragon / "course.json", "--out", tmp_path) == 0
    assert "note: left out CIE1-2026" in capsys.readouterr().out
    # with CIE1-2026 in the ledger, the ranking is byte for byte the one made before the exam
    assert (tmp_path / "ranking.csv").read_bytes() == (ranked / "ranking.csv").read_bytes()
    assert read_json(tmp_path / "profile.json")["left_out_same_session"] == ["CIE1-2026"]
    assert "Note: left out CIE1-2026" in (tmp_path / "ranking.md").read_text(encoding="utf-8")


def test_score_real_paper(dragon, ranked, tmp_path):
    shutil.copy(ranked / "ranking.csv", tmp_path / "ranking.csv")
    assert run("freeze", tmp_path / "ranking.csv") == 0
    out = tmp_path / "score out"
    args = ["score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
            "--ranking", tmp_path / "ranking.csv", "--out", out]
    assert run(*args) == 0
    rep = read_json(out / "scorecard.json")
    assert [(p["id"], p["level"], p["matched"], p["tier"]) for p in rep["parts"]] == [
        ("CIE1-2026-1a", "verbatim", "ASG1-1", 1), ("CIE1-2026-1b", "new-numbers", "ASG1-2", 1),
        ("CIE1-2026-2a", "type", "ASG1-3", 2), ("CIE1-2026-2b", "new-numbers", "CIE1-2024-1b", 1),
        ("CIE1-2026-3a", "verbatim", "QB-04", 3), ("CIE1-2026-3b", "topic", "ASG1-1", None)]
    m = rep["metrics"]["all"]
    assert (m["coverage_all"], m["coverage_t1"], m["coverage_t12"]) == \
        pytest.approx((40 / 45, 20 / 45, 30 / 45))
    assert m["attainable"] == {"tier1": 20, "tier12": 30, "all": 30, "max": 30, "note": ""}
    meth = m["methods"]  # 13 types, budgets 2,3,4,6,7,8,10,11,12,13
    # v2: wing-bone (uncertain, 10M) is now rank #13 -> 5, 10, 10, 20, 20, 30, 30, 30, 30, 40 = 225.
    assert meth["v2"]["auc"] == pytest.approx(225 / 450)
    # stars tie-blocked: band 0 (10 types, 30M) -> (2+3+4+6+7+8+10)/10*30 = 120; band 1 (3 types, 10M) -> 110 -> 230.
    assert meth["stars"]["auc"] == pytest.approx(230 / 450)
    # bank_order: 6 qb strict (0,10,20,20) + 7 non-qb tied (20M) at budgets 7,8,10,11,12,13 -> 170 + 500/7.
    assert meth["bank_order"]["auc"] == pytest.approx((170 + 500 / 7) / 450)
    # count blocks: 3 docs [scale-armour wing-lift roar] (5 marks), 2 docs [flame-gland hoard flame-colour
    # flame-temp] (15), 1 doc [6 types] (20): 10/3, 5, 35/4, 65/4, 20, 70/3, 30, 100/3, 110/3, 40 = 650/3
    assert meth["count"]["auc"] == pytest.approx(650 / 3 / 450)
    assert meth["count"]["coverage_t1"] == pytest.approx(12.5 / 45)       # 5 + 2/4 of 15 at a budget of 5
    assert meth["count"]["attainable_t1"] == pytest.approx(12.5)          # Q1 7.5 + Q2 5 (Q3 is 0 so linear)
    # count at n12=9: fixed 7 types give (Q1=15, Q2=5, Q3=0); cut 1-doc block of 6 (k=2) holds egg-shell (Q2+10)
    # and wing-bone (Q3+10). Exact E[best 2 of (Q1,Q2,Q3)] = (6*20 + 4*30 + 4*25 + 1*30)/15 = 74/3 = 24.6667.
    assert meth["count"]["attainable_t12"] == pytest.approx(74 / 3)
    # bank_order at n12=9: 6 qb fixed (Q1=10, Q2=0, Q3=10); cut 7 non-qb (k=3) -> exact 800/35 = 160/7.
    assert meth["bank_order"]["attainable_t12"] == pytest.approx(160 / 7)
    assert meth["stars"]["attainable_t1"] == 15.0
    assert [meth[k]["verdict"] for k in ("stars", "bank_order", "count")] == ["ties", "loses", "ties"]
    k = rep["yields"]["kinds"]
    assert (k["assignment"]["this_paper_N"], k["assignment"]["this_paper_H"]) == (3, 3)
    # CIE1-2026 is the course target, so only in-portion types count. Past papers touch 9 types; tail-balance
    # (all rows out) is left out, so 8. This paper asked 2 of them (wing-lift, flame-temperature).
    assert rep["yields"]["in_portion_only"] is True
    assert (k["past_same"]["this_paper_N"], k["past_same"]["this_paper_H"]) == (8, 2)
    assert rep["leaks"] == [{"id": "CIE1-2026-3a", "q": "3", "part": "a", "matched": "QB-04"}]
    assert rep["undated_only"] == {"marks": 10, "covered_marks": 40, "parts": ["CIE1-2026-3a"]}
    assert [(p["id"], p["reason"]) for p in rep["misses"]] == [
        ("CIE1-2026-3a", "type in Tier 3"), ("CIE1-2026-3b", "topic known, type new")]
    assert (out / "scorecard.md").read_text(encoding="utf-8").startswith("**Verdict (scorecard of CIE1-2026")
    assert run(*args) == 0
    hist = [json.loads(x) for x in (out / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(hist) == 2 and hist[0]["coverage_t12"] == pytest.approx(30 / 45)
    assert hist[0]["course"] == read_json(dragon / "course.json")["course"]
    assert (hist[0]["doc"], hist[0]["exam_kind"], hist[0]["session"], hist[0]["in_portion_only"]) == \
        ("CIE1-2026", "CIE1", "2026-10", True)
    assert hist[0]["yields_this_paper"]["assignment"] == [3, 3] and hist[0]["yields_this_paper"]["past_same"] == [8, 2]
    # the file reads back as history: the paper scored twice counts once
    assert [c["doc"] for c in cie.load_history(str(out / "history.jsonl"), hist[0]["course"])] == ["CIE1-2026"]
    # an edited ranking no longer matches its freeze file: score refuses it
    with open(tmp_path / "ranking.csv", "a", encoding="utf-8") as f:
        f.write("99,extra,3,0.0000,,0,,,,,,\n")
    assert run(*args) == 1


def test_backtest_of_the_course_target_applies_portion(dragon, ranked, tmp_path):
    assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout", "CIE1-2026",
               "--out", tmp_path) == 0
    # holdout = course target: same training, yields and portion rule as rank, so the same ranking
    assert (tmp_path / "ranking.csv").read_bytes() == (ranked / "ranking.csv").read_bytes()
    ranking = {r["type"]: r for r in read_csv(tmp_path / "ranking.csv")}
    assert "tail-balance-theory" not in ranking and ranking["wing-bone-structure"]["portion_flag"] == "uncertain"
    assert "portion labels applied" in (tmp_path / "backtest.md").read_text(encoding="utf-8")


def test_mock_and_gaps(dragon, ranked, tmp_path):
    assert run("mock", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--ranking",
               ranked / "ranking.csv", "--out", tmp_path) == 0
    mock = read_csv(tmp_path / "mock_blueprint.csv")
    # slots copy CIE1-2025; each takes the best unused type matching format, then unit, then rank
    assert [(r["q"], r["part"], r["format"], r["type"]) for r in mock] == [
        ("1", "a", "numerical", "wing-lift-numerical"), ("1", "b", "differentiate", "flame-colour-differentiate"),
        ("2", "a", "theory", "scale-armour-layers"), ("2", "b", "numerical", "roar-decibel-numerical"),
        ("3", "a", "numerical", "flame-temperature-numerical"), ("3", "b", "theory", "hoard-assay-method")]
    # A Tier 3 type is used only when no Tier 1 or 2 type is left. Slot 1a is numerical, unit 1. wing-bone
    # (Tier 3, theory, unit 1) matches the unit; hoard (Tier 1, theory, unit 2) matches nothing, yet hoard wins.
    # Slot 1b then gets wing-bone, the only type left; later slots get none.
    (tmp_path / "two.csv").write_text("rank,type,tier,score\n1,hoard-assay-method,1,0.6\n"
                                      "2,wing-bone-structure,3,0.2\n", encoding="utf-8")
    assert run("mock", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--ranking",
               tmp_path / "two.csv", "--out", tmp_path / "m2") == 0
    mock = read_csv(tmp_path / "m2" / "mock_blueprint.csv")
    assert [r["type"] for r in mock] == ["hoard-assay-method", "wing-bone-structure", "", "", "", ""]
    assert mock[2]["example_text"] == "no unused type left in the ranking"
    assert run("gaps", dragon / "ledger.csv", "--out", tmp_path) == 0
    gaps = (tmp_path / "gaps.md").read_text(encoding="utf-8")
    # 13 paper types, tail-balance-theory is portion=out and skipped; of the 12 left, 6 are flagged:
    # 3 numerical types with 1 drill each, 3 types with no practice item (2 old-paper types, item:CIE1-2026-3b)
    assert gaps.startswith("**6 of 12 question types asked in past papers need more practice items")
    assert "1 paper question type(s) marked out of portion were not checked" in gaps
    assert "tail-balance-theory" not in gaps
    assert "| wing-lift-numerical | numerical | CIE1-2024, CIE1-2025, CIE1-2026 | 1 | numerical type with 1 " \
           "drill(s), want 8 |" in gaps
    assert "| scale-colour-camouflage | theory | CIE1-2024 | 0 | no practice item outside papers |" in gaps


def test_gaps_syllabus_topics(tmp_path):
    rows = [dict(GOOD[0]), dict(GOOD[1]),
            dict(GOOD[1], id="S-1", doc="SYL", source_type="syllabus", same_as="", topic="x", qtype="t1", text="Topic x."),
            dict(GOOD[1], id="S-2", doc="SYL", source_type="syllabus", same_as="", topic="lava", qtype="", text="Lava flows."),
            dict(GOOD[1], id="S-3", doc="SYL", source_type="syllabus", same_as="", topic="", qtype="", text="Untagged line.")]
    write_rows(tmp_path / "l.csv", rows)
    assert run("gaps", tmp_path / "l.csv", "--out", tmp_path, "--min-drills", "3") == 0
    md = (tmp_path / "gaps.md").read_text(encoding="utf-8")
    assert "1 of 3 in-portion syllabus lines have no question" in md
    assert "| S-2 | lava |  | Lava flows. |" in md and "1 syllabus row(s) have no topic or qtype" in md


def test_match_outputs(dragon, tmp_path):
    assert run("match", dragon / "ledger.csv", "--out", tmp_path) == 0
    items = {r["id"]: r for r in read_csv(tmp_path / "items.csv")}
    assert (items["QB-01"]["item"], items["QB-01"]["relation"]) == ("CIE1-2024-1a", "verbatim")
    assert (items["TUT-1"]["relation"], items["TUT-1"]["matched_to"]) == ("template", "CIE1-2024-1b")
    assert items["CIE1-2026-3b"]["type"] == "item:CIE1-2026-3b" and items["QB-02"]["relation"] == "none"
    near = read_csv(tmp_path / "review_pairs.csv")
    assert [(r["id_a"], r["id_b"], r["sim_masked"]) for r in near] == [("CIE1-2025-2a", "QB-02", "61.5")]


def test_cli_runs_from_a_path_with_spaces(dragon):
    out = dragon / "cli out"
    res = subprocess.run([sys.executable, str(SCRIPT), "backtest", "ledger.csv", "--course", "course.json",
                          "--holdout", "CIE1-2025", "--out", str(out), "--priors", str(PRIORS)], cwd=dragon,
                         capture_output=True,
                         text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    assert res.stdout.startswith("Verdict (backtest of CIE1-2025")
    # a folder name the console code page cannot encode must not crash the summary print
    res = subprocess.run([sys.executable, str(SCRIPT), "gaps", "ledger.csv", "--out", "λ out"], cwd=dragon,
                         capture_output=True)
    assert res.returncode == 0, res.stderr
    res = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True)
    assert res.returncode == 0 and "backtest" in res.stdout
    res = subprocess.run([sys.executable, str(SCRIPT), "rank", "ledger.csv"], cwd=dragon, capture_output=True,
                         text=True)
    assert res.returncode == 2


def test_outputs_are_deterministic(dragon, tmp_path):
    for d in ("a", "b"):
        assert run("backtest", dragon / "ledger.csv", "--course", dragon / "course.json", "--holdout",
                   "CIE1-2025", "--out", tmp_path / d) == 0
    for name in ("ranking.csv", "backtest.json", "backtest.md"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_score_six_hit_levels_and_template_not_verbatim(tmp_path):
    """Covers verbatim, reworded, new-numbers (both template and same-qtype numerical), type, topic, miss."""
    rows = [
        {"id": "QB-1", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "curv", "qtype": "orth-proof", "format": "derivation", "portion": "in",
         "same_as": "", "text": "Prove that cylindrical coordinate system is orthogonal."},
        {"id": "QB-2", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "rank", "qtype": "row-ops-def", "format": "theory", "portion": "in",
         "same_as": "", "text": "Write any three row transformations of a matrix."},
        {"id": "QB-3", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "eig", "qtype": "eig-tri", "format": "numerical", "portion": "in",
         "same_as": "", "text": "If A = [[1, 2, 3], [0, 2, 5], [0, 0, 3]] then find eigenvalues of A^-1."},
        {"id": "QB-4", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "ode", "qtype": "ode-solve", "format": "numerical", "portion": "in",
         "same_as": "", "text": "Solve y1' = y1 + y2, y2' = 4y1 - 2y2 with y1(0) = 1, y2(0) = 6 by matrix method."},
        {"id": "QB-5", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "curv", "qtype": "cyl-vec", "format": "numerical", "portion": "in",
         "same_as": "", "text": "Express the vector A = z i - 2x j + y k in cylindrical coordinates."},
        {"id": "QB-6", "doc": "QB", "source_type": "qb", "exam_kind": "", "session": "2026-09", "q": "", "part": "",
         "marks": "", "unit": "I", "topic": "rank", "qtype": "echelon-def", "format": "theory", "portion": "in",
         "same_as": "", "text": "Define row echelon form of a matrix and give two properties."},
        # Scored paper with one of every hit level (plus both verbatim paths and both new-numbers paths)
        {"id": "P-1a", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "1",
         "part": "a", "marks": "5", "unit": "I", "topic": "curv", "qtype": "orth-proof", "format": "derivation",
         "portion": "in", "same_as": "QB-1", "text": "Prove that cylindrical coordinate system is orthogonal."},
        {"id": "P-1b", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "1",
         "part": "b", "marks": "5", "unit": "I", "topic": "curv", "qtype": "cyl-vec", "format": "numerical",
         "portion": "in", "same_as": "QB-5", "text": "Represent F = z i - 2x j + y k in cylindrical coordinates."},
        {"id": "P-1c", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "1",
         "part": "c", "marks": "2", "unit": "I", "topic": "rank", "qtype": "row-ops-def", "format": "theory",
         "portion": "in", "same_as": "QB-2", "text": "Write Elementary row transformations of a matrix."},
        {"id": "P-2a", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "2",
         "part": "a", "marks": "2", "unit": "I", "topic": "eig", "qtype": "eig-tri", "format": "numerical",
         "portion": "in", "same_as": "",
         "text": "If A = [[3, 2, 1], [0, 5, 6], [0, 0, -4]] then find Eigenvalues of A^2 & A^-1."},
        {"id": "P-2b", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "2",
         "part": "b", "marks": "5", "unit": "I", "topic": "ode", "qtype": "ode-solve", "format": "numerical",
         "portion": "in", "same_as": "",
         "text": "Solve x1' = x1 + 4x2, x2' = 2x1 + 3x2; x1(0) = 0, x2(0) = -1 using matrix method."},
        {"id": "P-2c", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "2",
         "part": "c", "marks": "3", "unit": "I", "topic": "rank", "qtype": "echelon-def", "format": "theory",
         "portion": "in", "same_as": "", "text": "List the conditions for a matrix to be in echelon form."},
        {"id": "P-3a", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "3",
         "part": "a", "marks": "2", "unit": "I", "topic": "eig", "qtype": "eig-reverse-transpose", "format": "numerical",
         "portion": "in", "same_as": "",
         "text": "If 1, 64, 125 are eigenvalues of A^3 then find eigenvalues of A^T."},
        {"id": "P-3b", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "3",
         "part": "b", "marks": "4", "unit": "I", "topic": "unseen", "qtype": "unseen-essay", "format": "theory",
         "portion": "in", "same_as": "", "text": "Critically examine technology dependence."},
    ]
    write_rows(tmp_path / "ledger.csv", rows)
    course = {"course": "T1", "target": {"exam_kind": "CIE2", "session": "2026-12"},
              "default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2", "3"]}}
    (tmp_path / "course.json").write_text(json.dumps(course), encoding="utf-8")
    assert run("rank", tmp_path / "ledger.csv", "--course", tmp_path / "course.json", "--out", tmp_path / "rk") == 0
    assert run("freeze", tmp_path / "rk" / "ranking.csv") == 0
    assert run("score", tmp_path / "ledger.csv", "--course", tmp_path / "course.json", "--actual", "CIE2-2026",
               "--ranking", tmp_path / "rk" / "ranking.csv", "--out", tmp_path / "sc") == 0
    rep = read_json(tmp_path / "sc" / "scorecard.json")
    assert [(p["id"], p["level"]) for p in rep["parts"]] == [
        ("P-1a", "verbatim"), ("P-1b", "verbatim"), ("P-1c", "reworded"),
        ("P-2a", "new-numbers"), ("P-2b", "new-numbers"), ("P-2c", "type"),
        ("P-3a", "topic"), ("P-3b", "miss")]
    md = (tmp_path / "sc" / "scorecard.md").read_text(encoding="utf-8")
    first = md.splitlines()[0]
    assert "(verbatim 10, reworded 2, new-numbers 7, type 3, topic 2, miss 4)" in first
    assert "By marks: verbatim 36% (10), reworded 7% (2), new-numbers 25% (7), type 11% (3), topic 7% (2), miss 14% (4)." in md


def test_normalise_diacritics_and_same_as_reordered_numerical(tmp_path):
    """NFKD folding matches diacritics (Schrödinger vs Schrodinger); same_as numerical with reordered identical numbers is verbatim."""
    a = row("A", "Set up one dimensional time independent Schrodinger wave equation.")
    b = row("B", "Set up the one-dimensional time-independent Schrödinger wave equation.")
    assert cie.relation(a, b)[0] == "verbatim"

    rows = [
        {"id": "S-1", "doc": "SEE", "source_type": "paper", "exam_kind": "SEE", "session": "2025-02", "q": "5",
         "part": "c", "marks": "3", "unit": "III", "topic": "semi", "qtype": "ni-num", "format": "numerical",
         "portion": "in", "same_as": "",
         "text": "Effective DOS in Si at 300 K is 2.8x10^19 cm^-3 and 1.04x10^19 cm^-3. Energy gap is 1.1 eV, find n_i at 300 K."},
        {"id": "S-2", "doc": "SEE", "source_type": "paper", "exam_kind": "SEE", "session": "2025-02", "q": "4",
         "part": "b", "marks": "5", "unit": "II", "topic": "tise", "qtype": "tise-setup", "format": "derivation",
         "portion": "in", "same_as": "",
         "text": "Set up one dimensional time independent Schrodinger wave equation."},
        {"id": "P-1a", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "1",
         "part": "a", "marks": "3", "unit": "III", "topic": "semi", "qtype": "ni-num", "format": "numerical",
         "portion": "in", "same_as": "S-1",
         "text": "Calculate n_i for Si at 300K. Given Nc and Nv at 300 K are 2.8x10^19 cm^-3 and 1.04x10^19 cm^-3. Eg is 1.1eV."},
        {"id": "P-1b", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "1",
         "part": "b", "marks": "5", "unit": "II", "topic": "tise", "qtype": "tise-setup", "format": "derivation",
         "portion": "in", "same_as": "",
         "text": "Set up the one-dimensional time-independent Schrödinger wave equation."},
        {"id": "P-2a", "doc": "CIE2-2026", "source_type": "paper", "exam_kind": "CIE2", "session": "2026-12", "q": "2",
         "part": "a", "marks": "3", "unit": "III", "topic": "semi", "qtype": "ni-num", "format": "numerical",
         "portion": "in", "same_as": "S-1",
         "text": "Calculate n_i for Si at 450K. Given Nc and Nv at 300 K are 2.8x10^19 cm^-3 and 1.04x10^19 cm^-3. Eg is 1.1eV."},
    ]
    write_rows(tmp_path / "ledger.csv", rows)
    course = {"course": "T2", "target": {"exam_kind": "CIE2", "session": "2026-12"},
              "default_choice": {"compulsory": [], "choose": 2, "from": ["1", "2"]}}
    (tmp_path / "course.json").write_text(json.dumps(course), encoding="utf-8")
    assert run("rank", tmp_path / "ledger.csv", "--course", tmp_path / "course.json", "--out", tmp_path / "rk") == 0
    assert run("freeze", tmp_path / "rk" / "ranking.csv") == 0
    assert run("score", tmp_path / "ledger.csv", "--course", tmp_path / "course.json", "--actual", "CIE2-2026",
               "--ranking", tmp_path / "rk" / "ranking.csv", "--out", tmp_path / "sc") == 0
    rep = read_json(tmp_path / "sc" / "scorecard.json")
    assert [(p["id"], p["level"]) for p in rep["parts"]] == [
        ("P-1a", "verbatim"), ("P-1b", "verbatim"), ("P-2a", "new-numbers")]


# ---------------------------------------------------------------- red-team regression & property tests

def test_uk_us_spelling_and_trailing_diagram_strip():
    a = row("A", "Define Pointers. Illustrate with an example, how pointers are declared and initialised.")
    b = row("B", "Define Pointers. Illustrate with an example, how pointers are declared and initialized.")
    assert cie.relation(a, b)[0] == "verbatim"
    c = row("C", "Explain the working principle of vapour compression refrigeration system with neat diagram.")
    d = row("D", "With a neat sketch explain the working principle of vapor compression refrigeration system.")
    assert cie.relation(c, d)[0] == "verbatim"
    e = row("E", "With neat block diagram, explain the components of CNC machine.")
    f = row("F", "Explain the components of CNC machine with a neat block diagram.")
    assert cie.relation(e, f)[0] == "verbatim"


def test_short_technical_acronyms_never_false_merge():
    pairs = [
        ("Explain the working principle of a VCR refrigeration cycle in detail.",
         "Explain the working principle of a VAR refrigeration cycle in detail."),
        ("Explain the basic components and working of a CNC machine tool.",
         "Explain the basic components and working of a DNC machine tool."),
        ("Find partial derivatives du/dx and du/dy for the function u = sin^-1(y/x).",
         "Find partial derivatives du/dx and du/dy for the function u = tan^-1(y/x)."),
        ("Find ds/dt for the parametric curve x = e^t sin t, y = e^t cos t.",
         "Find ds/dx for the parametric curve x = e^t sin t, y = e^t cos t."),
        ("Write a C program to compute the sum of all elements stored in an array using pointers.",
         "Write a C program to compute the product of all elements stored in an array using pointers."),
        ("Explain the cutting forces and surface finish in up milling operation.",
         "Explain the cutting forces and surface finish in down milling operation."),
    ]
    for txt_a, txt_b in pairs:
        rel, _, _, why = cie.relation(row("A", txt_a), row("B", txt_b))
        assert rel in ("near", None), f"false auto-merge ({rel}) for: {txt_a!r} vs {txt_b!r}"
        if rel == "near":
            assert "different key word" in why or "similar wording" in why


def test_negation_prefixes_and_non_negation_exclusions():
    # Missing prefixes dis-/im-/ir-/il- must demote to near
    a = row("A", "List the major advantages of using a CNC machine tool in industry.")
    b = row("B", "List the major advantages and disadvantages of using a CNC machine tool in industry.")
    assert cie.relation(a, b)[0] == "near" and "negation differs" in cie.relation(a, b)[3]
    c = row("C", "Explain why a reversible thermodynamic cycle achieves maximum theoretical efficiency.")
    d = row("D", "Explain why an irreversible thermodynamic cycle achieves maximum theoretical efficiency.")
    assert cie.relation(c, d)[0] == "near" and "negation differs" in cie.relation(c, d)[3]
    # Non-negation English words must NOT trigger false-positive negation
    assert cie.negation_differs(["inside", "box"], ["side", "box"]) is False
    assert cie.negation_differs(["inline", "function"], ["line", "function"]) is False
    assert cie.negation_differs(["input", "value"], ["put", "value"]) is False


def test_signed_numbers_and_c_escapes():
    a = row("A", "Find the angle between surfaces x^2 y + z = 3 and x log z - y^2 = -4 at point (1, 2, 1).")
    b = row("B", "Find the angle between surfaces x^2 y + z = 3 and x log z - y^2 = 4 at point (-1, 2, 1).")
    assert a["_num"] != b["_num"] and "-4" in a["_num"] and "-1" in b["_num"]
    assert cie.relation(a, b)[0] == "template"
    # Hyphenated word after number ('4-stroke') stays positive '4'
    assert cie.normalise("4-stroke engine")[2] == ["4"]
    # C escape sequences inside strings/chars must NOT be stripped as LaTeX commands
    c1 = row("C1", r'int main(){ printf("%d\n", x); return 0; }')
    c2 = row("C2", r'int main(){ printf("%d\t", x); return 0; }')
    assert "escn" in c1["_tok"] and "esct" in c2["_tok"]
    assert cie.relation(c1, c2)[0] == "near"
    # \n immediately followed by text must preserve the text too
    toks, _, _ = cie.normalise(r'printf("hello\nworld");')
    assert "hello" in toks and "escn" in toks and "world" in toks


def test_resolve_numerical_multiset_counter():
    train = [row("Q-1", "A matrix has diagonal entries 2, 2, 5. Find eigenvalues.",
                 doc="QB", source_type="qb", qtype="eig", format="numerical")]
    paper = [row("P-1", "Find eigenvalues for diagonal entries 2, 5, 5.",
                 doc="CIE2", source_type="paper", exam_kind="CIE2", session="2026-12",
                 q="1", part="a", marks="5", _marks=5.0, qtype="eig", format="numerical", same_as="Q-1")]
    _, links, adj = cie.match(train + paper)
    _, hits = cie.resolve(train, paper, links, adj)
    assert hits["P-1"][0] == "new-numbers"


def test_validate_strict_csv_and_doc_consistency(tmp_path, capsys):
    # Unquoted comma in a field (extra column -> None key) must FAIL validation
    bad_csv = tmp_path / "unquoted.csv"
    bad_csv.write_text(
        "id,doc,source_type,text,note\n"
        "Q-1,QB,qb,Explain alpha.,unquoted, comma here\n", encoding="utf-8")
    assert run("validate", bad_csv) == 1
    assert "extra column(s)" in capsys.readouterr().out

    # Truncated row (fewer columns than header) must FAIL
    short_csv = tmp_path / "short.csv"
    short_csv.write_text("id,doc,source_type,text\nQ-1,QB,qb\n", encoding="utf-8")
    assert run("validate", short_csv) == 1
    assert "fewer columns" in capsys.readouterr().out

    # Empty 0-row ledger must FAIL
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("id,doc,source_type,text\n", encoding="utf-8")
    assert run("validate", empty_csv) == 1
    assert "ledger has no rows" in capsys.readouterr().out

    # Self-referential same_as must FAIL
    write_rows(tmp_path / "self.csv", _bad("same_as", "P-1", 0))
    assert run("validate", tmp_path / "self.csv") == 1
    assert "points to its own id" in capsys.readouterr().out

    # Conflicting exam_kind / session / source_type within one doc must FAIL
    bad_doc = [dict(GOOD[0]),
               dict(GOOD[0], id="P-2", part="b", exam_kind="CIE2", session="2025-12", text="Explain beta.")]
    write_rows(tmp_path / "bad_doc.csv", bad_doc)
    assert run("validate", tmp_path / "bad_doc.csv") == 1
    out = capsys.readouterr().out
    assert "conflicting exam_kind" in out and "conflicting session" in out

    # Duplicate (doc, q, part) on paper rows warns
    dup_qp = [dict(GOOD[0]), dict(GOOD[0], id="P-1b", text="Explain gamma.")]
    write_rows(tmp_path / "dup_qp.csv", dup_qp)
    assert run("validate", tmp_path / "dup_qp.csv") == 0
    assert "paper P Q1(a) appears 2 times" in capsys.readouterr().out


def test_read_ranking_and_course_validation(tmp_path):
    for name, body in (
        ("empty.csv", "rank,type,tier,score\n"),
        ("dup.csv", "rank,type,tier,score\n1,a,1,0.5\n2,a,2,0.4\n"),
        ("bad_tier.csv", "rank,type,tier,score\n1,a,4,0.5\n"),
        ("bad_score.csv", "rank,type,tier,score\n1,a,1,1.5\n"),
        ("nan_score.csv", "rank,type,tier,score\n1,a,1,nan\n"),
    ):
        p = tmp_path / name
        p.write_text(body, encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.read_ranking(str(p))
        assert e.value.code == 1

    for bad_cfg in (
        {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"},
         "default_choice": {"compulsory": [], "choose": -1, "from": ["1", "2"]}},
        {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}, "hint_cap": -2},
        {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}, "uncertain_weight": 0},
    ):
        cp = tmp_path / "c.json"
        cp.write_text(json.dumps(bad_cfg), encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(cp))
        assert e.value.code == 1


def test_broad_hint_dilution_and_uncertain_weight():
    # 14-type broad hint dilutes by 5/14; 3-type specific hint stays full strength; uncertain scales by 0.5
    names = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf",
             "hotel", "india", "juliet", "kilo", "lima", "mike", "november"]
    rows = [row(f"H1-{i}", f"Implement the {w} algorithm cleanly.", doc="H_BROAD", source_type="hint",
                qtype=f"broad-{w}") for i, w in enumerate(names)]
    rows += [row(f"H2-{i}", f"Derive the {w} theorem completely.", doc="H_SPEC", source_type="hint",
                 qtype=f"spec-{w}") for i, w in enumerate(("oscar", "papa", "quebec"))]
    rows += [row("U-1", "Uncertain past topic.", doc="P1", source_type="paper", exam_kind="CIE2",
                 session="2025-12", q="1", marks="5", qtype="unc-t", portion="uncertain"),
             row("I-1", "Confirmed past topic.", doc="P1", source_type="paper", exam_kind="CIE2",
                 session="2025-12", q="2", marks="5", qtype="in-t", portion="in")]
    _, links, _ = cie.match(rows)
    priors = cie.load_priors(str(PRIORS))[0]
    cfg = dict(cie.DEFAULTS, course="T", target={"exam_kind": "CIE2", "session": "2026-12"})
    Y = {k: {"smoothed": v["pi0"]} for k, v in priors.items()}
    ranked, _ = cie.rank_types(rows, cfg["target"], cfg, Y, links, use_portion=True)
    by = {t["type"]: t for t in ranked}
    assert by["spec-oscar"]["score"] == pytest.approx(0.60)
    assert by["broad-alpha"]["score"] == pytest.approx(0.60 * 5 / 14)
    assert "(5/14)" in by["broad-alpha"]["evidence"]
    assert by["unc-t"]["score"] == pytest.approx(by["in-t"]["score"] * 0.5)
    assert "uncertain (x0.50)" in by["unc-t"]["evidence"]


def test_baselines_invariant_to_row_shuffle(dragon):
    import random
    rows, M = cie.load(str(dragon / "ledger.csv"))
    cfg = cie.load_course(str(dragon / "course.json"))
    P = cie.load_priors(str(PRIORS))
    paper = cie.paper_rows(rows, "CIE1-2025")
    target = {"exam_kind": "CIE1", "session": "2025-10"}
    train = cie.training(rows, target["session"], "CIE1-2025")
    Y, _, _ = cie.yields(train, target, P[0], cfg["prior_strength"], M[1], M[2], False)
    rk, _ = cie.rank_types(train, target, cfg, Y, M[1], False)
    base = cie.score_paper(rows, M, cfg, P, "CIE1-2025", rk, "BT", {"file": "r", "sha256": "", "freeze": ""})
    base_aucs = {k: v["auc"] for k, v in base["metrics"]["all"]["methods"].items()}
    base_atts = {k: (v["attainable_t1"], v["attainable_t12"]) for k, v in base["metrics"]["all"]["methods"].items()}
    rng = random.Random(42)
    for _ in range(10):
        shuf = [dict(r) for r in rows]
        rng.shuffle(shuf)
        for i, r in enumerate(shuf):
            r["_i"] = i
        t_shuf = cie.training(shuf, target["session"], "CIE1-2025")
        rk_s, _ = cie.rank_types(t_shuf, target, cfg, Y, M[1], False)
        rep = cie.score_paper(shuf, M, cfg, P, "CIE1-2025", rk_s, "BT", {"file": "r", "sha256": "", "freeze": ""})
        for k in ("v2", "stars", "count"):
            assert rep["metrics"]["all"]["methods"][k]["auc"] == pytest.approx(base_aucs[k], abs=1e-12)
            assert rep["metrics"]["all"]["methods"][k]["attainable_t1"] == pytest.approx(base_atts[k][0], abs=1e-12)
            assert rep["metrics"]["all"]["methods"][k]["attainable_t12"] == pytest.approx(base_atts[k][1], abs=1e-12)


def test_gaps_excludes_syllabus_and_hint_and_checks_qtype(tmp_path):
    rows = [
        dict(GOOD[0], id="P-1", qtype="t-only-syl", topic="arrays", format="program", text="Write matrix transpose."),
        dict(GOOD[1], id="S-1", doc="SYL", source_type="syllabus", same_as="", qtype="t-only-syl", topic="arrays",
             text="Matrix transpose."),
        dict(GOOD[1], id="H-1", doc="HINT", source_type="hint", same_as="", qtype="t-only-syl", topic="arrays",
             text="Teacher mentioned transpose."),
        dict(GOOD[1], id="Q-1", doc="QB", source_type="qb", same_as="", qtype="t-other", topic="arrays",
             text="Write array reverse."),
        dict(GOOD[1], id="S-2", doc="SYL", source_type="syllabus", same_as="", qtype="t-unseen-subtopic",
             topic="arrays", text="Variable length arrays."),
    ]
    write_rows(tmp_path / "l.csv", rows)
    assert run("gaps", tmp_path / "l.csv", "--out", tmp_path) == 0
    md = (tmp_path / "gaps.md").read_text(encoding="utf-8")
    # syllabus + hint must NOT count as practice items for P-1
    assert "| t-only-syl | program | P | 0 | no practice item outside papers;" in md
    # S-2 shares topic 'arrays' with Q-1, but its qtype 't-unseen-subtopic' has 0 questions -> must be caught!
    assert "| S-2 | arrays | t-unseen-subtopic | Variable length arrays. |" in md


def test_mock_strict_before_target_session(dragon, ranked, tmp_path):
    # Even when the ledger contains target-session paper CIE1-2026, mock must copy CIE1-2025, not CIE1-2026
    assert run("mock", dragon / "ledger.csv", "--course", dragon / "course.json", "--ranking",
               ranked / "ranking.csv", "--out", tmp_path) == 0
    mock = read_csv(tmp_path / "mock_blueprint.csv")
    # CIE1-2025 has format ('numerical','differentiate','theory','numerical','numerical','theory')
    assert [r["format"] for r in mock] == ["numerical", "differentiate", "theory", "numerical", "numerical", "theory"]


def test_score_provenance_warning(dragon, ranked, tmp_path, capsys):
    # Copy ranking + profile, freeze, then score with different priors -> must warn on stderr and in report
    shutil.copy(ranked / "ranking.csv", tmp_path / "ranking.csv")
    shutil.copy(ranked / "profile.json", tmp_path / "profile.json")
    assert run("freeze", tmp_path / "ranking.csv") == 0
    data = read_json(PRIORS)
    data["yields"]["qb"]["pi0"] = 0.25
    alt_p = tmp_path / "alt_priors.json"
    alt_p.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", tmp_path / "ranking.csv", "--out", tmp_path / "sc", "--priors", alt_p) == 0
    err = capsys.readouterr().err
    assert "priors mismatch" in err
    rep = read_json(tmp_path / "sc" / "scorecard.json")
    assert any("priors mismatch" in w for w in rep.get("provenance_warnings", []))
    assert "Provenance warning" in (tmp_path / "sc" / "scorecard.md").read_text(encoding="utf-8")


def test_builtin_priors_match_shipped_priors_json():
    shipped = read_json(ROOT / "cie-skill" / "references" / "priors.json")["yields"]
    assert {k: v["pi0"] for k, v in shipped.items()} == cie.PRIORS


# ---------------------------------------------------------------- Round 1 courtroom regression tests

def test_expected_attainable_exact_jensen_and_huge_block():
    """R1.1: attainable computes exact E[best_of(M_q)], never best_of(E[M_q]), and handles huge blocks safely."""
    import itertools
    # 3x Jensen counterexample: choose 1 of [Q1, Q2, Q3], 15M each, 1 tie block of 3, budget 1 -> exact 15.0 (not 5.0)
    parts = [_part("1", 15, "verbatim", "t1"), _part("2", 15, "verbatim", "t2"), _part("3", 15, "verbatim", "t3")]
    rule = [{"compulsory": [], "choose": 1, "from": ["1", "2", "3"]}]
    m = cie.evaluate(parts, rule, "", {"v2": [["t1", "t2", "t3"]]}, 1, 2)
    assert m["attainable"]["tier1"] == pytest.approx(15.0)
    assert m["attainable"]["tier12"] == pytest.approx(15.0)

    # SEE-style multi-group + compulsory rule: verify against brute-force average over all C(B, k) subsets
    see_parts = [
        _part("0", 6, "verbatim", "t0"), _part("1", 10, "verbatim", "t1"), _part("1", 5, "verbatim", "t2"),
        _part("2", 12, "verbatim", "t3"), _part("3", 8, "verbatim", "t4"), _part("4", 10, "verbatim", "t5"),
    ]
    see_rule = [{"compulsory": ["0"], "choose": 1, "from": ["1", "2"]},
                {"compulsory": [], "choose": 1, "from": ["3", "4"]}]
    block = ["t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7"]  # 6 active + 2 inactive
    for k in range(0, len(block) + 1):
        res = cie.evaluate(see_parts, see_rule, "", {"v2": [block]}, k, k)
        subs = list(itertools.combinations(block, k))
        brute = 0.0
        for sub in subs:
            sset = set(sub)
            byq = {q: sum(p["marks"] for p in see_parts if p["q"] == q and p["type"] in sset) for q in "01234"}
            brute += cie.best_of(byq, see_rule)
        brute /= len(subs)
        assert res["attainable"]["tier1"] == pytest.approx(brute, abs=1e-12)

    # Huge tie block (B=1500, k=750 where C(1500, 750) > 10^400 overflows float) must not raise OverflowError
    huge_block = ["t1", "t2"] + [f"idle-{i}" for i in range(1498)]
    hp = [_part("1", 10, "verbatim", "t1"), _part("2", 10, "verbatim", "t2")]
    hrule = [{"compulsory": [], "choose": 1, "from": ["1", "2"]}]
    hm = cie.evaluate(hp, hrule, "", {"v2": [huge_block]}, 750, 750)
    # P(at least one of 2 active in 750 of 1500) = 1 - (750*749)/(1500*1499) = 1 - 749/2998 = 2249/2998
    assert hm["attainable"]["tier1"] == pytest.approx(10.0 * 2249 / 2998, abs=1e-12)


def test_course_and_priors_reject_nan_infinity_bool_and_bad_choice(tmp_path):
    """R1.2: strict JSON (no NaN/Infinity/overflow), strict numeric/bool types, strict choice_rule, allow_nan=False."""
    base = '{"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}, '
    bad_raw_jsons = [
        base + '"half_life_years": NaN}',
        base + '"half_life_years": Infinity}',
        base + '"half_life_years": 1e309}',
        base + '"prior_strength": NaN}',
        base + '"prior_strength": Infinity}',
        base + '"hint_cap": NaN}',
        base + '"uncertain_weight": NaN}',
        base + '"tier_shares": [0.5, NaN]}',
        base + '"half_life_years": true}',
        base + '"prior_strength": false}',
        base + '"hint_cap": true}',
        base + '"uncertain_weight": true}',
        base + '"tier_shares": [0.5, true]}',
        base + '"half_life_years": "2.0"}',
        base + '"default_choice": {"compulsory": "10", "choose": 1, "from": ["2", "3"]}}',
        base + '"default_choice": {"compulsory": [], "choose": 1.9, "from": ["1", "2"]}}',
        base + '"default_choice": {"compulsory": [], "choose": true, "from": ["1", "2"]}}',
        base + '"default_choice": {"compulsory": [], "choose": 1, "from": "123"}}',
        base + '"default_choice": {"compulsory": [true], "choose": 1, "from": ["1", "2"]}}',
        base + '"default_choice": {"compulsory": [""], "choose": 1, "from": ["1", "2"]}}',
        base + '"default_choice": []}',
        base + '"papers": {"P1": "choice"}}',
        '{"course": "   ", "target": {"exam_kind": "CIE1", "session": "2026-10"}}',
        '{"course": true, "target": {"exam_kind": "CIE1", "session": "2026-10"}}',
    ]
    for i, text in enumerate(bad_raw_jsons):
        cp = tmp_path / f"bad_course_{i}.json"
        cp.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(cp))
        assert e.value.code == 1, f"should have rejected course #{i}: {text}"

    bad_priors = [
        '{"yields": {"qb": {"pi0": NaN}}}',
        '{"yields": {"qb": {"pi0": Infinity}}}',
        '{"yields": {"qb": {"pi0": 1e309}}}',
        '{"yields": {"qb": {"pi0": true}}}',
        '{"yields": {"qb": {"pi0": "0.2"}}}',
        '{"yields": []}',
    ]
    for i, text in enumerate(bad_priors):
        pp = tmp_path / f"bad_priors_{i}.json"
        pp.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_priors(str(pp))
        assert e.value.code == 1, f"should have rejected priors #{i}: {text}"

    with pytest.raises(ValueError):
        cie.write_json(str(tmp_path / "nan.json"), {"x": float("nan")})
    with pytest.raises(ValueError):
        cie.write_json(str(tmp_path / "inf.json"), {"x": float("inf")})


def test_validate_rejects_non_ascii_session_marks_and_overflow(tmp_path, capsys):
    """R1.3: SESSION and marks require ASCII digits; overflowing marks and paper sums fail cleanly."""
    # Fullwidth and Arabic-Indic digits in session must fail validate, load_course, and load_history
    for bad_sess in ("\uff12\uff10\uff12\uff15-10", "\u0662\u0660\u0662\u0665-10"):
        write_rows(tmp_path / "ns.csv", _bad("session", bad_sess))
        assert run("validate", tmp_path / "ns.csv") == 1
        assert "not YYYY-MM" in capsys.readouterr().out

        cp = tmp_path / "nc.json"
        cp.write_text(json.dumps({"course": "X", "target": {"exam_kind": "CIE1", "session": bad_sess}}), encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(cp))
        assert e.value.code == 1

        hp = tmp_path / "nh.jsonl"
        hp.write_text(json.dumps({"doc": "P1", "session": bad_sess, "yields_this_paper": {"qb": [2, 1]}}) + "\n",
                      encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_history(str(hp), "X")
        assert e.value.code == 1

    # Fullwidth marks digit rejected
    write_rows(tmp_path / "nm.csv", _bad("marks", "\uff15"))
    assert run("validate", tmp_path / "nm.csv") == 1
    assert "is not a number" in capsys.readouterr().out

    # Overflowing marks ("9"*400 -> inf) rejected
    write_rows(tmp_path / "ovf.csv", _bad("marks", "9" * 400))
    assert run("validate", tmp_path / "ovf.csv") == 1
    assert "not a finite number" in capsys.readouterr().out

    # Paper total marks overflow (two finite 1e308 rows summing to inf) rejected
    sum_ovf = [dict(GOOD[0], marks="9" * 308), dict(GOOD[0], id="P-2", part="b", marks="9" * 308, text="Explain beta.")]
    write_rows(tmp_path / "sum_ovf.csv", sum_ovf)
    assert run("validate", tmp_path / "sum_ovf.csv") == 1
    assert "total marks overflow" in capsys.readouterr().out


def test_resolve_bridge_and_same_as_no_false_verbatim(tmp_path):
    """R1.4: bridged parts credit all matched training types without Tier-1 collapse/yield zeroing, and
    same_as + unrelated verbatim never fabricates a false (verbatim, unrelated_id) pair."""
    # Scenario 1: P-1 bridges A-1 (type-low, QB, Tier 3) and Z-1 (type-high, ASG+paper, Tier 1) via 95% text match
    # A-1 and Z-1 differ by 2 tokens (~85% < 90%, so separate training types), while P-1 shares 19/20 tokens with each.
    base_mid = "the thermal efficiency and working principle of a four stroke internal combustion engine cycle in detail"
    a1 = row("A-1", "alpha " + base_mid, doc="QB", source_type="qb", qtype="type-low")
    z1 = row("Z-1", base_mid + " omega", doc="ASG1", source_type="assignment", session="2026-09", qtype="type-high")
    p1 = row("P-1", base_mid, doc="CIE1-2026", source_type="paper", exam_kind="CIE1", session="2026-10",
             q="1", part="a", marks="15", _marks=15.0, qtype="type-high", format="theory")
    # Confirm A-1 and Z-1 do NOT auto-merge in train, while P-1 matches both verbatim (>= 90%)
    assert cie.relation(a1, z1)[0] == "near"
    assert cie.relation(p1, a1)[0] == "verbatim" and cie.relation(p1, z1)[0] == "verbatim"

    train = [a1, z1]
    _, links, adj = cie.match(train + [p1])
    _, hits = cie.resolve(train, [p1], links, adj)
    assert hits["P-1"][:3] == ("verbatim", "Z-1", "type-high")

    # Yields must credit BOTH assignment (type-high) AND qb (type-low)
    py = cie.paper_yield(train, [p1], "CIE1", links, adj)
    assert py["assignment"] == (1, 1) and py["qb"] == (1, 1)

    # Full scoring with type-high in Tier 1 and type-low in Tier 3: even if P-1 had empty qtype, Tier-1 coverage = 100%!
    for pqtype in ("type-high", ""):
        p_cur = row("P-1", base_mid, doc="CIE1-2026", source_type="paper", exam_kind="CIE1", session="2026-10",
                    q="1", part="a", marks="15", _marks=15.0, qtype=pqtype, format="theory")
        all_rows = [a1, z1, p_cur]
        for i, r in enumerate(all_rows):
            r["_i"] = i
        M = cie.match(all_rows)
        cfg = dict(cie.DEFAULTS, course="T", target={"exam_kind": "CIE1", "session": "2026-10"},
                   default_choice=[{"compulsory": ["1"], "choose": 0, "from": []}])
        ranking = [{"rank": 1, "type": "type-high", "tier": 1, "score": 0.6},
                   {"rank": 2, "type": "type-low", "tier": 3, "score": 0.1}]
        rep = cie.score_paper(all_rows, M, cfg, cie.load_priors(str(PRIORS)), "CIE1-2026", ranking, "SC",
                              {"file": "r", "sha256": "", "freeze": ""})
        assert rep["metrics"]["all"]["coverage_t1"] == pytest.approx(1.0)
        assert rep["parts"][0]["tier"] == 1 and rep["parts"][0]["type"] == "type-high"
        assert rep["misses"] == []

    # Scenario 2: same_as="ASG-1" (typeA, unrelated text) + 100% verbatim match to QB-1 (typeB)
    asg = row("ASG-1", "Derive the continuity equation for fluid flow.", doc="ASG", source_type="assignment",
              session="2026-09", qtype="typeA", format="theory")
    qb = row("QB-1", "Explain the construction and working of a ruby laser system.", doc="QB", source_type="qb",
             qtype="typeB", format="theory")
    # Reconciled resolve(): true 100% verbatim match QB-1 wins (never falsely pairs verbatim with ASG-1!)
    p_with_q = row("P-1", "Explain the construction and working of a ruby laser system.", doc="CIE",
                   source_type="paper", exam_kind="CIE1", session="2026-10", q="1", part="a", marks="10", _marks=10.0,
                   qtype="typeA", format="theory", same_as="ASG-1")
    _, links2, adj2 = cie.match([asg, qb, p_with_q])
    _, hits2 = cie.resolve([asg, qb], [p_with_q], links2, adj2)
    assert hits2["P-1"][:3] == ("verbatim", "QB-1", "typeB")
    # Same with empty qtype
    p_no_q = row("P-1", "Explain the construction and working of a ruby laser system.", doc="CIE",
                 source_type="paper", exam_kind="CIE1", session="2026-10", q="1", part="a", marks="10", _marks=10.0,
                 qtype="", format="theory", same_as="ASG-1")
    _, links3, adj3 = cie.match([asg, qb, p_no_q])
    _, hits3 = cie.resolve([asg, qb], [p_no_q], links3, adj3)
    assert hits3["P-1"][:3] == ("verbatim", "QB-1", "typeB")

    # Scenario 2b (real Physics pattern): same_as="MQ-1" (non-matching wording, same qtype) + OLD-1 (verbatim, same qtype)
    mq = row("MQ-1", "Starting from classical waves obtain time independent equation.", doc="MQ", source_type="model",
             qtype="tise", format="derivation")
    old = row("OLD-1", "Set up one dimensional time independent Schrodinger wave equation.", doc="P0",
              source_type="paper", exam_kind="SEE", session="2025-01", q="1", marks="5", _marks=5.0,
              qtype="tise", format="derivation")
    p_phys = row("P-1", "Set up one dimensional time independent Schrodinger wave equation.", doc="CIE",
                 source_type="paper", exam_kind="CIE2", session="2026-12", q="1", part="a", marks="5", _marks=5.0,
                 qtype="tise", format="derivation", same_as="MQ-1")
    _, links4, adj4 = cie.match([mq, old, p_phys])
    _, hits4 = cie.resolve([mq, old], [p_phys], links4, adj4)
    assert hits4["P-1"][:3] == ("verbatim", "OLD-1", "tise")


def test_history_validation_and_in_portion_filtering(tmp_path):
    """R1.5: load_history rejects bools and whitespace doc; yields(in_portion=True) skips in_portion_only=False lines."""
    bad_lines = [
        '{"doc": "P1", "session": "2025-10", "yields_this_paper": {"qb": [true, false]}}',
        '{"doc": "P1", "session": "2025-10", "yields_this_paper": {"qb": [true, true]}}',
        '{"doc": "   ", "session": "2025-10", "yields_this_paper": {"qb": [2, 1]}}',
        '{"doc": " P1 ", "session": "2025-10", "yields_this_paper": {"qb": [2, 1]}}',
        '{"doc": "P1", "session": "2025-10", "in_portion_only": "yes", "yields_this_paper": {"qb": [2, 1]}}',
        '{"doc": "P1", "session": "2025-10", "course": "  ", "yields_this_paper": {"qb": [2, 1]}}',
        '{"doc": "P1", "session": "2025-10", "yields_this_paper": {"qb": [2, 1]}, "x": NaN}',
    ]
    for i, raw in enumerate(bad_lines):
        hp = tmp_path / f"bad_h_{i}.jsonl"
        hp.write_text(raw + "\n", encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_history(str(hp), "X")
        assert e.value.code == 1, f"should have rejected history line #{i}: {raw}"

    # Cross-portion yield isolation
    hist = [
        {"course": "X", "doc": "OLD-ALL", "session": "2025-05", "in_portion_only": False,
         "yields_this_paper": {"qb": [100, 1]}},
        {"course": "X", "doc": "OLD-INP", "session": "2025-10", "in_portion_only": True,
         "yields_this_paper": {"qb": [4, 3]}},
        {"course": "X", "doc": "LEGACY", "session": "2025-11",
         "yields_this_paper": {"assignment": [2, 2]}},
    ]
    priors = cie.load_priors(str(PRIORS))[0]
    target = {"exam_kind": "CIE2", "session": "2026-12"}
    y_inp, _, cards_inp = cie.yields([], target, priors, 4, [], {}, in_portion=True, history=hist)
    assert cards_inp == ["OLD-INP", "LEGACY"]  # OLD-ALL (in_portion_only=False) excluded!
    assert (y_inp["qb"]["N"], y_inp["qb"]["H"]) == (4, 3)
    assert (y_inp["assignment"]["N"], y_inp["assignment"]["H"]) == (2, 2)

    y_all, _, cards_all = cie.yields([], target, priors, 4, [], {}, in_portion=False, history=hist)
    assert cards_all == ["OLD-ALL", "OLD-INP", "LEGACY"]
    assert (y_all["qb"]["N"], y_all["qb"]["H"]) == (104, 4)


def test_empty_ranking_fails_cleanly_and_read_ranking_monotonicity(tmp_path, capsys):
    """R1.6: rank/backtest fail cleanly without writing empty rankings; read_ranking enforces monotonicity/tie blocks."""
    course = {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}}
    cp = tmp_path / "course.json"
    cp.write_text(json.dumps(course), encoding="utf-8")

    # All training rows portion=out -> rank exits 1 and writes NO ranking.csv
    out_only_rows = [dict(GOOD[1], id="Q-1", same_as="", portion="out")]
    write_rows(tmp_path / "out_only.csv", out_only_rows)
    rk_dir = tmp_path / "rk_empty"
    assert run("rank", tmp_path / "out_only.csv", "--course", cp, "--out", rk_dir) == 1
    assert "no in-portion types to rank" in capsys.readouterr().err
    assert not (rk_dir / "ranking.csv").exists()

    # Earliest/only paper held out -> 0 prior training rows -> backtest exits 1 and writes NO ranking.csv or freeze
    only_paper = [dict(GOOD[0], same_as="")]
    write_rows(tmp_path / "only_paper.csv", only_paper)
    bt_dir = tmp_path / "bt_empty"
    assert run("backtest", tmp_path / "only_paper.csv", "--course", cp, "--holdout", "P", "--out", bt_dir) == 1
    assert "no training types available" in capsys.readouterr().err
    assert not (bt_dir / "ranking.csv").exists()
    assert not (bt_dir / "ranking.csv.freeze.json").exists()

    # read_ranking rejects non-increasing scores, non-decreasing tiers, and split tie blocks
    for name, body, expected_msg in (
        ("inc_score.csv", "rank,type,tier,score\n1,a,1,0.4\n2,b,2,0.6\n", "non-increasing"),
        ("dec_tier.csv", "rank,type,tier,score\n1,a,2,0.6\n2,b,1,0.4\n", "non-decreasing"),
        ("split_tie.csv", "rank,type,tier,score\n1,a,1,0.5\n2,b,2,0.5\n", "split across tiers"),
    ):
        p = tmp_path / name
        p.write_text(body, encoding="utf-8")
        capsys.readouterr()
        with pytest.raises(SystemExit) as e:
            cie.read_ranking(str(p))
        assert e.value.code == 1
        assert expected_msg in capsys.readouterr().err


# ---------------------------------------------------------------- Round 2 courtroom regression tests

def test_latex_math_quotes_and_escapes():
    """R2.1: preserve semantic LaTeX operators/relations/negations/Greek; fix apostrophe & escaped-quote C escapes."""
    # Semantic math operators, relations, negations, Greek letters must NEVER false-merge verbatim
    distinct_pairs = [
        (r"Find the derivative of $y = \sin(x)$ with respect to $x$ at the given point.",
         r"Find the derivative of $y = \tan(x)$ with respect to $x$ at the given point."),
        (r"Prove that for any invertible matrix $A$, $\det(A) \neq 0$ holds always.",
         r"Prove that for any invertible matrix $A$, $\det(A) \geq 0$ holds always."),
        (r"Evaluate $\int_0^1 f(x)\,dx$ for the given continuous function on the interval.",
         r"Evaluate $\max_0^1 f(x)\,dx$ for the given continuous function on the interval."),
        (r"Prove the trigonometric identity $\alpha + \beta = 0$ for the given triangle.",
         r"Prove the trigonometric identity $\gamma + \delta = 0$ for the given triangle."),
        (r"Explain the physical mechanism and energy spectrum of $\alpha$ decay in nuclei.",
         r"Explain the physical mechanism and energy spectrum of $\beta$ decay in nuclei."),
    ]
    for ta, tb in distinct_pairs:
        rel, _, _, _ = cie.relation(row("A", ta), row("B", tb))
        assert rel in ("near", None), f"false merge ({rel}) for {ta!r} vs {tb!r}"

    # \neq vs \geq must also trigger negation_differs
    rel, _, _, why = cie.relation(row("A", r"Show that $\det(A) \neq 0$ for every nonsingular matrix $A$."),
                                  row("B", r"Show that $\det(A) \geq 0$ for every nonsingular matrix $A$."))
    assert rel == "near" and "negation differs" in why

    # Apostrophes / prime derivatives must NOT trigger QUOTED_LIT and mangle \tan/\theta/\rho into esct/escr
    t1 = cie.normalise(r"Solve $y' = \tan(\theta) + x'$ for the curve.")[0]
    assert "tan" in t1 and "theta" in t1 and "esct" not in t1
    t2 = cie.normalise(r"Compare Ohm's law using $\rho$ and Joule's heating law.")[0]
    assert "rho" in t2 and "escr" not in t2

    # Escaped quotes inside double-quoted C strings preserve \n, and single-char C literal '\n' still works
    t3 = cie.normalise(r'printf("say \"hello\nworld\"");')[0]
    assert "hello" in t3 and "escn" in t3 and "world" in t3
    t4 = cie.normalise(r"if (ch == '\n' || ch == '\0') break;")[0]
    assert "escn" in t4 and "escnull" in t4 and "0" not in cie.normalise(r"if (ch == '\0') break;")[2]


def test_unicode_minus_decimals_superscripts_and_is_num():
    """R2.2: Unicode minus, leading decimals, superscript/subscript preservation before NFKD, binary minus, is_num('')."""
    assert cie.is_num("") is False and cie.is_num("-") is False and cie.is_num(".") is False
    assert cie.is_num("-.5") is True and cie.is_num(".25") is True

    # Unicode minus − (U+2212) must stay negative and never merge verbatim with positive
    a = row("A", "Find the value of x satisfying the linear equation x = \u22124 in detail.")
    b = row("B", "Find the value of x satisfying the linear equation x = 4 in detail.")
    assert "-4" in a["_num"] and "4" in b["_num"] and cie.relation(a, b)[0] == "template"

    # Leading decimals -.5 and .25 canonicalize to -0.5 and 0.25, never merging verbatim with 5 / 25
    assert cie.normalise("Find p = -.5 and q = .25.")[2] == ["-0.5", "0.25"]
    c = row("C", "A projectile moves with velocity -.5 m/s and height .25 m above ground.")
    d = row("D", "A projectile moves with velocity 5 m/s and height 25 m above ground.")
    e = row("E", "A projectile moves with velocity -0.5 m/s and height 0.25 m above ground.")
    assert cie.relation(c, d)[0] == "template"
    assert cie.relation(c, e)[0] == "verbatim"

    # Superscripts mapped BEFORE NFKD: 10⁻³ == 10^-3 != 10³ != 103; A⁻¹ == A^-1; 2³ != 23
    assert cie.normalise("10\u207b\u00b3")[2] == ["10", "-3"]
    assert cie.normalise("10^-3")[2] == ["10", "-3"]
    assert cie.normalise("10\u00b3")[2] == ["10", "3"]
    assert cie.normalise("103")[2] == ["103"]
    assert cie.normalise("A\u207b\u00b9")[0] == cie.normalise("A^-1")[0] == ["a", "-1"]
    assert cie.normalise("2\u00b3")[2] == ["2", "3"] and cie.normalise("23")[2] == ["23"]
    s1 = row("S1", "Calculate the carrier concentration n = 10\u207b\u00b3 per cubic meter at room temperature.")
    s2 = row("S2", "Calculate the carrier concentration n = 10\u00b3 per cubic meter at room temperature.")
    s3 = row("S3", "Calculate the carrier concentration n = 10^-3 per cubic meter at room temperature.")
    assert cie.relation(s1, s2)[0] == "template"
    assert cie.relation(s1, s3)[0] == "verbatim"

    # Binary minus x-4 = 0 vs x+4 = 0 never merges verbatim; x-4 == x - 4; 4-stroke stays positive
    m1 = row("M1", "Solve the polynomial equation x-4 = 0 for all real roots.")
    m2 = row("M2", "Solve the polynomial equation x+4 = 0 for all real roots.")
    m3 = row("M3", "Solve the polynomial equation x - 4 = 0 for all real roots.")
    assert cie.relation(m1, m2)[0] == "template"
    assert cie.relation(m1, m3)[0] == "verbatim"
    assert cie.normalise("4-stroke engine CIE1-2025")[2] == ["4", "1", "2025"]


def test_negation_curly_quotes_number_words_swapped_operands_and_tail():
    """R2.3: curly apostrophe, number words out of SHORT_STOP, 3-letter neg stems, swapped operands, non-ferrous, TAIL."""
    # Curly apostrophe U+2019 in can’t
    a = row("A", "Explain why a young dragon can\u2019t fly during heavy monsoon storms.")
    b = row("B", "Explain why a young dragon can fly during heavy monsoon storms.")
    assert cie.relation(a, b)[0] == "near" and "negation differs" in cie.relation(a, b)[3]

    # Number words removed from SHORT_STOP: one vs two, two vs four must not merge verbatim
    c = row("C", "Derive the one dimensional time independent wave equation for a free particle.")
    d = row("D", "Derive the two dimensional time independent wave equation for a free particle.")
    assert cie.relation(c, d)[0] == "near" and "different key word" in cie.relation(c, d)[3]
    e = row("E", "Explain the working cycle of a two stroke internal combustion engine.")
    f = row("F", "Explain the working cycle of a four stroke internal combustion engine.")
    assert cie.relation(e, f)[0] == "near" and "different key word" in cie.relation(e, f)[3]

    # 3-letter negation stems (unset/set, unmap/map, unfix/fix) caught; non-negation 3-letter words excluded
    for pos, neg in (("set", "unset"), ("map", "unmap"), ("fix", "unfix")):
        p = row("P", f"Write a C function to {pos} a specific flag bit in an integer register.")
        n = row("N", f"Write a C function to {neg} a specific flag bit in an integer register.")
        assert cie.relation(p, n)[0] == "near" and "negation differs" in cie.relation(p, n)[3]
    assert cie.negation_differs(["inlet", "valve"], ["let", "valve"]) is False
    assert cie.negation_differs(["inset", "box"], ["set", "box"]) is False

    # Swapped operands caught even when sentence is long enough to score >= 90% similarity (and with extra word)
    prefix = "Write a complete well documented modular C program using user defined recursive functions and standard input output to convert a given positive"
    s1 = row("S1", f"{prefix} decimal number to binary.")
    s2 = row("S2", f"{prefix} binary number to decimal.")
    s3 = row("S3", f"{prefix} binary number to decimal cleanly.")
    r12 = cie.relation(s1, s2)
    assert r12[1] >= 90 and r12[0] == "near" and "different key word" in r12[3]
    r13 = cie.relation(s1, s3)
    assert r13[1] >= 90 and r13[0] == "near" and "different key word" in r13[3]

    # non-ferrous vs non ferrous matches verbatim; non ferrous vs ferrous demotes via negation_differs
    nf1 = row("NF1", "Explain the properties and industrial uses of non-ferrous metals and alloys.")
    nf2 = row("NF2", "Explain the properties and industrial uses of non ferrous metals and alloys.")
    nf3 = row("NF3", "Explain the properties and industrial uses of ferrous metals and alloys.")
    assert cie.relation(nf1, nf2)[0] == "verbatim"
    assert cie.relation(nf2, nf3)[0] == "near" and "negation differs" in cie.relation(nf2, nf3)[3]

    # TAIL strips 'with the help of a neat diagram' / 'with the help of a neat sketch' symmetrically with LEAD
    t1 = row("T1", "With the help of a neat diagram, explain the working of a steam turbine.")
    t2 = row("T2", "Explain the working of a steam turbine with the help of a neat diagram.")
    assert cie.relation(t1, t2)[0] == "verbatim"


def test_match_lossless_multiset_prefilter_and_empty_tok():
    """R2.4: multiset upper-bound pre-filter never drops matrix/array pairs with low unique-token Jaccard; empty _tok guarded."""
    # Matrix pair with 16 repeated '#' tokens: unique-token Jaccard is 1/9 = 0.11 < 0.3, yet sim_masked = 32/38 = 84.2%!
    m1 = row("M1", "Compute rank alpha beta [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16]].")
    m2 = row("M2", "Obtain nullity gamma delta [[2, 3, 4, 5], [6, 7, 8, 9], [1, 2, 3, 4], [5, 6, 7, 8]].")
    # Also a 93%+ template matrix pair with unique-token Jaccard < 0.3:
    t1 = row("T1", "Matrix alpha [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [17, 18, 19, 20]].")
    t2 = row("T2", "Grid beta [[2, 3, 4, 5], [6, 7, 8, 9], [1, 2, 3, 4], [5, 6, 7, 8], [9, 1, 2, 3]].")
    assert len(m1["_set"] & m2["_set"]) / len(m1["_set"] | m2["_set"]) < 0.3
    assert len(t1["_set"] & t2["_set"]) / len(t1["_set"] | t2["_set"]) < 0.3
    pairs, _, _ = cie.match([m1, m2, t1, t2])
    assert ("M1", "M2") in pairs and pairs["M1", "M2"][0] == "near"
    assert ("T1", "T2") in pairs and pairs["T1", "T2"][2] >= 90.0

    # Empty token lists never merge
    e1, e2 = row("E1", r"$\quad$"), row("E2", r"$\qquad$")
    assert e1["_tok"] == [] and e2["_tok"] == []
    assert cie.relation(e1, e2) == (None, 0.0, 0.0, "")
    assert cie.match([e1, e2])[0] == {}


def test_mate_level_no_false_verbatim_on_zero_num_summary_or_negation():
    """R2.5: _mate_level never upgrades zero-number numericals, summary rows, or negation-differing same_as to verbatim."""
    # Zero-number numerical via same_as -> reworded (NOT verbatim!)
    tr1 = row("Q-1", "State the formula used to compute matrix eigenvalues symbolically.",
              doc="QB", source_type="qb", qtype="eig-sym", format="numerical")
    p1 = row("P-1", "Write the symbolic procedure for finding eigenvalues of a matrix.",
             doc="CIE", source_type="paper", exam_kind="CIE1", session="2026-10", q="1", part="a",
             marks="5", _marks=5.0, qtype="eig-sym", format="numerical", same_as="Q-1")
    _, links1, adj1 = cie.match([tr1, p1])
    assert cie.resolve([tr1], [p1], links1, adj1)[1]["P-1"][0] == "reworded"

    # text_quality='summary' numerical with identical numbers via same_as -> reworded (NOT verbatim!)
    tr2 = row("Q-2", "Matrix eigenvalues problem with 2 and 5.",
              doc="QB", source_type="qb", qtype="eig-num", format="numerical", text_quality="summary")
    p2 = row("P-2", "Find eigenvalues of diag(2, 5).",
             doc="CIE", source_type="paper", exam_kind="CIE1", session="2026-10", q="1", part="b",
             marks="5", _marks=5.0, qtype="eig-num", format="numerical", same_as="Q-2")
    _, links2, adj2 = cie.match([tr2, p2])
    assert cie.resolve([tr2], [p2], links2, adj2)[1]["P-2"][0] == "reworded"

    # Negation-differing numerical with identical numbers via same_as -> reworded (NOT verbatim!)
    tr3 = row("Q-3", "Check whether matrix with entries 2 and 5 is invertible.",
              doc="QB", source_type="qb", qtype="inv-num", format="numerical")
    p3 = row("P-3", "Check whether matrix with entries 2 and 5 is not invertible.",
             doc="CIE", source_type="paper", exam_kind="CIE1", session="2026-10", q="1", part="c",
             marks="5", _marks=5.0, qtype="inv-num", format="numerical", same_as="Q-3")
    _, links3, adj3 = cie.match([tr3, p3])
    assert cie.resolve([tr3], [p3], links3, adj3)[1]["P-3"][0] == "reworded"


def test_bridged_tie_block_shuffle_determinism_and_linked_paper_parts():
    """Judge Binding Order (R1.4 Probe 3) + R2.6: bridged parts in a score tie block, by_type/by_topic, and example()
    are 100% invariant to CSV row shuffling; linked paper parts never erase a known training type into miss."""
    import random

    # Two training types with IDENTICAL evidence -> IDENTICAL score & SAME score tie block!
    # A-1 (typeA, same_as reworded) and Z-1 (typeB, 100% verbatim) both from QB -> identical score & doc count.
    r_a = row("A-1", "Derive the continuity equation for steady incompressible flow.",
              doc="QB", source_type="qb", qtype="typeA", topic="fluids", format="theory")
    r_z = row("Z-1", "Explain the construction and working of a ruby laser system.",
              doc="QB", source_type="qb", qtype="typeB", topic="optics", format="theory")
    # Extra training rows to test by_type, by_topic, and same-session example() shuffle invariance
    r_t1 = row("B-2", "Describe optical fibre attenuation losses in detail.",
               doc="P2025A", source_type="paper", exam_kind="CIE1", session="2025-10",
               q="1", part="a", marks="5", _marks=5.0, qtype="fibre-loss", topic="optics", format="theory")
    r_t2 = row("B-1", "Outline optical fibre attenuation mechanisms briefly.",
               doc="P2025B", source_type="paper", exam_kind="CIE1", session="2025-10",
               q="1", part="a", marks="5", _marks=5.0, qtype="fibre-loss", topic="optics", format="theory")

    # Scored paper: P-1 bridges typeA (reworded) and typeB (verbatim) inside the exact same QB score tie block;
    # P-2 hits fibre-loss by type; P-3 hits optics by topic.
    p1 = row("P-1", "Explain the construction and working of a ruby laser system.",
             doc="CIE1-2026", source_type="paper", exam_kind="CIE1", session="2026-10",
             q="1", part="a", marks="10", _marks=10.0, qtype="typeA", format="theory", same_as="A-1")
    p2 = row("P-2", "List causes of signal power drop in silica glass cables.",
             doc="CIE1-2026", source_type="paper", exam_kind="CIE1", session="2026-10",
             q="1", part="b", marks="5", _marks=5.0, qtype="fibre-loss", topic="optics", format="theory")
    p3 = row("P-3", "Explain graded index acceptance cone geometry.",
             doc="CIE1-2026", source_type="paper", exam_kind="CIE1", session="2026-10",
             q="2", part="a", marks="5", _marks=5.0, qtype="new-optics", topic="optics", format="theory")

    all_rows = [r_a, r_z, r_t1, r_t2, p1, p2, p3]
    cfg = dict(cie.DEFAULTS, course="T", target={"exam_kind": "CIE1", "session": "2026-10"},
               default_choice=[{"compulsory": ["1", "2"], "choose": 0, "from": []}])
    P = cie.load_priors(str(PRIORS))

    def run_once(order_rows):
        rows_copy = [dict(r) for r in order_rows]
        for idx, r in enumerate(rows_copy):
            r["_i"] = idx
        M = cie.match(rows_copy)
        train = cie.training(rows_copy, "2026-10", "CIE1-2026")
        Y, _, _ = cie.yields(train, cfg["target"], P[0], cfg["prior_strength"], M[1], M[2], True)
        rk, _ = cie.rank_types(train, cfg["target"], cfg, Y, M[1], True)
        rep = cie.score_paper(rows_copy, M, cfg, P, "CIE1-2026", rk, "SC", {"file": "r", "sha256": "", "freeze": ""})
        ex_id = cie.example([r for r in train if r["qtype"] == "fibre-loss"])["id"]
        parts_sig = sorted((p["id"], p["level"], p["matched"], p["type"], p["tier"]) for p in rep["parts"])
        m = rep["metrics"]["all"]
        return parts_sig, m["verbatim_share"], m["reworded_share"], m["coverage_t1"], m["attainable"]["tier1"], ex_id

    baseline = run_once(all_rows)
    # P-1 must deterministically pick true verbatim Z-1 (typeB), and same-session example() must pick min id B-1
    assert baseline[0][0] == ("P-1", "verbatim", "Z-1", "typeB", 3)
    assert baseline[5] == "B-1"

    rng = random.Random(123)
    for _ in range(20):
        shuf = list(all_rows)
        rng.shuffle(shuf)
        assert run_once(shuf) == baseline

    # Linked paper parts (P-a known-type linked with P-b, P-c brand-new) must NOT erase P-a into 'miss'
    tr = [row("QB-1", "Define orthogonal curvilinear coordinates clearly.", doc="QB", source_type="qb", qtype="known-type")]
    pa = row("P-a", "Write the scale factors of spherical system.", doc="CIE", source_type="paper",
             exam_kind="CIE1", session="2026-10", q="1", part="a", marks="5", _marks=5.0, qtype="known-type")
    pb = row("P-b", "Unrelated wording one.", doc="CIE", source_type="paper",
             exam_kind="CIE1", session="2026-10", q="1", part="b", marks="5", _marks=5.0,
             qtype="brand-new", same_as="P-a")
    pc = row("P-c", "Unrelated wording two.", doc="CIE", source_type="paper",
             exam_kind="CIE1", session="2026-10", q="1", part="c", marks="5", _marks=5.0,
             qtype="brand-new", same_as="P-a")
    _, links_lp, adj_lp = cie.match(tr + [pa, pb, pc])
    _, hits_lp = cie.resolve(tr, [pa, pb, pc], links_lp, adj_lp)
    assert hits_lp["P-a"][:3] == ("type", "QB-1", "known-type")


# ---------------------------------------------------------------- Round 3 courtroom & Binding Order regression tests

def test_binding_order_unicode_negation_before_nfkd_and_not_neg_pairs():
    """Judge Binding Order 1 (R2.1 closure) + R2.3 hygiene: ≠ and ∉ survive NFKD intact and trigger negation_differs."""
    # Precomposed ≠ (U+2260) and decomposed =\u0338 must NEVER collapse to =
    for neq in ("\u2260", "=\u0338"):
        a = row("A", f"Prove that for any invertible square matrix A, det(A) {neq} 0 holds.")
        b = row("B", "Prove that for any invertible square matrix A, det(A) = 0 holds.")
        rel, _, _, why = cie.relation(a, b)
        assert rel == "near" and "negation differs" in why

    # Precomposed ∉ (U+2209) and decomposed ∈\u0338 must NEVER collapse to ∈
    for notin in ("\u2209", "\u2208\u0338"):
        c = row("C", f"Show that every element x {notin} S satisfies the given boundary condition.")
        d = row("D", "Show that every element x \u2208 S satisfies the given boundary condition.")
        rel, _, _, why = cie.relation(c, d)
        assert rel == "near" and "negation differs" in why

    # Judge hygiene note on NOT_NEG_PAIRS
    for w, stem in (("improve", "prove"), ("impart", "part"), ("impose", "pose"),
                    ("infix", "fix"), ("insure", "sure")):
        assert cie.negation_differs([w, "method"], [stem, "method"]) is False


def test_binding_order_subscript_negative_and_binary_minus_rules():
    """Judge Binding Order 2 (R2.2 closure): negative subscripts, algebraic/numeric binary minus, prose dashes unsigned."""
    # Negative subscript preserves sign (both Unicode x₋₁ and ASCII x_-1)
    assert cie.normalise("x\u208b\u2081")[2] == ["-1"]
    assert cie.normalise("x_-1")[2] == ["-1"]
    assert cie.normalise("x_1 - 2 = 0")[2] == ["1", "-2", "0"]

    # 2x-4 = 0 vs 2x+4 = 0, y1-2y2 = 0 vs y1+2y2 = 0, 10-4 vs 10+4 must NEVER merge verbatim
    for neg_t, pos_t in (
        ("Solve the linear equation 2x-4 = 0 for all real values of x.",
         "Solve the linear equation 2x+4 = 0 for all real values of x."),
        ("Solve the differential system y1-2y2 = 0 for the initial condition.",
         "Solve the differential system y1+2y2 = 0 for the initial condition."),
        ("Evaluate the arithmetic expression 10-4 using standard operator precedence.",
         "Evaluate the arithmetic expression 10+4 using standard operator precedence."),
    ):
        assert cie.relation(row("A", neg_t), row("B", pos_t))[0] == "template"

    # English prose dashes MUST stay unsigned; string-initial '- 4' stays signed; 4-stroke and 2025-10 stay unsigned
    assert cie.normalise("Unit - 2")[2] == ["2"]
    assert cie.normalise("Part - 1")[2] == ["1"]
    assert cie.normalise("CIE - 2")[2] == ["2"]
    assert cie.normalise("- 4")[2] == ["-4"]
    assert cie.normalise("4-stroke")[2] == ["4"]
    assert cie.normalise("2025-10")[2] == ["2025", "10"]


def test_io_encoding_csv_and_outdir_errors_no_tracebacks(tmp_path, dragon):
    """R3.1: bad UTF-8, NUL csv.Error, and OSError/FileExistsError on output paths exit cleanly (1 or 2)."""
    bad_utf8 = tmp_path / "bad_utf8.bin"
    bad_utf8.write_bytes(b"\xff\xfe\x00\x80invalid")
    assert run("validate", bad_utf8) == 1
    with pytest.raises(SystemExit) as e:
        cie.load_course(str(bad_utf8))
    assert e.value.code == 1
    with pytest.raises(SystemExit) as e:
        cie.load_priors(str(bad_utf8))
    assert e.value.code == 1
    with pytest.raises(SystemExit) as e:
        cie.read_ranking(str(bad_utf8))
    assert e.value.code == 1
    with pytest.raises(SystemExit) as e:
        cie.load_history(str(bad_utf8), "X")
    assert e.value.code == 1

    # NUL byte triggers csv.Error in Python's csv module -> clean exit 1 (never traceback)
    nul_csv = tmp_path / "nul.csv"
    nul_csv.write_bytes(b"id,doc,source_type,text\nQ-1,QB,qb,hello\x00world\n")
    assert run("validate", nul_csv) == 1
    nul_rk = tmp_path / "nul_rk.csv"
    nul_rk.write_bytes(b"rank,type,tier,score\n1,a\x00b,1,0.5\n")
    with pytest.raises(SystemExit) as e:
        cie.read_ranking(str(nul_rk))
    assert e.value.code == 1

    # --out pointing to an existing regular file raises FileExistsError -> clean exit 2
    blocker = tmp_path / "blocker.txt"
    blocker.write_text("not a dir", encoding="utf-8")
    assert run("gaps", dragon / "ledger.csv", "--out", blocker) == 2
    assert run("match", dragon / "ledger.csv", "--out", blocker) == 2

    # Writing to a directory path fails cleanly with exit 2
    d = tmp_path / "adir"
    d.mkdir()
    for fn in (lambda: cie.write_csv(str(d), ["a"], [["1"]]),
               lambda: cie.write_json(str(d), {"a": 1}),
               lambda: cie.write_md(str(d), ["hi"])):
        with pytest.raises(SystemExit) as e:
            fn()
        assert e.value.code == 2


def test_huge_json_integers_fail_cleanly_without_overflow(tmp_path):
    """R3.2: 10**400 in course.json, priors.json, or history.jsonl exits 1 cleanly instead of raising OverflowError."""
    huge = "1" + "0" * 400
    base = '{"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}, '
    for i, field in enumerate((
        f'"half_life_years": {huge}',
        f'"prior_strength": {huge}',
        f'"hint_cap": {huge}',
        f'"uncertain_weight": {huge}',
        f'"tier_shares": [0.5, {huge}]',
    )):
        cp = tmp_path / f"huge_c_{i}.json"
        cp.write_text(base + field + "}", encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(cp))
        assert e.value.code == 1

    pp = tmp_path / "huge_p.json"
    pp.write_text('{"yields": {"qb": {"pi0": ' + huge + '}}}', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cie.load_priors(str(pp))
    assert e.value.code == 1

    hp = tmp_path / "huge_h.jsonl"
    hp.write_text('{"doc": "P1", "session": "2025-10", "yields_this_paper": {"qb": [' + huge + ', 1]}}\n',
                  encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cie.load_history(str(hp), "X")
    assert e.value.code == 1


def test_freeze_bom_and_score_missing_ranking_safety(tmp_path, dragon, ranked, capsys):
    """R3.3: UTF-8 BOM in .freeze.json passes verify; corrupt/dir freeze & missing --ranking exit cleanly."""
    rk = tmp_path / "ranking.csv"
    shutil.copy(ranked / "ranking.csv", rk)
    assert run("freeze", rk) == 0
    # Rewrite .freeze.json with a UTF-8 BOM (as Windows tools often do) -> must still verify OK!
    fz = tmp_path / "ranking.csv.freeze.json"
    fz.write_bytes(b"\xef\xbb\xbf" + fz.read_bytes())
    assert cie.check_freeze(str(rk)) == "ok"
    assert run("freeze", "--verify", rk) == 0
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc") == 0

    # Corrupt non-UTF-8 freeze file -> mismatch (exit 1), no traceback
    fz.write_bytes(b"\xff\xfe\x80")
    assert cie.check_freeze(str(rk)) == "mismatch"
    assert run("freeze", "--verify", rk) == 1

    # Directory in place of .freeze.json -> clean exit 2
    rk2 = tmp_path / "rk2.csv"
    shutil.copy(ranked / "ranking.csv", rk2)
    (tmp_path / "rk2.csv.freeze.json").mkdir()
    assert run("freeze", "--verify", rk2) == 2
    assert run("freeze", rk2) == 2

    # score with missing --ranking (even if an orphan .freeze.json exists!) -> clean exit 2, no absent-freeze warning
    missing = tmp_path / "missing.csv"
    (tmp_path / "missing.csv.freeze.json").write_text('{"sha256": "abc"}', encoding="utf-8")
    capsys.readouterr()
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", missing, "--out", tmp_path / "sc2") == 2
    assert "no " not in capsys.readouterr().out


def test_ledger_duplicate_blank_headers_ctrl_chars_and_zero_mark_paper(tmp_path, capsys):
    """R3.4: reject duplicate/blank CSV headers, control chars in metadata columns, and 0-mark paper documents."""
    # Duplicate header (after stripping)
    dup_h = tmp_path / "dup_h.csv"
    dup_h.write_text("id,doc,source_type,text,marks, marks \nQ-1,QB,qb,Explain alpha.,5,10\n", encoding="utf-8")
    assert run("validate", dup_h) == 1
    assert "duplicate column 'marks'" in capsys.readouterr().out

    # Blank header column name
    blank_h = tmp_path / "blank_h.csv"
    blank_h.write_text("id,,doc,source_type,text\nQ-1,x,QB,qb,Explain alpha.\n", encoding="utf-8")
    assert run("validate", blank_h) == 1
    assert "empty column name" in capsys.readouterr().out

    # Control characters (ANSI escape / embedded newline) in metadata columns rejected; multiline text stays allowed
    ctrl_rows = [dict(GOOD[0], doc="P\x1b[31m"), dict(GOOD[1], same_as="")]
    write_rows(tmp_path / "ctrl_ansi.csv", ctrl_rows)
    assert run("validate", tmp_path / "ctrl_ansi.csv") == 1
    assert "control character" in capsys.readouterr().out

    ctrl_nl = [dict(GOOD[0], qtype="t1\nfake"), dict(GOOD[1], same_as="")]
    write_rows(tmp_path / "ctrl_nl.csv", ctrl_nl)
    assert run("validate", tmp_path / "ctrl_nl.csv") == 1
    assert "control character" in capsys.readouterr().out

    multiline_ok = [dict(GOOD[0], text="Line 1\nLine 2"), dict(GOOD[1])]
    write_rows(tmp_path / "multiline_ok.csv", multiline_ok)
    assert run("validate", tmp_path / "multiline_ok.csv") == 0

    # Paper document with 0 total marks rejected in validate
    zero_paper = [dict(GOOD[0], marks="0"), dict(GOOD[1])]
    write_rows(tmp_path / "zero_paper.csv", zero_paper)
    assert run("validate", tmp_path / "zero_paper.csv") == 1
    assert "total marks must be > 0" in capsys.readouterr().out


def test_course_unknown_keys_whitespace_strip_and_impossible_choice(tmp_path):
    """R3.5: reject unknown keys in course.json/target/papers/choice, strip keys & detect dups, validate choice rules."""
    base = {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}}
    bad_cfgs = [
        {**base, "half_live_years": 2.0},                                                      # typo at top level
        {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10", "extra": 1}},   # unknown target key
        {**base, "papers": {"P1": {"choices": {"choose": 1, "from": ["1"]}}}},                # typo in papers.<doc>
        {**base, "default_choice": {"compulsary": ["1"], "choose": 1, "from": ["2", "3"]}},   # typo in choice group
        {**base, "papers": {"P1": {"choice": {"choose": 1, "from": ["1"]}},
                            " P1 ": {"choice": {"choose": 1, "from": ["1"]}}}},               # dup after strip
        {**base, "default_choice": {"compulsory": [], "choose": 3, "from": ["1", "2"]}},      # choose > len(from)
        {**base, "default_choice": {"compulsory": ["1"], "choose": 1, "from": ["1", "2"]}},   # dup q in rule
        {**base, "default_choice": [{"choose": 1, "from": ["1", "2"]},
                                    {"choose": 1, "from": ["2", "3"]}]},                      # dup q across groups
    ]
    for i, cfg in enumerate(bad_cfgs):
        cp = tmp_path / f"bad_r35_{i}.json"
        cp.write_text(json.dumps(cfg), encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(cp))
        assert e.value.code == 1, f"should have rejected bad course #{i}: {cfg}"

    # Valid whitespace around string identifiers is stripped cleanly
    ws_cfg = {"course": " 26MAC11 ", "target": {"exam_kind": " CIE1 ", "session": " 2026-10 "},
              "papers": {" CIE1-2025 ": {"choice": {"compulsory": [" 1 "], "choose": 1, "from": [" 2 ", " 3 "]}}}}
    wsp = tmp_path / "ws_course.json"
    wsp.write_text(json.dumps(ws_cfg), encoding="utf-8")
    loaded = cie.load_course(str(wsp))
    assert loaded["course"] == "26MAC11"
    assert loaded["target"] == {"exam_kind": "CIE1", "session": "2026-10"}
    assert "CIE1-2025" in loaded["papers"]
    assert loaded["papers"]["CIE1-2025"]["choice"] == [{"compulsory": ["1"], "choose": 1, "from": ["2", "3"]}]


def test_ranking_strict_csv_ascii_contiguous_tier1_and_min_drills(tmp_path, dragon):
    """R3.6: read_ranking enforces strict CSV headers/cols, ASCII digits, contiguous 1..N, rank 1 Tier 1; gaps --min-drills >= 1."""
    # Stripped headers succeed
    ok_rk = tmp_path / "ok_rk.csv"
    ok_rk.write_text(" rank , type , tier , score \n1,a,1,0.6\n2,b,2,0.4\n", encoding="utf-8")
    assert [t["type"] for t in cie.read_ranking(str(ok_rk))] == ["a", "b"]

    bad_rankings = [
        ("dup_hdr.csv", "rank,type,tier,score,score\n1,a,1,0.6,0.5\n"),
        ("blank_hdr.csv", "rank,,type,tier,score\n1,x,a,1,0.6\n"),
        ("extra_col.csv", "rank,type,tier,score\n1,a,1,0.6,extra\n"),
        ("short_row.csv", "rank,type,tier,score\n1,a,1\n"),
        ("unicode_digit.csv", "rank,type,tier,score\n\uff11,a,1,0.6\n"),
        ("underscore_rank.csv", "rank,type,tier,score\n1_0,a,1,0.6\n"),
        ("underscore_score.csv", "rank,type,tier,score\n1,a,1,0.5_0\n"),
        ("non_contig.csv", "rank,type,tier,score\n1,a,1,0.6\n3,b,2,0.4\n"),
        ("starts_tier2.csv", "rank,type,tier,score\n1,a,2,0.6\n2,b,3,0.4\n"),
        ("ctrl_type.csv", "rank,type,tier,score\n1,\"a\nb\",1,0.6\n"),
    ]
    for name, body in bad_rankings:
        p = tmp_path / name
        p.write_text(body, encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.read_ranking(str(p))
        assert e.value.code == 1, f"should have rejected ranking {name}"

    # gaps --min-drills <= 0 exits 2 (usage error)
    assert run("gaps", dragon / "ledger.csv", "--out", tmp_path / "g0", "--min-drills", "0") == 2
    assert run("gaps", dragon / "ledger.csv", "--out", tmp_path / "gm", "--min-drills", "-3") == 2


# ---------------------------------------------------------------- Round 4 courtroom regression tests

def test_gaps_excludes_out_of_portion_practice_and_counts_merged_untyped_qb(tmp_path):
    """R4.1: portion=out QB rows cannot mask drill gaps or flip format; untyped QB merged with syllabus covers it."""
    rows = [
        dict(GOOD[0], id="P-1", qtype="drill-t", topic="t1", format="numerical", portion="in",
             text="Compute the heat flux through a composite slab of thickness 5 cm."),
        # 8 portion=out theory rows for drill-t must NOT count toward n or flip fmt to theory
        *[dict(GOOD[1], id=f"QO-{i}", doc="QB", source_type="qb", same_as="", qtype="drill-t", topic="t1",
               format="theory", portion="out", text=f"Out of portion note number {i} on composite slab topic.")
          for i in range(8)],
        # Syllabus row with qtype='syl-t', verbatim-merged with an UNTYPED in-portion QB row
        dict(GOOD[1], id="S-1", doc="SYL", source_type="syllabus", same_as="", qtype="syl-t", topic="top-syl",
             portion="in", text="Explain the working principle of a ruby laser cavity."),
        dict(GOOD[1], id="Q-UNTYPED", doc="QB", source_type="qb", same_as="", qtype="", topic="top-syl",
             portion="in", text="Explain the working principle of a ruby laser cavity."),
    ]
    write_rows(tmp_path / "gaps_r41.csv", rows)
    assert run("gaps", tmp_path / "gaps_r41.csv", "--out", tmp_path) == 0
    md = (tmp_path / "gaps.md").read_text(encoding="utf-8")
    assert "| drill-t | numerical | P | 0 | no practice item outside papers; numerical type with 0 drill(s), want 8 |" in md
    assert "0 of 1 in-portion syllabus lines have no question" in md


def test_profile_provenance_complete_values_and_corrupt_json(dragon, ranked, tmp_path, capsys):
    """R4.2: compare actual prior values (no path false-positive; catches in-place mutation), check all config/training
    fields, and warn on unreadable or invalid sibling profile.json."""
    rk = tmp_path / "ranking.csv"
    prof_p = tmp_path / "profile.json"
    shutil.copy(ranked / "ranking.csv", rk)
    shutil.copy(ranked / "profile.json", prof_p)
    assert run("freeze", rk) == 0

    # Different path to IDENTICAL priors values -> ZERO provenance warnings (no path false-positive!)
    same_priors = tmp_path / "copied_priors.json"
    shutil.copy(PRIORS, same_priors)
    capsys.readouterr()
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_ok", "--priors", same_priors) == 0
    assert capsys.readouterr().err == ""
    assert "provenance_warnings" not in read_json(tmp_path / "sc_ok" / "scorecard.json")

    # Mutate same_priors IN PLACE (same path string, changed qb pi0) -> MUST catch priors mismatch!
    pdata = read_json(same_priors)
    pdata["yields"]["qb"]["pi0"] = 0.25
    same_priors.write_text(json.dumps(pdata), encoding="utf-8")
    # Update profile.json's path string to match same_priors so ONLY value comparison catches the mutation
    prof = read_json(prof_p)
    prof["priors"] = str(same_priors)
    prof_p.write_text(json.dumps(prof), encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_mut", "--priors", same_priors) == 0
    warns_mut = read_json(tmp_path / "sc_mut" / "scorecard.json").get("provenance_warnings", [])
    assert any("priors mismatch" in w and "qb" in w for w in warns_mut)

    # Mismatched course, target, training, and hyperparameters all produce explicit warnings
    prof_bad = read_json(ranked / "profile.json")
    prof_bad["course"] = "OTHER-COURSE"
    prof_bad["target"] = {"exam_kind": "CIE2", "session": "2026-12"}
    prof_bad["training"] = {"rows": 1, "documents": ["QB"]}
    prof_bad["half_life_years"] = 5.0
    prof_bad["prior_strength"] = 10
    prof_bad["tier_shares"] = [0.4, 0.8]
    prof_bad["hint_cap"] = 10
    prof_bad["uncertain_weight"] = 0.25
    prof_p.write_text(json.dumps(prof_bad), encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_cfg") == 0
    warns_cfg = read_json(tmp_path / "sc_cfg" / "scorecard.json").get("provenance_warnings", [])
    for key in ("course mismatch", "target mismatch", "training mismatch", "half_life_years mismatch",
                "prior_strength mismatch", "tier_shares mismatch", "hint_cap mismatch", "uncertain_weight mismatch"):
        assert any(key in w for w in warns_cfg), f"missing warning for {key} in {warns_cfg}"

    # Corrupt JSON and non-dict sibling profile.json must warn instead of silently returning []
    prof_p.write_text("{corrupt json", encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_corrupt") == 0
    assert any("unreadable sibling profile.json" in w
               for w in read_json(tmp_path / "sc_corrupt" / "scorecard.json").get("provenance_warnings", []))

    prof_p.write_text("[1, 2, 3]", encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_nondict") == 0
    assert any("invalid sibling profile.json" in w
               for w in read_json(tmp_path / "sc_nondict" / "scorecard.json").get("provenance_warnings", []))

    # Judge Binding Order (R4.2 closure): huge JSON integers (10**400) and overflow (1e309) in sibling profile.json
    # must emit clean provenance warnings instead of crashing score with OverflowError!
    huge = 10 ** 400
    prof_ovf = read_json(ranked / "profile.json")
    prof_ovf["half_life_years"] = huge
    prof_ovf["tier_shares"] = [0.5, huge]
    prof_ovf["yields"]["qb"]["prior"] = huge
    raw_ovf = json.dumps(prof_ovf).replace('"prior_strength": 4.0', '"prior_strength": 1e309')
    prof_p.write_text(raw_ovf, encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", tmp_path / "sc_ovf") == 0
    warns_ovf = read_json(tmp_path / "sc_ovf" / "scorecard.json").get("provenance_warnings", [])
    for key in ("half_life_years mismatch", "prior_strength mismatch", "tier_shares mismatch", "priors mismatch"):
        assert any(key in w for w in warns_ovf), f"missing warning for {key} in {warns_ovf}"


def test_mock_deterministic_slot_order_disjoint_ranking_and_no_out_leak(dragon, ranked, tmp_path, capsys):
    """R4.3: mock is CSV-order invariant (natural Q/part sort), guards disjoint/unknown rankings, and prevents portion=out leaks."""
    import random
    # Shuffling ledger CSV produces byte-for-byte identical mock_blueprint.csv
    orig_rows = read_csv(dragon / "pre exam ledger.csv")
    assert run("mock", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--ranking",
               ranked / "ranking.csv", "--out", tmp_path / "m_orig") == 0
    base_bytes = (tmp_path / "m_orig" / "mock_blueprint.csv").read_bytes()
    # Verify slot 3b (portion=out, stale unit=3 in CIE1-2025) now emits hoard-assay-method's in-portion unit '2'
    base_mock = read_csv(tmp_path / "m_orig" / "mock_blueprint.csv")
    assert base_mock[-1]["q"] == "3" and base_mock[-1]["part"] == "b"
    assert base_mock[-1]["type"] == "hoard-assay-method" and base_mock[-1]["unit"] == "2"

    rng = random.Random(77)
    shuf_rows = list(orig_rows)
    rng.shuffle(shuf_rows)
    write_rows(tmp_path / "shuf_ledger.csv", shuf_rows)
    assert run("mock", tmp_path / "shuf_ledger.csv", "--course", dragon / "course.json", "--ranking",
               ranked / "ranking.csv", "--out", tmp_path / "m_shuf") == 0
    assert (tmp_path / "m_shuf" / "mock_blueprint.csv").read_bytes() == base_bytes

    # Natural sort order: Q2 sorts before Q10, and in-portion row is chosen as example over out-of-portion paper row
    nat_rows = [
        dict(GOOD[0], id="P-10a", doc="P1", exam_kind="CIE1", session="2025-10", q="10", part="a", marks="5",
             qtype="t-mix", unit="2", portion="out", text="Out of portion old paper wording."),
        dict(GOOD[0], id="P-2a", doc="P1", exam_kind="CIE1", session="2025-10", q="2", part="a", marks="5",
             qtype="t-ok", unit="1", portion="in", text="In portion Q2 wording."),
        dict(GOOD[1], id="Q-IN", doc="QB", source_type="qb", same_as="", qtype="t-mix", unit="1", portion="in",
             text="In portion QB wording for t-mix."),
    ]
    write_rows(tmp_path / "nat.csv", nat_rows)
    nat_course = tmp_path / "nat_c.json"
    nat_course.write_text(json.dumps({"course": "N", "target": {"exam_kind": "CIE1", "session": "2026-10"}}),
                          encoding="utf-8")
    nat_rk = tmp_path / "nat_rk.csv"
    nat_rk.write_text("rank,type,tier,score\n1,t-mix,1,0.7\n2,t-ok,1,0.5\n", encoding="utf-8")
    assert run("mock", tmp_path / "nat.csv", "--course", nat_course, "--ranking", nat_rk, "--out", tmp_path / "m_nat") == 0
    nat_mock = read_csv(tmp_path / "m_nat" / "mock_blueprint.csv")
    assert [r["q"] for r in nat_mock] == ["2", "10"]
    mix_row = [r for r in nat_mock if r["type"] == "t-mix"][0]
    assert mix_row["example_id"] == "Q-IN" and "In portion QB" in mix_row["example_text"]

    # Completely disjoint ranking (0 overlap with train) fails with exit 1
    disjoint_rk = tmp_path / "disjoint.csv"
    disjoint_rk.write_text("rank,type,tier,score\n1,totally-wrong-course-type,1,0.8\n", encoding="utf-8")
    assert run("mock", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--ranking",
               disjoint_rk, "--out", tmp_path / "m_dis") == 1

    # Partial unknown type in ranking warns to stderr while still completing
    partial_rk = tmp_path / "partial.csv"
    partial_rk.write_text("rank,type,tier,score\n1,hoard-assay-method,1,0.8\n2,ghost-type,2,0.5\n", encoding="utf-8")
    capsys.readouterr()
    assert run("mock", dragon / "pre exam ledger.csv", "--course", dragon / "course.json", "--ranking",
               partial_rk, "--out", tmp_path / "m_part") == 0
    assert "not found in training data" in capsys.readouterr().err


def test_ledger_nonpaper_exam_kind_error_mixed_session_warning_and_empty_dup_paper(tmp_path, capsys):
    """R4.4 + Judge R3 cleanup: non-paper exam_kind fails exit 1; non-paper mixed session warns; dup empty paper key fails."""
    # Non-paper row setting exam_kind fails validation (exit 1)
    bad_ek = [dict(GOOD[0]), dict(GOOD[1], exam_kind="CIE1")]
    write_rows(tmp_path / "bad_ek.csv", bad_ek)
    assert run("validate", tmp_path / "bad_ek.csv") == 1
    assert "must not set exam_kind" in capsys.readouterr().out

    # Non-paper doc with mixed sessions (both dated+dated and undated+dated) exits 0 with warning
    mix_se = [
        dict(GOOD[0]),
        dict(GOOD[1], id="S-1", doc="SYL", source_type="syllabus", session="2026-09", same_as="", text="Unit A."),
        dict(GOOD[1], id="S-2", doc="SYL", source_type="syllabus", session="2026-10", same_as="", text="Unit B."),
        dict(GOOD[1], id="Q-2", doc="QB", source_type="qb", session="2026-10", same_as="", text="Dated QB row."),
        dict(GOOD[1], id="Q-1", doc="QB", source_type="qb", session="", same_as="", text="Undated QB row."),
    ]
    write_rows(tmp_path / "mix_se.csv", mix_se)
    assert run("validate", tmp_path / "mix_se.csv") == 0
    out = capsys.readouterr().out
    assert "doc 'SYL' has mixed session values (2026-09, 2026-10)" in out
    assert "doc 'QB' has mixed session values ((undated), 2026-10)" in out

    # Judge cleanup #2: {"P1": {}, " P1 ": {"choice": ...}} caught as duplicate stripped paper key
    dup_empty = {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"},
                 "papers": {"P1": {}, " P1 ": {"choice": {"choose": 1, "from": ["1"]}}}}
    cp = tmp_path / "dup_empty_p.json"
    cp.write_text(json.dumps(dup_empty), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cie.load_course(str(cp))
    assert e.value.code == 1


def test_score_history_jsonl_missing_trailing_newline(dragon, ranked, tmp_path):
    """R4.5: appending to a history.jsonl lacking a trailing newline inserts one so JSONL stays valid."""
    rk = tmp_path / "ranking.csv"
    shutil.copy(ranked / "ranking.csv", rk)
    assert run("freeze", rk) == 0
    out = tmp_path / "sc_nl"
    out.mkdir()
    course_name = read_json(dragon / "course.json")["course"]
    first_line = json.dumps({"course": course_name, "doc": "CIE2-2025", "session": "2025-11",
                             "in_portion_only": True, "yields_this_paper": {"qb": [3, 2]}})
    # Write WITHOUT trailing newline!
    (out / "history.jsonl").write_text(first_line, encoding="utf-8")
    assert run("score", dragon / "ledger.csv", "--course", dragon / "course.json", "--actual", "CIE1-2026",
               "--ranking", rk, "--out", out) == 0
    lines = (out / "history.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    loaded = cie.load_history(str(out / "history.jsonl"), course_name)
    assert [c["doc"] for c in loaded] == ["CIE2-2025", "CIE1-2026"]


def test_write_report_prints_verdict_on_baseline_win_and_table_gfm_escaping(tmp_path, capsys):
    """R4.6: stdout includes both baseline-win warning and full Verdict; table() escapes headers and \\|x\\| cleanly."""
    capsys.readouterr()
    assert run("backtest", FIX / "basilisk" / "ledger.csv", "--course", FIX / "basilisk" / "course.json",
               "--holdout", "CIE1-2025", "--out", tmp_path / "bsk") == 0
    out = capsys.readouterr().out
    assert "A simpler order beat the v2 ranking" in out
    assert "Verdict (backtest of CIE1-2025: 1 held-out paper" in out

    # GFM table escaping: header pipe escaped, LaTeX norm \|x\| -> \\\|x\\\| (odd backslashes before every |)
    tbl = cie.table(["Col|1", "Norm\nVal"], [[r"\|x\|", "a|b\nc"]])
    assert tbl[0] == r"| Col\|1 | Norm Val |"
    assert tbl[2] == r"| \\\|x\\\| | a\|b c |"


# ---------------------------------------------------------------- Round 6 regression tests (M1-M4)

def test_signal_session_grouping_and_no_fixed_fading_contradiction():
    """R6.3 (kills M1): signal() groups by distinct session, requires >=3 sessions, and never emits 'fixed, fading'."""
    def rs_for(*docs):
        return [{"doc": d} for d in docs]

    # Fewer than 3 distinct sessions -> insufficient data even with 4 papers across 2 multi-section sittings
    two_sess = [("2024-10", "P24-A"), ("2024-10", "P24-B"), ("2025-10", "P25-A"), ("2025-10", "P25-B")]
    assert cie.signal(rs_for("P24-A", "P25-A"), two_sess) == "insufficient data"
    assert cie.signal(rs_for("P24-A"), [("2024-10", "P24"), ("2025-10", "P25")]) == "insufficient data"

    # 3 distinct sessions: fixed, fading, new, middle-only (""), 2-of-3 (""), absent ("")
    three = [("2023-10", "P23"), ("2024-10", "P24"), ("2025-10", "P25")]
    assert cie.signal(rs_for("P23", "P24", "P25"), three) == "fixed"
    assert cie.signal(rs_for("P23"), three) == "fading"
    assert cie.signal(rs_for("P25"), three) == "new"
    assert cie.signal(rs_for("P24"), three) == ""
    assert cie.signal(rs_for("P23", "P24"), three) == ""
    assert cie.signal(rs_for("P24", "P25"), three) == ""
    assert cie.signal(rs_for("QB1"), three) == ""

    # 5/7 sessions (>= 70%) but absent in last 2 -> 'fading' ONLY, never contradictory 'fixed, fading'
    seven = [(f"202{i}-10", f"P{i}") for i in range(7)]
    assert cie.signal(rs_for("P0", "P1", "P2", "P3", "P4"), seven) == "fading"
    assert cie.signal(rs_for("P0", "P1", "P2", "P3", "P5"), seven) == "fixed"  # 5/7 and present in penult

    # Same-session multi-section papers count as one sitting (doc-id order cannot forge 'fading' or break 'new')
    multi = [("2024-10", "P24"), ("2025-10", "P25"), ("2026-10", "P26-A"), ("2026-10", "P26-B")]
    assert cie.signal(rs_for("P26-A"), multi) == "new"
    assert cie.signal(rs_for("P26-B"), multi) == "new"
    assert cie.signal(rs_for("P25"), multi) == ""  # NOT 'fading' (absent in only 1 sitting after 2025-10)
    assert cie.signal(rs_for("P24"), multi) == "fading"
    assert cie.signal(rs_for("P24", "P25", "P26-A"), multi) == "fixed"

    # ranking_md uses distinct session count for the < 3 sessions note
    cfg = {"course": "X", "target": {"exam_kind": "CIE1", "session": "2026-10"}, "tier_shares": [0.55, 0.85],
           "prior_strength": 6.0, "half_life_years": 2.0}
    train_2s = [row(f"P-{i}", f"Q{i}.", doc=d, source_type="paper", exam_kind="CIE1", session=s, q="1", marks="5")
                for i, (s, d) in enumerate(two_sess)]
    md = "\n".join(cie.ranking_md(cfg, cfg["target"], [], [], {}, [], [], train_2s, "priors.json", ""))
    assert "need at least 3 past CIE1 sessions; this ledger has 2." in md


def test_bridged_part_solver_hit_prob_str_guard_and_fast_hypergeom_mc():
    """R6.4 (kills M2 & M3): bare-str guard, _hit_prob(r=0..3), exact bridged-part solver vs brute force, fast MC."""
    import itertools
    import math

    # Bare string block raises TypeError instead of silently iterating characters
    with pytest.raises(TypeError):
        cie._budget_split(["type-a", "type-b"], 1)
    with pytest.raises(TypeError):
        cie.weights(["type-a", "type-b"], 1)

    # _hit_prob exactness across r=0, 1, 2, 3 and guaranteed-hit k > B - r
    assert cie._hit_prob(6, 2, 0) == 0.0
    assert cie._hit_prob(6, 0, 2) == 0.0
    assert cie._hit_prob(5, 4, 2) == 1.0
    assert cie._hit_prob(5, 3, 3) == 1.0
    assert cie._hit_prob(10, 3, 1) == pytest.approx(0.3)
    assert cie._hit_prob(6, 2, 2) == pytest.approx(1.0 - math.comb(4, 2) / math.comb(6, 2))
    assert cie._hit_prob(7, 2, 3) == pytest.approx(1.0 - math.comb(4, 2) / math.comb(7, 2))

    # Bridged parts inside a cut tie block: verify exact match against brute-force C(B, k) enumeration
    # Exercises: compulsory bridged part, optional choose-1-of-2 with shared bridged types (kills M2/M3),
    # c >= len(F) group, and not-gparts fixed-only group.
    parts = [
        {"id": "p1", "q": "1", "marks": 5, "level": "verbatim", "type": "t1"},
        {"id": "p2a", "q": "2", "marks": 10, "level": "reworded", "type": "t1"},
        {"id": "p2b", "q": "2", "marks": 4, "level": "type", "type": "t3"},
        {"id": "p2f", "q": "2", "marks": 2, "level": "verbatim", "type": "f1"},
        {"id": "p3a", "q": "3", "marks": 9, "level": "reworded", "type": "t2"},
        {"id": "p3b", "q": "3", "marks": 6, "level": "type", "type": "t4"},
        {"id": "p4", "q": "4", "marks": 7, "level": "reworded", "type": "t1"},
        {"id": "p5", "q": "5", "marks": 3, "level": "type", "type": "t4"},
        {"id": "p6", "q": "6", "marks": 8, "level": "verbatim", "type": "f1"},
        {"id": "p7", "q": "7", "marks": 4, "level": "miss", "type": "m1"},
    ]
    part_types = {
        "p1": frozenset({"t1", "t2"}),
        "p2a": frozenset({"t1", "t2"}),
        "p2b": frozenset({"t3"}),
        "p2f": frozenset({"f1"}),
        "p3a": frozenset({"t2", "t3"}),
        "p3b": frozenset({"t4"}),
        "p4": frozenset({"t1", "t4"}),
        "p5": frozenset({"t4"}),
        "p6": frozenset({"f1"}),
        "p7": frozenset({"m1"}),
    }
    rule = [
        {"compulsory": ["1"], "choose": 1, "from": ["2", "3"]},
        {"compulsory": [], "choose": 2, "from": ["4", "5"]},  # c >= len(F)
        {"compulsory": [], "choose": 1, "from": ["6", "7"]},  # not gparts (fixed only)
    ]
    cut = ["t1", "t2", "t3", "t4", "u1", "u2"]
    orders = {"v2": [["f1"], cut]}
    res = cie.evaluate(parts, rule, "", orders, n1=3, n12=4, part_types=part_types)

    # Brute-force reference over all C(6, 2) = 15 subsets for n1=3 (k=2) and C(6, 3) = 20 for n12=4 (k=3)
    total_m = sum(p["marks"] for p in parts)
    for k, cov_got, att_got in (
        (2, res["methods"]["v2"]["coverage_t1"], res["methods"]["v2"]["attainable_t1"]),
        (3, res["methods"]["v2"]["coverage_t12"], res["methods"]["v2"]["attainable_t12"]),
    ):
        subsets = list(itertools.combinations(cut, k))
        cov_sum, att_sum = 0.0, 0.0
        for sub in subsets:
            studied = {"f1"} | set(sub)
            by_q = {str(i): 0.0 for i in range(1, 8)}
            c_m = 0.0
            for p in parts:
                if p["level"] in cie.COVERED and (part_types[p["id"]] & studied):
                    c_m += p["marks"]
                    by_q[p["q"]] += p["marks"]
            cov_sum += c_m / total_m
            att_sum += cie.best_of(by_q, rule)
        assert cov_got == pytest.approx(cov_sum / len(subsets), abs=1e-12)
        assert att_got == pytest.approx(att_sum / len(subsets), abs=1e-12)

    # Large-B non-scaled exact branch (denom = C(1000, 500) > 10^150, a = 4 -> exact n_states = 16)
    val_unscaled = cie._expected_top_c_parts(
        [0.0, 0.0], [(0, 10.0, {"a", "b"}), (1, 10.0, {"c", "d"})],
        ["a", "b", "c", "d"], 1, B=1000, k=500, u=996,
    )
    # P(both 0) = C(996, 500) / C(1000, 500) -> ~1/16, so E[max] = 10 * (1 - C(996, 500)/C(1000, 500))
    expected_unscaled = 10.0 * (1.0 - math.comb(996, 500) / math.comb(1000, 500))
    assert val_unscaled == pytest.approx(expected_unscaled, abs=1e-10)

    # Fast O(trials * a) hypergeometric Monte Carlo fallback for BOTH solvers (B=5000, k=2500, a=18 -> 2^18 > 100k)
    items_mc = [((1.0, 0.0) if i < 9 else (0.0, 1.0), 1) for i in range(18)]
    mc_vec = cie._expected_top_c_vectors([0.0, 0.0], items_mc, 1, B=5000, k=2500, u=4982)
    assert 4.8 <= mc_vec <= 5.8  # E[max(Bin(9,0.5), Bin(9,0.5))] ~ 5.34
    # Deterministic seeded fallback (same inputs -> identical float, independent of B/k scaling)
    assert cie._expected_top_c_vectors([0.0, 0.0], items_mc, 1, B=5000, k=2500, u=4982) == mc_vec

    act = [f"t{i}" for i in range(18)]
    gparts_mc = [(0, 1.0, {act[i], act[(i + 1) % 9]}) for i in range(9)] + [
        (1, 1.0, {act[9 + i], act[9 + ((i + 1) % 9)]}) for i in range(9)
    ]
    mc_parts = cie._expected_top_c_parts([0.0, 0.0], gparts_mc, act, 1, B=5000, k=2500, u=4982)
    assert 6.5 <= mc_parts <= 8.0  # each part hits w.p. ~0.75, E[max] ~ 7.3
    assert cie._expected_top_c_parts([0.0, 0.0], gparts_mc, act, 1, B=5000, k=2500, u=4982) == mc_parts

    # O(a) mode-anchored _hypergeom_cdf works accurately and overflow-free even at huge B=10^7, k=5*10^6
    cdf_huge = cie._hypergeom_cdf(10_000_000, 18, 5_000_000, 0, 18)
    assert len(cdf_huge) == 19 and cdf_huge[-1] == 1.0
    # At B=10^7, k=B/2, Hypergeometric(B, 18, B/2) agrees with Binomial(18, 0.5) to ~1e-6
    assert cdf_huge[9] == pytest.approx(sum(math.comb(18, i) for i in range(10)) / 2**18, abs=1e-5)


def test_provenance_history_papers_legacy_priors_and_config_boundaries(tmp_path):
    """R6.5 (kills M4): provenance history/papers/legacy-priors warnings + hint_cap=0, uncertain_weight=1, prior_strength=0, equal tier_shares."""
    rk = tmp_path / "ranking.csv"
    rk.write_text("rank,type,tier,score\n1,t1,1,0.5\n", encoding="utf-8")
    prof_path = tmp_path / "profile.json"
    cfg = {
        "course": "C1", "target": {"exam_kind": "CIE1", "session": "2026-10"},
        "half_life_years": 2.0, "prior_strength": 6.0, "tier_shares": [0.55, 0.85],
        "hint_cap": 6, "uncertain_weight": 0.6,
    }
    rep = {
        "exam_kind": "CIE1", "session": "2026-10",
        "training": {"rows": 10, "documents": 2},
        "yields": {"priors": "references/priors.json", "scorecards": 1, "earlier_papers": 2,
                   "kinds": {"qb": {"prior": 0.4}}},
    }

    # History mismatch + earlier papers mismatch + legacy path-only priors fallback (no 'yields' key in profile)
    prof_path.write_text(json.dumps({
        "course": "C1", "target": {"exam_kind": "CIE1", "session": "2026-10"},
        "training": {"rows": 10, "documents": 2},
        "priors": "custom/other_priors.json",
        "scorecards_used": 0, "papers_used": 5,
    }), encoding="utf-8")
    ws = cie.check_profile_provenance(str(rk), rep, cfg)
    assert any("priors mismatch" in w for w in ws)
    assert any("history mismatch" in w for w in ws)
    assert any("earlier papers mismatch" in w for w in ws)

    # Matching legacy profile (no 'yields' key, matching priors path, scorecards, papers) -> 0 warnings
    prof_path.write_text(json.dumps({
        "course": "C1", "target": {"exam_kind": "CIE1", "session": "2026-10"},
        "training": {"rows": 10, "documents": 2},
        "priors": "references/priors.json",
        "scorecards_used": 1, "papers_used": 2,
    }), encoding="utf-8")
    assert cie.check_profile_provenance(str(rk), rep, cfg) == []

    # Config boundary: prior_strength=0 -> exact raw yield when n>0, safe fallback to prior when n==0
    rows_y = [
        row("P1-1", "Define A.", doc="P1", source_type="paper", exam_kind="CIE1", session="2025-10", q="1", marks="5", qtype="t1"),
        row("Q-1", "Define A.", doc="QB", source_type="qb", qtype="t1"),
        row("Q-2", "Define B.", doc="QB", source_type="qb", qtype="t2"),
        row("Q-3", "Define C.", doc="QB", source_type="qb", qtype="t3"),
        row("Q-4", "Define D.", doc="QB", source_type="qb", qtype="t4"),
    ]
    for r in rows_y:
        cie.prep(r)
    _, links_y, adj_y = cie.match(rows_y)
    P = {"qb": {"pi0": 0.40, "basis": "test"}, "assignment": {"pi0": 0.50, "basis": "test"}}
    y0, _, _ = cie.yields(rows_y, {"exam_kind": "CIE1", "session": "2026-10"}, P, 0.0, links_y, adj_y, in_portion=False)
    assert y0["qb"]["N"] == 4 and y0["qb"]["H"] == 1
    assert y0["qb"]["smoothed"] == pytest.approx(0.25)  # exact raw 1/4, zero prior shrinkage
    assert y0["assignment"]["N"] == 0
    assert y0["assignment"]["smoothed"] == pytest.approx(0.50)  # N==0 safely falls back to prior

    # Config boundary: hint_cap=0 disables broad-hint dilution; uncertain_weight=1.0 disables uncertain discount
    rows_cfg = [
        row(f"H-{i}", f"Topic {i} hint.", doc="H1", source_type="hint", qtype=f"t{i}",
            portion="uncertain" if i == 0 else "in")
        for i in range(8)
    ]
    for i, r in enumerate(rows_cfg):
        r["_i"] = i
    target = {"exam_kind": "CIE1", "session": "2026-10"}
    Y_fixed = {"hint": {"smoothed": 0.5}}
    rk_dil, _ = cie.rank_types(rows_cfg, target, {"half_life_years": 2.0, "tier_shares": [0.55, 0.85],
                                                  "hint_cap": 2, "uncertain_weight": 0.6}, Y_fixed, [], True)
    rk_nodil, _ = cie.rank_types(rows_cfg, target, {"half_life_years": 2.0, "tier_shares": [0.55, 0.85],
                                                    "hint_cap": 0, "uncertain_weight": 1.0}, Y_fixed, [], True)
    sc_dil = {x["type"]: x["score"] for x in rk_dil}
    sc_nodil = {x["type"]: x["score"] for x in rk_nodil}
    assert sc_nodil["t1"] == pytest.approx(0.5)  # undiluted (8 types > cap 2 didn't dilute when hint_cap=0)
    assert sc_dil["t1"] < sc_nodil["t1"]
    assert sc_nodil["t0"] == pytest.approx(sc_nodil["t1"])  # uncertain_weight=1.0 == in-portion score
    assert sc_dil["t0"] == pytest.approx(0.6 * sc_dil["t1"])  # uncertain_weight=0.6 discounts uncertain

    # Config boundary: equal tier_shares ([0.5, 0.5] skips Tier 2; [1.0, 1.0] puts all in Tier 1)
    scores_t = [4.0, 3.0, 2.0, 1.0]  # total 10; nearest edge to 5.0 is 4.0 (dist 1 vs 7.0 dist 2)
    assert cie.tiers(scores_t, [0.5, 0.5]) == [1, 3, 3, 3]  # Tier 1: [4]; Tier 2 empty; rest Tier 3
    assert cie.tiers(scores_t, [1.0, 1.0]) == [1, 1, 1, 1]


# ---------------------------------------------------------------- Round 7 regression tests (R7.1-R7.3)

def test_undated_leak_detector_all_sources_and_monotonicity():
    """R7.1: leak & undated_only flag ANY undated source_type (lab, syllabus, notes, etc.) and are strictly monotone."""
    cfg = {
        "course": "L1", "target": {"exam_kind": "CIE1", "session": "2026-10"},
        "default_choice": [{"compulsory": [], "choose": 1, "from": ["1"]}],
        "papers": {}, "half_life_years": 2.0, "prior_strength": 4.0,
        "tier_shares": [0.55, 0.85], "hint_cap": 5.0, "uncertain_weight": 0.5,
    }
    P = cie.load_priors(str(PRIORS))
    paper = [
        row("P-1", "Write a C program to multiply two matrices.", doc="P26", source_type="paper",
            exam_kind="CIE1", session="2026-10", q="1", part="a", marks="10", qtype="mat-mul"),
        row("P-2", "Explain the Von Neumann stored program architecture.", doc="P26", source_type="paper",
            exam_kind="CIE1", session="2026-10", q="1", part="b", marks="5", qtype="von-neumann"),
    ]
    for p in paper:
        p["_marks"] = float(p["marks"])
    # Case 1: undated lab (verbatim) + undated syllabus (type hit) -> BOTH caught (15/15M undated)
    base_train = [
        row("LAB-1", "Write a C program to multiply two matrices.", doc="LAB", source_type="lab",
            session="", qtype="mat-mul"),
        row("SYL-1", "Von Neumann architecture basics.", doc="SYL", source_type="syllabus",
            session="", qtype="von-neumann"),
    ]
    rows1 = base_train + paper
    for r in rows1:
        cie.prep(r)
    M1 = cie.match(rows1)
    rk = [{"rank": 1, "type": "mat-mul", "tier": 1, "score": 0.5},
          {"rank": 2, "type": "von-neumann", "tier": 2, "score": 0.3}]
    rep1 = cie.score_paper(rows1, M1, cfg, P, "P26", rk, "Scorecard", {"file": "r", "sha256": "x", "freeze": "ok"})
    assert [x["id"] for x in rep1["leaks"]] == ["P-1"]
    assert rep1["undated_only"] == {"marks": 15, "covered_marks": 15, "parts": ["P-1", "P-2"]}
    md1 = "\n".join(cie.report_md(rep1))
    assert "15 of the 15 covered marks rest only on undated training rows" in md1

    # Case 2 (monotonicity): undated qb + adding undated syllabus/notes of the SAME item MUST NOT clear the leak!
    qb_only = [row("QB-1", "Write a C program to multiply two matrices.", doc="QB", source_type="qb",
                   session="", qtype="mat-mul")] + paper[:1]
    qb_plus_syl = qb_only + [
        row("SYL-2", "Write a C program to multiply two matrices.", doc="SYL", source_type="syllabus",
            session="", qtype="mat-mul"),
        row("N-1", "Matrix multiplication notes.", doc="NOTES", source_type="notes",
            session="", qtype="mat-mul"),
    ]
    for r in qb_only + qb_plus_syl:
        cie.prep(r)
    rep_qb = cie.score_paper(qb_only, cie.match(qb_only), cfg, P, "P26", rk[:1], "S",
                             {"file": "r", "sha256": "x", "freeze": "ok"})
    rep_mono = cie.score_paper(qb_plus_syl, cie.match(qb_plus_syl), cfg, P, "P26", rk[:1], "S",
                               {"file": "r", "sha256": "x", "freeze": "ok"})
    assert [x["id"] for x in rep_qb["leaks"]] == ["P-1"]
    assert [x["id"] for x in rep_mono["leaks"]] == ["P-1"]
    assert rep_qb["undated_only"]["marks"] == 10 and rep_mono["undated_only"]["marks"] == 10

    # Case 3: adding a genuinely DATED training row clears the leak warning
    with_dated = qb_plus_syl + [
        row("ASG-1", "Write a C program to multiply two matrices.", doc="ASG", source_type="assignment",
            session="2026-09", qtype="mat-mul"),
    ]
    for r in with_dated:
        cie.prep(r)
    rep_clean = cie.score_paper(with_dated, cie.match(with_dated), cfg, P, "P26", rk[:1], "S",
                                {"file": "r", "sha256": "x", "freeze": "ok"})
    assert rep_clean["leaks"] == []
    assert rep_clean["undated_only"]["marks"] == 0


def test_yields_skips_zero_in_portion_papers_and_applies_hint_cap():
    """R7.2 & R7.3: in_portion=True skips 0-in-portion-part earlier papers & out paper parts; hint_cap aligns yields."""
    P, _ = cie.load_priors(str(PRIORS))
    topics = ["bubblesort", "binsearch", "hashtable", "recursion", "pointers", "palindromes", "transpose",
              "circularqueue", "linkedstack", "avlbalance", "dijkstra", "filecopy", "unionstruct", "bitmasking"]
    # --- R7.2: 13 in-portion lab types + old paper P-OLD (all 3 parts portion=out) + P-NEW (1 in, 1 out) ---
    labs = [row(f"L-{i}", f"Implement {topics[i]} algorithm in C.", doc="LAB", source_type="lab",
                qtype=f"lab-{i}", portion="in") for i in range(13)]
    p_old = [row(f"PO-{i}", f"Legacy syllabus hardware {topics[i]} question.", doc="P-OLD", source_type="paper",
                 exam_kind="CIE1", session="2023-01", q=str(i + 1), marks="5", qtype=f"old-{i}", portion="out")
             for i in range(3)]
    p_new = [
        row("PN-1", f"Implement {topics[0]} algorithm in C.", doc="P-NEW", source_type="paper",
            exam_kind="CIE1", session="2025-12", q="1", marks="5", qtype="lab-0", portion="in"),
        row("PN-2", f"Implement {topics[1]} algorithm in C.", doc="P-NEW", source_type="paper",
            exam_kind="CIE1", session="2025-12", q="2", marks="5", qtype="lab-1", portion="out"),
    ]
    rows_p = labs + p_old + p_new
    for r in rows_p:
        cie.prep(r)
    _, links_p, adj_p = cie.match(rows_p)
    target = {"exam_kind": "CIE1", "session": "2026-10"}

    y_in, used_in, _ = cie.yields(rows_p, target, P, 4.0, links_p, adj_p, in_portion=True)
    assert used_in == ["P-NEW"]  # P-OLD (0 in-portion parts) skipped cleanly!
    assert (y_in["lab"]["N"], y_in["lab"]["H"]) == (13, 1)  # NOT 26 from P-OLD, NOT H=2 from out-part PN-2

    y_all, used_all, _ = cie.yields(rows_p, target, P, 4.0, links_p, adj_p, in_portion=False)
    assert used_all == ["P-OLD", "P-NEW"]
    assert (y_all["lab"]["N"], y_all["lab"]["H"]) == (26, 2)

    # --- R7.3: hint_cap effective trials in walk-forward paper_yield() AND history.jsonl pooling ---
    # 1. Single broad hint doc (14 types, 1 asked) with hint_cap=5 -> effective N=5 (not 14), no double dilution
    broad_hints = [row(f"HB-{i}", f"Explain {topics[i]} procedure thoroughly.", doc="HINT-BIG", source_type="hint",
                       qtype=f"ht-{i}", portion="in") for i in range(14)]
    p_hit1 = [row("PH-1", f"Explain {topics[0]} procedure thoroughly.", doc="P-H", source_type="paper",
                  exam_kind="CIE2", session="2025-12", q="1", marks="5", qtype="ht-0", portion="in")]
    rows_h = broad_hints + p_hit1
    for r in rows_h:
        cie.prep(r)
    _, links_h, adj_h = cie.match(rows_h)
    py_raw = cie.paper_yield(broad_hints, p_hit1, "CIE2", links_h, adj_h, in_portion=True, hint_cap=0)
    py_cap = cie.paper_yield(broad_hints, p_hit1, "CIE2", links_h, adj_h, in_portion=True, hint_cap=5)
    assert py_raw["hint"] == (14, 1)
    assert py_cap["hint"] == (5, 1)
    yh_cap, _, _ = cie.yields(rows_h, {"exam_kind": "CIE2", "session": "2026-12"}, P, 4.0, links_h, adj_h,
                              in_portion=True, hint_cap=5)
    assert (yh_cap["hint"]["N"], yh_cap["hint"]["H"]) == (5, 1)
    assert yh_cap["hint"]["smoothed"] == pytest.approx((1 + 4 * 0.60) / (5 + 4))  # 0.3778, not 0.1889
    yh_off, _, _ = cie.yields(rows_h, {"exam_kind": "CIE2", "session": "2026-12"}, P, 4.0, links_h, adj_h,
                              in_portion=True, hint_cap=0)
    assert (yh_off["hint"]["N"], yh_off["hint"]["H"]) == (14, 1)

    # 2. Two separate specific hint docs (3 types each = 6 total, each <= hint_cap=5) -> N stays 6 (neither diluted)
    two_spec = [row(f"HS1-{i}", f"Derive {topics[i]} equation.", doc="H-A", source_type="hint",
                    qtype=f"sa-{i}") for i in range(3)] + [
                row(f"HS2-{i}", f"Derive {topics[i + 3]} equation.", doc="H-B", source_type="hint",
                    qtype=f"sb-{i}") for i in range(3)]
    p_hit2 = [row("PH2-1", f"Derive {topics[0]} equation.", doc="P-H2", source_type="paper",
                  exam_kind="CIE2", session="2025-12", q="1", marks="5", qtype="sa-0"),
              row("PH2-2", f"Derive {topics[3]} equation.", doc="P-H2", source_type="paper",
                  exam_kind="CIE2", session="2025-12", q="2", marks="5", qtype="sb-0")]
    for r in two_spec + p_hit2:
        cie.prep(r)
    _, links_2, adj_2 = cie.match(two_spec + p_hit2)
    assert cie.paper_yield(two_spec, p_hit2, "CIE2", links_2, adj_2, in_portion=True, hint_cap=5)["hint"] == (6, 2)

    # 3. Lucky broad hint (H=7 > hint_cap=5) clamps N_eff = max(H, 5) = 7 so raw/smoothed never exceed 1.0
    p_hit7 = [row(f"P7-{i}", f"Explain {topics[i]} procedure thoroughly.", doc="P-H7", source_type="paper",
                  exam_kind="CIE2", session="2025-12", q=str(i + 1), marks="5", qtype=f"ht-{i}") for i in range(7)]
    for r in p_hit7:
        cie.prep(r)
    _, links_7, adj_7 = cie.match(broad_hints + p_hit7)
    assert cie.paper_yield(broad_hints, p_hit7, "CIE2", links_7, adj_7, in_portion=True, hint_cap=5)["hint"] == (7, 7)

    # 4. history.jsonl broad hint [14, 1] vs specific [5, 4] under hint_cap=5 vs hint_cap=0
    hist_c = [{"course": "C", "doc": "CIE2-2026", "session": "2026-12", "in_portion_only": True,
               "yields_this_paper": {"hint": [14, 1]}}]
    hist_p = [{"course": "P", "doc": "CIE2-2026", "session": "2026-12", "in_portion_only": True,
               "yields_this_paper": {"hint": [5, 4]}}]
    yc, _, _ = cie.yields([], {"exam_kind": "SEE", "session": "2027-01"}, P, 4.0, [], {},
                          in_portion=True, history=hist_c, hint_cap=5.0)
    yp, _, _ = cie.yields([], {"exam_kind": "SEE", "session": "2027-01"}, P, 4.0, [], {},
                          in_portion=True, history=hist_p, hint_cap=5.0)
    yc0, _, _ = cie.yields([], {"exam_kind": "SEE", "session": "2027-01"}, P, 4.0, [], {},
                           in_portion=True, history=hist_c, hint_cap=0.0)
    assert (yc["hint"]["N"], yc["hint"]["H"]) == (5, 1)
    assert yc["hint"]["smoothed"] == pytest.approx((1 + 4 * 0.60) / 9)
    assert (yp["hint"]["N"], yp["hint"]["H"]) == (5, 4)
    assert yp["hint"]["smoothed"] == pytest.approx((4 + 4 * 0.60) / 9)
    assert (yc0["hint"]["N"], yc0["hint"]["H"]) == (14, 1)



def test_format_weights_ranking_validation_and_provenance(tmp_path):
    """Optional format_weights in course.json demotes targeted formats cleanly, validates inputs,
    records provenance in profile.json, and stays 100% backward-compatible when omitted."""
    def _row(rid, qtype, fmt, src="qb", doc="QB", portion="in", text=None):
        r = {c: "" for c in cie.COLUMNS}
        r.update(id=rid, doc=doc, source_type=src, qtype=qtype, format=fmt, portion=portion,
                 text=text or f"Sample {qtype} question text")
        r["_i"], r["_marks"] = 0, None
        cie.prep(r)
        return r

    rows = [
        _row("Q-TH", "def-a", "theory", doc="QB", text="Define orthogonal curvilinear coordinates."),
        _row("Q-TH-P", "def-a", "theory", src="model", doc="MQP1", text="State orthogonal curvilinear condition."),
        _row("Q-NUM", "calc-b", "numerical", doc="QB", text="Evaluate the Jacobian of polar coordinates."),
    ]
    _, links, _ = cie.match(rows)
    P, _ = cie.load_priors(None)
    Y = {k: {"smoothed": v["pi0"]} for k, v in P.items()}
    target = {"exam_kind": "QUIZ", "session": "2027-01"}

    cfg_default = dict(cie.DEFAULTS, course="T", target=target)
    rk_def, _ = cie.rank_types(rows, target, cfg_default, Y, links, use_portion=True)
    assert rk_def[0]["type"] == "def-a"  # higher evidence (qb + model) wins by default

    cfg_fw = dict(cfg_default, format_weights={"theory": 0.25})
    rk_fw, _ = cie.rank_types(rows, target, cfg_fw, Y, links, use_portion=True)
    by_t = {t["type"]: t for t in rk_fw}
    assert rk_fw[0]["type"] == "calc-b"  # numerical overtakes demoted theory
    assert by_t["def-a"]["score"] == pytest.approx(rk_def[0]["score"] * 0.25)
    assert "format=theory (x0.25)" in by_t["def-a"]["evidence"]
    assert "format=" not in by_t["calc-b"]["evidence"]

    # Validation rejects non-dict, unknown format, out-of-range, bool
    base = {"course": "T", "target": target}
    for bad in ("theory", {"bogus": 0.5}, {"theory": 0}, {"theory": -0.1}, {"theory": 1.5}, {"theory": True}):
        p = tmp_path / "bad_fw.json"
        p.write_text(json.dumps({**base, "format_weights": bad}), encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cie.load_course(str(p))
        assert e.value.code == 1

    # Valid course.json loads cleanly
    good = tmp_path / "good_fw.json"
    good.write_text(json.dumps({**base, "format_weights": {"theory": 0.25}}), encoding="utf-8")
    loaded = cie.load_course(str(good))
    assert loaded["format_weights"] == {"theory": 0.25}

    # Provenance check catches format_weights drift and ignores legacy profiles without the key
    prof = tmp_path / "profile.json"
    rk_file = tmp_path / "ranking.csv"
    rk_file.write_text("rank,type,tier,score\n1,a,1,0.5\n", encoding="utf-8")
    rep = {"exam_kind": "QUIZ", "session": "2027-01", "training": {"rows": 1, "documents": ["QB"]},
           "yields": {"kinds": {}, "priors": "built-in", "scorecards": [], "earlier_papers": []}}
    prof.write_text(json.dumps({"course": "T", "format_weights": {"theory": 0.25}}), encoding="utf-8")
    assert cie.check_profile_provenance(str(rk_file), rep, loaded) == []
    warns = cie.check_profile_provenance(str(rk_file), rep, dict(loaded, format_weights={}))
    assert any("format_weights mismatch" in w for w in warns)
    prof.write_text(json.dumps({"course": "T"}), encoding="utf-8")
    assert cie.check_profile_provenance(str(rk_file), rep, dict(loaded, format_weights={})) == []
