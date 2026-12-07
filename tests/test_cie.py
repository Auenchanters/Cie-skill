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
    toks, masked, nums = cie.normalise(r"Explain, with a neat sketch, the $\lambda$ = 632.8 nm line of a He-Ne "
                                       r"laser (2 marks).")
    assert toks == ["the", "632.8", "nm", "line", "of", "a", "he", "ne", "laser", "2", "marks"]
    assert masked == ["the", "#", "nm", "line", "of", "a", "he", "ne", "laser", "#", "marks"]
    assert nums == ["632.8", "2"]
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
    base = "Explain the working of a 4 stroke {} engine with a neat sketch."
    a, b = row("A", base.format("petrol")), row("B", base.format("diesel"))
    rel, sim, _, why = cie.relation(a, b)
    assert sim == pytest.approx(100 * 22 / 24, abs=1e-6)  # 12 tokens each, 11 shared: would be verbatim
    assert (rel, why) == ("near", "different key word")
    # extra words on one side only: the longer question still merges
    c = row("C", "Explain the construction and working of a 4 stroke petrol engine used in small dragon carts.")
    d = row("D", "Explain the construction and working of a 4 stroke petrol engine used in small dragon carts today.")
    assert cie.relation(c, d)[0] == "verbatim"
    # a differing word shorter than 4 letters on one side does not trigger it
    e = row("E", "Find the work done by a hot gas expanding from 2 litres to 5 litres at a constant pressure of 3 atm.")
    f = row("F", "Find the work done by a cold gas expanding from 2 litres to 5 litres at a constant pressure of 3 atm.")
    assert cie.relation(e, f)[0] == "verbatim"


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
    m = cie.evaluate(parts, rule, cie.rule_problem(rule, {"1", "2", "3"}), {"v2": ["a", "b", "c"]}, 1, 2)
    assert m["attainable"] == {"tier1": 10, "tier12": 15, "all": 22, "max": 30, "note": ""}
    # Q1 10 + best of Q2 (5) / Q3 (12) = 22, out of 15 + 15. Tier 1 = {a}: 10 + 0. Tier 1+2 = {a, b}: 10 + 5.
    any2 = [{"compulsory": [], "choose": 2, "from": ["1", "2", "3"]}]
    m = cie.evaluate(parts, any2, "", {"v2": ["a", "b", "c"]}, 1, 2)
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
    m = cie.evaluate(parts, rules, cie.rule_problem(rules, qs), {"v2": ["a", "b", "c"]}, 1, 2)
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
        ("2", "a", "type", "QB-02", "scale-armour-layers", 1),                   # same qtype, new wording
        ("2", "b", "new-numbers", "CIE1-2024-3b", "roar-decibel-numerical", 1),  # template of TUT-3 and 2024-3b
        ("3", "a", "topic", "QB-01", "flame-temperature-numerical", None),       # topic 'flame' known only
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
    assert meth["stars"]["auc"] == pytest.approx(240 / 450)       # strict: 10,20,25,25,25,25,25,25,30,30
    assert meth["bank_order"]["auc"] == pytest.approx(195 / 450)  # strict: 10,10,10,10,15,25,25,30,30,30
    # count blocks: 2 documents [flame-gland scale-armour wing-lift roar] (25 marks), 1 document [7 types incl.
    # flame-colour] (5 marks): 12.5, 18.75, 25, then 25 + 5 x 1/7 ... 6/7, then 30.
    assert meth["count"]["auc"] == pytest.approx((12.5 + 18.75 + 25 + 25 * 6 + 5 * 21 / 7 + 30) / 450)  # 251.25
    assert [meth[k]["verdict"] for k in ("stars", "bank_order", "count")] == ["ties", "wins", "ties"]
    # same budgets (4 and 7 types) for every order; count's Tier 1+2 budget cuts its 7-type block after 3
    assert meth["bank_order"]["coverage_t1"] == pytest.approx(10 / 45)
    assert meth["count"]["coverage_t12"] == pytest.approx((25 + 5 * 3 / 7) / 45)
    assert meth["count"]["attainable_t12"] == pytest.approx(15 + 10 + 5 * 3 / 7)  # Q2 15, Q1 10 + 3/7 of 1b
    assert meth["stars"]["attainable_t12"] == 25


def test_backtest_in_portion_leaks_and_misses(bt2025):
    rep = read_json(bt2025 / "backtest.json")
    ip = rep["metrics"]["in_portion"]                      # 3b (5 marks) is portion=out
    assert (ip["parts"], ip["marks"], ip["coverage_all"]) == (5, 40, pytest.approx(30 / 40))
    assert ip["methods"]["v2"]["auc"] == pytest.approx(247.5 / 400)
    assert rep["leaks"] == [{"id": "CIE1-2025-1b", "q": "1", "part": "b", "matched": "QB-06"}]
    # flame-colour (5 marks) rests only on undated QB-06; the other covered types also have a dated 2024 paper row
    assert rep["undated_only"] == {"marks": 5, "covered_marks": 30, "parts": ["CIE1-2025-1b"]}
    assert "5 of the 30 covered marks rest only on undated bank" in (bt2025 / "backtest.md").read_text(encoding="utf-8")
    assert [(p["id"], p["reason"]) for p in rep["misses"]] == [
        ("CIE1-2025-3a", "topic known, type new"), ("CIE1-2025-1b", "type in Tier 3"),
        ("CIE1-2025-3b", "type not in ledger")]


def test_backtest_report_reads(bt2025):
    md = (bt2025 / "backtest.md").read_text(encoding="utf-8")
    first = md.splitlines()[0]
    assert first.startswith("**Verdict (backtest of CIE1-2025: 1 held-out paper, 6 parts, 45 marks):**")
    assert "Tier 1 (4 types) covered 56%, Tier 1+2 (7 types) 56%" in first
    assert "Tier 1 25/30, Tier 1+2 25/30, everything 30/30" in first
    assert "ties with stars (0.533), beats bank_order (0.433), ties with count (0.558)" in first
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
    assert meth["stars"]["auc"] == pytest.approx(110 / 300)   # strict: 0,0,0,0,10,20,20,20,20,20
    assert (rep["ranking"]["tier1"], rep["ranking"]["tier12"]) == (3, 3)  # edges 0.955 and 1.155: Tier 2 empty
    assert meth["count"]["verdict"] == meth["stars"]["verdict"] == "loses"
    assert rep["undated_only"]["marks"] == 20  # both covered types exist only in the undated bank
    first = (out / "backtest.md").read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("**A simpler order beat the v2 ranking on this paper: count (area 0.410), stars "
                            "(area 0.367) vs v2 (area 0.267).")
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
        ("wing-bone-structure", 0.275, 3),                                      # QB-04 before QB-05
        ("cave-ventilation", 0.275, 3),
        ("scale-colour-camouflage", p24, 3),                                    # 2024-2b before 2024-3a
        ("dragon-sleep-cycle", p24, 3)]
    # total 6.2418. Tier 1 target 3.1209: edge after 5 types (3.3317, 0.211 away) beats edge 4 (2.7305, 0.390).
    # Tier 2 target 5.3055: edge after 9 types (5.2118, 0.094 away) beats edge 11 (5.7618, 0.456).
    total = sum(p for _, p, _ in expected)
    assert total == pytest.approx(6.2418, abs=1e-4)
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
        ("CIE1-2026-3a", "verbatim", "QB-04", 3), ("CIE1-2026-3b", "topic", "QB-03", None)]
    m = rep["metrics"]["all"]
    assert (m["coverage_all"], m["coverage_t1"], m["coverage_t12"]) == \
        pytest.approx((40 / 45, 20 / 45, 30 / 45))
    assert m["attainable"] == {"tier1": 20, "tier12": 30, "all": 30, "max": 30, "note": ""}
    meth = m["methods"]  # 13 types, budgets 2,3,4,6,7,8,10,11,12,13
    # v2: 5, 10, 10, 20, 20, 30, then budget 10 takes 1 of the [wing-bone cave] tie (0.5 x 10), 40, 40, 40
    assert meth["v2"]["auc"] == pytest.approx(250 / 450)
    assert meth["stars"]["auc"] == pytest.approx(235 / 450)
    assert meth["bank_order"]["auc"] == pytest.approx(250 / 450)
    # count blocks: 3 docs [scale-armour wing-lift roar] (5 marks), 2 docs [flame-gland hoard flame-colour
    # flame-temp] (15), 1 doc [6 types] (20): 10/3, 5, 35/4, 65/4, 20, 70/3, 30, 100/3, 110/3, 40 = 650/3
    assert meth["count"]["auc"] == pytest.approx(650 / 3 / 450)
    assert meth["count"]["coverage_t1"] == pytest.approx(12.5 / 45)       # 5 + 2/4 of 15 at a budget of 5
    assert meth["count"]["attainable_t1"] == pytest.approx(12.5)          # Q1 7.5 + Q2 5
    assert [meth[k]["verdict"] for k in ("stars", "bank_order", "count")] == ["wins", "ties", "wins"]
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
            dict(GOOD[1], id="S-1", doc="SYL", source_type="syllabus", same_as="", topic="x", text="Topic x."),
            dict(GOOD[1], id="S-2", doc="SYL", source_type="syllabus", same_as="", topic="lava", text="Lava flows."),
            dict(GOOD[1], id="S-3", doc="SYL", source_type="syllabus", same_as="", topic="", text="Untagged line.")]
    write_rows(tmp_path / "l.csv", rows)
    assert run("gaps", tmp_path / "l.csv", "--out", tmp_path, "--min-drills", "3") == 0
    md = (tmp_path / "gaps.md").read_text(encoding="utf-8")
    assert "1 of 3 in-portion syllabus lines have no question" in md
    assert "| S-2 | lava | Lava flows. |" in md and "1 syllabus row(s) have no topic" in md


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
