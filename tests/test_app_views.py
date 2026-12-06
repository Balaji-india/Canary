"""Demo frontend, Part 2: the page views (app/views.py). Fast, on a made-up repository in tmp_path.

H9: every value a view shows equals the key it names in its file, and carries a non-empty source. The spies of Part 1
(open, sqlite, folder listing, socket) are run again over the views. Nothing blind or per-run reaches a view.
Design: docs/plans/demo_frontend.md (sections 2, 6 and 8; changes C6 and C7).
"""
from __future__ import annotations

import ast
import builtins
import glob
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import app.loader
import app.views
from app import loader, views
from tests import app_fixtures as fx

REPO = Path(loader.__file__).resolve().parents[1]
FILE_OF = {rel: name for name, rel in loader.ALLOWLIST.items()}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    """The made-up repository, built once; tests only read it."""
    return fx.build_page_root(tmp_path_factory.mktemp("views") / "repo")


@pytest.fixture(scope="module")
def all_views(root):
    return {name: build(root) for name, build in views.PAGES.items()}


def fixture_value(file: str, key: tuple):
    """The value at `key` in the made-up file, looked up independently of app.views."""
    name = FILE_OF[file]
    value = fx.page_catalog() if name == "bug_catalog" else fx.page_documents()[name]
    for part in key:
        value = value[part]
    return value


# ---- H9 ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("page", sorted(views.PAGES))
def test_every_shown_value_equals_its_source_key_and_has_a_source(page, all_views):
    shown = views.numbers(all_views[page])
    assert shown
    for num in shown:
        assert num.file in FILE_OF, num
        assert num.source.startswith(f"{num.file} -> ") and len(num.source) > len(num.file) + 4, num
        assert num.value == fixture_value(num.file, num.key), num
        assert num.label.strip(), num


def walk(view):
    """Every item of a view that is shown as a unit (Num, Rate, Estimate, Gate, Table, Image)."""
    if isinstance(view, dict):
        for v in view.values():
            yield from walk(v)
    elif isinstance(view, (list, tuple)):
        for v in view:
            yield from walk(v)
    elif not isinstance(view, str):
        yield view


@pytest.mark.parametrize("page", sorted(views.PAGES))
def test_rates_are_k_of_n_with_the_files_interval_and_one_file_per_item(page, all_views):
    for item in walk(all_views[page]):
        if isinstance(item, views.Table):
            assert item.source.strip() and item.rows
            cells = [c for row in item.rows for c in row if not isinstance(c, str)]
            items = cells
        else:
            items = [item]
        for unit in items:
            files = {p.file for p in unit.parts()}
            assert len(files) <= 1, unit  # a caption names one file
            if isinstance(unit, views.Rate):
                assert unit.text == f"{fmt(unit.k.value)} of {fmt(unit.n.value)}"
                low, high = fixture_value(unit.interval.file, unit.interval.key)
                assert unit.interval_text.endswith(f"{low:.3f} to {high:.3f}") and unit.interval_name
                assert unit.point.key[:-1] == unit.k.key[:-1] == unit.n.key[:-1] == unit.interval.key[:-1]


def fmt(value):
    return str(value)


def test_rq1_view_shows_the_aggregates_and_skeptic_b_beside_a(all_views):
    """Part 3a (P5): the assertions of Part 2 on the new layout. Skeptic A is shown once, from rq1_skeptic_a.json,
    beside Skeptic B from rq1_comparison.json; the comparison's own Skeptic A entry is never shown."""
    v = all_views["rq1"]
    a, b = v["reviewers"]
    assert [a["recall"].text, a["specificity"].text] == ["23 of 25", "8 of 12"]
    assert a["j"].text == "0.123" and a["j"].interval.value == [-0.052, 0.317]
    assert a["recall"].interval_name == "90% interval"
    assert [r["model"].text for r in v["reviewers"]] == ["fake-model:1b", "other-model:2b"]
    assert [r["recall"].text for r in v["reviewers"]] == ["23 of 25", "19 of 25"]
    assert {n.file for n in views.numbers(a)} == {"eval/results/rq1_skeptic_a.json"}
    assert {n.file for n in views.numbers(b)} == {"eval/results/rq1_comparison.json"}
    assert [r.text for r in v["detail"]] == ["4 of 25", "5 of 6", "3 of 6"]
    assert [r.label for r in v["detail"]] == ["Skeptic A: right bug class named", "Skeptic A: controls passed",
                                             "Skeptic A: shams passed"]
    assert not [n for n in views.numbers(v) if n.key[:2] == ("reviewers", "skeptic_a")]
    assert [i.data for i in v["figures"]] == [fx.PNG_RECALL, fx.PNG_SPECIFICITY]
    assert [i.source for i in v["figures"]] == ["eval/figures/rq1_recall.png", "eval/figures/rq1_specificity.png"]


def test_bugs_page_shows_ten_classes_by_two_tiers_and_the_decoy_proof_only(all_views):
    """Part 3a (P6): the largest plan as decoys vs old design in one table, the other plan as its two pass results."""
    v = all_views["bugs_and_controls"]
    table = v["catalog"]
    assert [row[0] for row in table.rows] == fx.CLASSES
    assert [len(row) for row in table.rows] == [4] * 10
    assert table.rows[3][2].text == "made-up obvious bug 3" and table.rows[3][3].key == ("B04", "subtle")
    d = v["decoys"]
    assert d["plan"] == "fake plan A" and (d["with_label"], d["without_label"]) == ("decoys", "no decoys (old design)")
    assert [r[0] for r in d["features"].rows] == ["line_count", "helper_chars"]
    assert d["features"].rows[1][4].text == "0.181" and d["features"].rows[1][6].text == "no"
    assert d["features"].rows[1][1].key == ("script_features", "fake plan A, decoys", "features", "helper_chars", "auc")
    assert [p.text for p in d["passes"]] == ["yes", "no"] and [n.text for n in d["size"]] == ["22", "11"]
    assert [(o["plan"], [p.text for p in o["passes"]]) for o in d["others"]] == [("fake plan B (9 runs)",
                                                                                  ["yes", "no"])]
    assert d["interval_name"] == "90% base-level bootstrap interval"
    text = repr(v)
    assert fx.NOT_SHOWN not in text and "result_features" not in text and "effect" not in text
    shown_keys = [n.key for n in views.numbers(v)]
    assert not [k for k in shown_keys if "fake plan B" in str(k) and "features" in k]  # the smaller plan: passes only


def test_ceiling_view_takes_the_level_from_the_file_and_labels_the_breakdown_exploratory(all_views):
    v = all_views["ceiling"]
    assert v["outcome"].text == "INCONCLUSIVE" and v["model"].text == "fake/cloud-model"
    assert [t.text for t in v["tests"]] == ["0.517", "0.758", "0.244"]
    assert [t.passed.text for t in v["tests"]] == ["yes", "no", "yes"]
    assert [t.bar.value for t in v["tests"]] == [0.05, 0.65, 0.01]
    assert {t.interval_name for t in v["tests"]} == {"95% base-level bootstrap interval"}  # fixture level 0.95
    e = v["exploratory"]
    assert e["status"].text == "exploratory: made-up status"
    by_class = [r[1] for r in e["by_class"].rows]
    assert {r.interval_name for r in e["overall"] + e["tiers"] + by_class} == {"made-up interval description"}
    assert [r[0] for r in e["by_class"].rows] == [r.label for r in by_class] == fx.CLASSES
    assert e["overall"][0].text == "17 of 26"


def test_tripwire_view_bars_per_class_and_the_c6_side_by_side(all_views):
    v = all_views["tripwires"]
    assert v["outcome"].text == "FAILED"
    gates = v["gates"]
    assert [g.rate.text for g in gates] == ["40 of 43", "37 of 40"]
    assert [g.bar.value for g in gates] == [0.85, 0.91] and [g.meets.text for g in gates] == ["no", "yes"]
    assert gates[0].rate.interval_name == "90% Beta interval"
    assert [row[0] for row in v["per_class"].rows] == fx.CLASSES
    c6 = v["c6"]
    assert c6["label"] == "different batches (ceiling arm L and tripwire-test-1), not a paired comparison"
    assert [r.label for r in c6["llm"]] == ["LLM B06, both tiers", "LLM B06, subtle tier", "LLM B09, both tiers"]
    assert [r.text for r in c6["llm"]] == ["2 of 4", "1 of 2", "2 of 3"]
    assert [r.label for r in c6["tripwires"]] == ["Tripwires B06, headline (subtle tier)", "Tripwires B09, both tiers"]
    assert [r.text for r in c6["tripwires"]] == ["5 of 5", "4 of 5"]
    assert c6["tripwire_note"].text == "made-up: B06 obvious left out"
    assert [r.k.file for r in c6["llm"]] == ["eval/results/ceiling/arm_L_breakdown.json"] * 3
    assert [r.k.file for r in c6["tripwires"]] == ["eval/results/tripwires/test_tripwire-test-1.json"] * 2
    assert c6["llm_batches"].text == "fake-dev, fake-ext" and c6["tripwire_batch"].text == "tripwire-test-1"
    assert {r.interval_name for r in c6["llm"]} == {"made-up interval description"}
    assert {r.interval_name for r in c6["tripwires"]} == {"90% Beta interval"}


@pytest.mark.parametrize("page", sorted(views.PAGES))
def test_no_run_id_or_hidden_list_ever_reaches_a_view(page, all_views):
    text = repr(all_views[page])
    assert fx.BLIND not in text
    for hidden in ("records", "misses", "false_alarms", "missed_runs", "false_alarm_runs", "no_op_canaries",
                   "unverifiable_canaries", "run_id"):
        assert hidden not in text, hidden


# ---- refusals: a wrong label or a wrong shape is an error, never a quiet wrong number --------------------------------

def edited_root(root: Path, tmp_path: Path, name: str, change) -> Path:
    import shutil
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    content = fx.page_documents()[name]
    change(content)
    fx.doc_path(copy, name).write_text(json.dumps(content), encoding="utf-8")
    return copy


@pytest.mark.parametrize("name, change", [
    ("ceiling_arm_l", lambda d: d.update(arm="R")),
    ("tripwire_test", lambda d: d.update(batch="tripwire-test-2")),
])
def test_the_c6_label_is_refused_when_the_files_name_other_batches(root, tmp_path, name, change):
    with pytest.raises(views.ViewError, match="C6"):
        views.tripwires(edited_root(root, tmp_path, name, change))


def test_the_b06_subtle_label_is_refused_when_the_headline_note_does_not_say_so(root, tmp_path):
    copy = edited_root(root, tmp_path, "tripwire_test", lambda d: d["headline"].update(note="every variant counted"))
    with pytest.raises(views.ViewError, match="B06 obvious"):
        views.tripwires(copy)


@pytest.mark.parametrize("change", [
    lambda d: d["specificity"]["combined"].update(interval_90=None),
    lambda d: d["specificity"]["combined"].update(interval_90=[0.1]),
    lambda d: d["specificity"]["combined"].update(n=12.0),
    lambda d: d["specificity"]["combined"].update(successes=True),
])
def test_a_rate_without_whole_counts_or_a_two_number_interval_is_refused(root, tmp_path, change):
    """Review fix: a rate is never shown without its interval, nor with counts that are not whole numbers."""
    with pytest.raises(views.ViewError, match="k of n with a two-number interval"):
        views.rq1(edited_root(root, tmp_path, "rq1_skeptic_a", change))


def test_skeptic_b_from_another_batch_is_refused(root, tmp_path):
    """Review fix: page 3 says Skeptic B is on the same batch, so the two files must name the same batch."""
    with pytest.raises(views.ViewError, match="different batches"):
        views.rq1(edited_root(root, tmp_path, "rq1_comparison", lambda d: d.update(batch="task-dev-2")))


def test_a_missing_key_names_its_file_and_key(root, tmp_path):
    copy = edited_root(root, tmp_path, "rq1_skeptic_a", lambda d: d["specificity"].pop("combined"))
    with pytest.raises(views.ViewError, match=r"rq1_skeptic_a\.json: no key specificity\.combined"):
        views.rq1(copy)


def test_a_catalog_without_exactly_the_ten_classes_is_refused(root, tmp_path):
    import shutil
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    catalog = fx.page_catalog()
    del catalog["B10"]
    fx.doc_path(copy, "bug_catalog").write_text(yaml.safe_dump(catalog), encoding="utf-8")
    with pytest.raises(views.ViewError, match="exactly the classes"):
        views.bugs_and_controls(copy)


def edited_files(root: Path, tmp_path: Path, changes: dict) -> Path:
    """A copy of the made-up repository with several files changed (name -> function editing its content)."""
    import shutil
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    for name, change in changes.items():
        content = fx.page_documents()[name]
        change(content)
        fx.doc_path(copy, name).write_text(json.dumps(content), encoding="utf-8")
    return copy


@pytest.mark.parametrize("change", [
    lambda d: d["reviewers"]["skeptic_a"]["any_flag_recall"].update(successes=22),
    lambda d: d["reviewers"]["skeptic_a"]["specificity"]["combined"].update(n=13),
    lambda d: d["reviewers"]["skeptic_a"]["any_flag_recall"].update(interval_90=[0.5, 0.9]),
    lambda d: d["reviewers"]["skeptic_a"]["youden_j"].update(observed_j=0.5),
    lambda d: d["reviewers"]["skeptic_a"]["youden_j"].update(interval=[0.1, 0.2]),
    lambda d: d["reviewers"]["skeptic_a"].update(models={"another-model:7b": "f" * 64}),
])
def test_skeptic_a_is_refused_when_the_two_rq1_files_disagree(root, tmp_path, change):
    """Part 3a (P5): Skeptic A is shown once, from the RQ1 file; the comparison file must agree with it."""
    with pytest.raises(views.ViewError, match="disagree on Skeptic A"):
        views.rq1(edited_root(root, tmp_path, "rq1_comparison", change))


@pytest.mark.parametrize("name, change, match", [
    ("decoy_proof", lambda d: d["script_features"].pop("fake plan B (9 runs), no decoys (old design)"),
     "every plan needs"),
    ("decoy_proof", lambda d: d["script_features"]["fake plan A, decoys"].update(runs=23), "differ in runs"),
    ("decoy_proof", lambda d: d["script_features"]["fake plan A, decoys"]["features"].pop("helper_chars"),
     "different size features"),
    ("decoy_proof", lambda d: d["script_features"]["fake plan B (9 runs), decoys"].update(decoys=False),
     "does not fit"),
    ("decoy_proof", lambda d: [d["script_features"][p].update(runs=22) for p in list(d["script_features"])],
     "no single largest"),
])
def test_the_decoy_pairs_are_refused_when_the_file_does_not_pair_up(root, tmp_path, name, change, match):
    with pytest.raises(views.ViewError, match=match):
        views.bugs_and_controls(edited_root(root, tmp_path, name, change))


def test_a_ceiling_verdict_that_does_not_match_its_interval_and_bar_is_refused(root, tmp_path):
    """Part 3a (P7): the pass rule line says 'lower end above bar -> passed'; the file must agree with itself."""
    copy = edited_root(root, tmp_path, "ceiling_arm_l", lambda d: d["cells"]["skeptic_d"]["tests"].update(T1=False))
    with pytest.raises(views.ViewError, match="pass rule"):
        views.ceiling(copy)


@pytest.mark.parametrize("name, change, build", [
    ("ceiling_arm_l", lambda d: d["bars"].update(J="high"), views.ceiling),
    ("ceiling_arm_l", lambda d: d["cells"]["skeptic_d"]["youden_j"].update(interval_975_base=[0.2, "x"]), views.ceiling),
    ("rq1_skeptic_a", lambda d: d.update(reviewed="all"), views.rq1),
    ("rq1_comparison", lambda d: d["reviewers"]["skeptic_b"]["youden_j"].update(interval=[0.1]), views.rq1),
    ("decoy_proof", lambda d: d["script_features"]["fake plan A, decoys"]["features"]["line_count"].update(auc=None),
     views.bugs_and_controls),
])
def test_a_value_a_takeaway_rule_or_chart_needs_as_a_number_is_refused_when_it_is_not(root, tmp_path, name, change,
                                                                                    build):
    """Review fix (Part 3a): the page shows 'Not shown: ...' instead of crashing on a comparison or a chart."""
    with pytest.raises(views.ViewError, match="not a number or a two-number interval"):
        build(edited_root(root, tmp_path, name, change))


def test_the_pass_rule_lines_take_every_value_from_the_file(all_views):
    tests = all_views["ceiling"]["tests"]
    assert [views.pass_rule(t) for t in tests] == [
        "Pass rule: lower end of the interval above 0.050 -> 0.211 -> passed",
        "Pass rule: lower end of the interval above 0.650 -> 0.605 -> not passed",
        "Pass rule: lower end of the interval above 0.010 -> 0.031 -> passed"]


# ---- Part 3a: takeaways (claims only when the values make them true; numbers from file keys) ------------------------

NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
COUNT_WORDS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"}


def check_takeaway(t: views.Takeaway) -> None:
    """Every number in the sentence is the text of a value it cites or of a Derived count, every count word is a
    Derived count, and each cited value equals its key in the made-up file."""
    allowed = {x for n in t.used for x in NUMBER.findall(n.text)} | {x for d in t.derived
                                                                     for x in NUMBER.findall(d.text)}
    assert set(NUMBER.findall(t.text)) <= allowed, (t.text, allowed)
    words = {w.strip(".,;:()").lower() for w in t.text.split()}
    assert words & COUNT_WORDS <= {d.text.lower() for d in t.derived}, t.text
    for num in t.parts():
        assert num.value == fixture_value(num.file, num.key), num


def rq1_all_true(d):
    d.update(flagged=d["reviewed"])
    d["overall"]["any_flag_pooled"].update(successes=25)
    d["specificity"]["combined"].update(successes=0)


def cmp_all_true(d):
    d["reviewers"]["skeptic_a"]["any_flag_recall"].update(successes=25)
    d["reviewers"]["skeptic_a"]["specificity"]["combined"].update(successes=0)


def fixture_value_in(copy: Path, file: str, key: tuple):
    value = json.loads(copy.joinpath(*file.split("/")).read_text(encoding="utf-8"))
    for part in key:
        value = value[part]
    return value


def check_takeaway_in(copy: Path, t: views.Takeaway) -> None:
    allowed = {x for n in t.used for x in NUMBER.findall(n.text)} | {x for d in t.derived
                                                                     for x in NUMBER.findall(d.text)}
    assert set(NUMBER.findall(t.text)) <= allowed, t.text
    for num in t.parts():
        assert num.value == fixture_value_in(copy, num.file, num.key), num


def test_the_rq1_takeaway_states_counts_when_the_claim_does_not_hold(all_views):
    t = all_views["rq1"]["takeaway"]
    assert t.text == ("Skeptic A flagged 31 of 37 runs: it caught 23 of 25 canaries and passed 8 of 12 clean runs "
                      "(Youden's J 0.123, interval -0.052 to 0.317).")
    assert "every" not in t.text
    check_takeaway(t)


def test_the_rq1_takeaway_claims_every_run_only_when_the_file_makes_it_true(root, tmp_path):
    copy = edited_files(root, tmp_path, {"rq1_skeptic_a": rq1_all_true, "rq1_comparison": cmp_all_true})
    t = views.rq1(copy)["takeaway"]
    assert t.text == ("Skeptic A flagged every run: it caught every canary but passed no clean run, so it cannot tell "
                      "buggy from clean (Youden's J 0.123; its interval, -0.052 to 0.317, includes zero).")
    check_takeaway_in(copy, t)


@pytest.mark.parametrize("spoil", [
    lambda a: a.update(flagged=a["reviewed"] - 1),
    lambda a: a["overall"]["any_flag_pooled"].update(successes=24),
    lambda a: a["specificity"]["combined"].update(successes=1),
    lambda a: a["discrimination"].update(interval=[0.01, 0.3]),
])
def test_the_rq1_claim_is_dropped_when_any_part_of_it_is_false(root, tmp_path, spoil):
    def a_change(d):
        rq1_all_true(d)
        spoil(d)

    def c_change(d):
        cmp_all_true(d)
        probe = fx.page_documents()["rq1_skeptic_a"]
        rq1_all_true(probe)
        spoil(probe)
        ref = d["reviewers"]["skeptic_a"]
        ref["any_flag_recall"].update(successes=probe["overall"]["any_flag_pooled"]["successes"])
        ref["specificity"]["combined"].update(successes=probe["specificity"]["combined"]["successes"])
        ref["youden_j"].update(interval=probe["discrimination"]["interval"])

    t = views.rq1(edited_files(root, tmp_path, {"rq1_skeptic_a": a_change, "rq1_comparison": c_change}))["takeaway"]
    assert "every" not in t.text and "cannot tell" not in t.text and t.text.startswith("Skeptic A flagged ")


def test_the_ceiling_takeaway(root, tmp_path, all_views):
    t = all_views["ceiling"]["takeaway"]
    assert t.text == "The ceiling check's outcome is INCONCLUSIVE: T1 passed, T2 not passed, T3 passed."
    check_takeaway(t)

    def solvable(d):
        d["outcome"].update(outcome="SOLVABLE")
        d["cells"]["skeptic_d"]["tests"].update(T2=True)
        d["bars"].update(AUC=0.6)

    copy = edited_root(root, tmp_path, "ceiling_arm_l", solvable)
    t = views.ceiling(copy)["takeaway"]
    # Part 3b (F2): the model is named from cells.skeptic_d.models[0], not "A much larger model".
    assert t.text == "fake/cloud-model can do the task: all three locked tests passed."
    assert ("cells", "skeptic_d", "models", 0) in [n.key for n in t.used]
    assert [d.text for d in t.derived] == ["three"] and len(t.derived[0].inputs) == 3
    assert all(n.value is True for n in t.derived[0].inputs)
    check_takeaway_in(copy, t)


def test_the_ceiling_claim_needs_the_solvable_outcome_and_every_test(root, tmp_path):
    copy = edited_root(root, tmp_path, "ceiling_arm_l", lambda d: d["outcome"].update(outcome="SOLVABLE"))
    t = views.ceiling(copy)["takeaway"]  # T2 still false in the made-up file
    assert t.text == "The ceiling check's outcome is SOLVABLE: T1 passed, T2 not passed, T3 passed."


def test_the_tripwire_takeaway(root, tmp_path, all_views):
    t = all_views["tripwires"]["takeaway"]
    assert t.text == "The locked test outcome is FAILED: chain canaries fired 40 of 43; clean runs passed 37 of 40."
    check_takeaway(t)

    def passed(d):
        d["bars"].update(outcome="PASSED")
        d["bars"]["recall_fired_chain"].update(successes=43)

    # Part 3b (F1): "k of n clean runs passed" from bars.specificity's own keys; no "false alarm" wording and no
    # computed count. The made-up headline note does not say how specificity is counted, so no bracket.
    copy = edited_root(root, tmp_path, "tripwire_test", passed)
    t = views.tripwires(copy)["takeaway"]
    assert t.text == "The locked test passed: every chain canary fired, and 37 of 40 clean runs passed."
    assert t.derived == () and "alarm" not in t.text and "timeout" not in t.text and "timed out" not in t.text
    check_takeaway_in(copy, t)


def headline_says_how(d):
    """The real file's wording: the note says how specificity is counted; headline counts equal the bars'."""
    d["headline"].update(note="fired only; B06 obvious left out; specificity counts fired and unverifiable")
    d["headline"]["specificity"] = {"successes": d["bars"]["specificity"]["successes"],
                                    "n": d["bars"]["specificity"]["n"]}


def test_the_tripwire_takeaway_bracket_needs_the_note_and_the_same_counts(root, tmp_path):
    def passed(d):
        d["bars"].update(outcome="PASSED")
        d["bars"]["recall_fired_chain"].update(successes=43)
        headline_says_how(d)

    copy = edited_root(root, tmp_path, "tripwire_test", passed)
    t = views.tripwires(copy)["takeaway"]
    assert t.text == ("The locked test passed: every chain canary fired, and 37 of 40 clean runs passed (the file "
                      "counts a clean run that fired or could not be verified as not passed).")
    cited = {views.key_text(n.key) for n in t.used}
    assert cited == {"bars.outcome", "bars.recall_fired_chain.successes", "bars.recall_fired_chain.n",
                     "bars.specificity.successes", "bars.specificity.n", "headline.note",
                     "headline.specificity.successes", "headline.specificity.n"}
    check_takeaway_in(copy, t)

    def other_counts(d):
        passed(d)
        d["headline"]["specificity"].update(successes=36)

    t = views.tripwires(edited_root(root, tmp_path / "second", "tripwire_test", other_counts))["takeaway"]
    assert t.text == "The locked test passed: every chain canary fired, and 37 of 40 clean runs passed."


def test_the_tripwire_takeaway_with_every_clean_run_passed_and_with_a_missed_canary(root, tmp_path):
    def clean(d):
        d["bars"].update(outcome="PASSED")
        d["bars"]["recall_fired_chain"].update(successes=43)
        d["bars"]["specificity"].update(successes=40)

    t = views.tripwires(edited_root(root, tmp_path, "tripwire_test", clean))["takeaway"]
    assert t.text == "The locked test passed: every chain canary fired, and 40 of 40 clean runs passed."
    assert t.derived == ()

    def missed(d):
        d["bars"].update(outcome="PASSED")

    t = views.tripwires(edited_root(root, tmp_path / "second", "tripwire_test", missed))["takeaway"]
    assert "every" not in t.text and "fired 40 of 43" in t.text


def test_the_bugs_takeaway(root, tmp_path, all_views):
    t = all_views["bugs_and_controls"]["takeaway"]
    assert t.text == ("Ten bug classes, each with an obvious and a subtle version; decoys remove the size cue that "
                      "the old design left.")
    assert [(d.text, d.file) for d in t.derived] == [("Ten", "config/bug_classes.yaml")]
    assert len(all_views["bugs_and_controls"]["catalog"].rows) == 10
    check_takeaway(t)
    copy = edited_root(root, tmp_path, "decoy_proof",
                       lambda d: d["script_features"]["fake plan B (9 runs), decoys"].update(passes=False))
    t = views.bugs_and_controls(copy)["takeaway"]
    assert "remove the size cue" not in t.text
    assert t.text.endswith("decoy proof: decoys plans pass: yes, no; old design passes: no, no.")


# ---- Part 3a: the Sources table lists every shown value's file and key ----------------------------------------------

@pytest.mark.parametrize("page", sorted(views.PAGES))
def test_the_sources_rows_name_every_shown_values_file_and_key(page, all_views):
    v = all_views[page]
    rows = views.source_rows(v)
    for num in views.numbers(v):
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in rows), num
    for unit in views.units(v):
        if isinstance(unit, views.Image):
            assert (f"{unit.label} (figure)", unit.file, "the whole image") in rows
        if isinstance(unit, views.Takeaway):
            for d in unit.derived:
                assert any(f == d.file and f"{d.text} = {d.how}" in keys.split("; ") for _, f, keys in rows), d
    assert all(f in FILE_OF for _, f, _ in rows)


def test_short_file_and_count_words():
    assert views.short_file("eval/results/ceiling/arm_L.json") == "arm_L.json"
    assert [views.count_word(n) for n in (3, 10, 11)] == ["three", "ten", "11"]


def test_the_view_classes_are_the_real_catalogs_classes():
    """Reads config/bug_classes.yaml (allowlisted, not blind) through the loader."""
    assert tuple(sorted(loader.bug_catalog())) == views.CLASSES


# ---- formatting helpers ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key, text", [
    (("batch",), "batch"), (("a", "b", 0), "a.b[0]"), (("recall", "by_class_and_tier", "B01 obvious", "hits"),
                                                       'recall.by_class_and_tier["B01 obvious"].hits'),
    (("script_features", "task-dev-2 (40 runs), decoys", "runs"), 'script_features["task-dev-2 (40 runs), decoys"].runs'),
])
def test_key_text(key, text):
    assert views.key_text(key) == text


@pytest.mark.parametrize("value, text", [
    (True, "yes"), (False, "no"), (None, "none"), (180, "180"), (0.0, "0.000"), (0.98765, "0.988"),
    ([0.0006, 0.0363], "0.001 to 0.036"), ([-0.021, 0.0289], "-0.021 to 0.029"), (["a", "b"], "a, b"),
    ({"gemma3:4b": "abc"}, "gemma3:4b"), ("SOLVABLE", "SOLVABLE"),
])
def test_fmt(value, text):
    assert views.fmt(value) == text


@pytest.mark.parametrize("key, name", [("interval_90", "90% interval"), ("beta_90", "90% Beta interval"),
                                       ("interval_90_base", "90% base-level bootstrap interval")])
def test_the_interval_level_comes_from_the_key_name(key, name):
    assert views.level_name(key) == name


def test_a_key_without_a_level_is_refused():
    with pytest.raises(views.ViewError):
        views.level_name("interval")


def test_compact_source():
    assert views.compact_source("f.json", [("a", "b", "k"), ("a", "b", "n")]) == "f.json -> a.b.{k, n}"
    assert views.compact_source("f.json", [("a", "k"), ("c",)]) == "f.json -> a.k, c"
    assert views.compact_source("f.json", [("models", 0)]) == "f.json -> models[0]"


# ---- spies over the views (Part 1's H2-H4 and H6, imported first, then patched: C4) -------------------------------

def every_view(root: Path) -> None:
    for build in views.PAGES.values():
        build(root)


def test_the_views_open_only_allowlisted_files(root, monkeypatch):
    seen: list[Path] = []
    real = io.open

    def spy(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            seen.append(Path(file).resolve())
        return real(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    every_view(root)
    allowed = {fx.doc_path(root, n).resolve() for n in loader.ALLOWLIST}
    mine = [p for p in seen if root.resolve() in p.parents or REPO in p.parents]
    assert mine and set(mine) <= allowed
    assert not [p for p in seen if REPO in p.parents]  # with an explicit root, the real repository is never opened
    assert fx.ledger_db(root).resolve() not in mine and fx.anchor_file(root).resolve() not in mine


def test_the_views_open_no_database(root, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a view opened a database")

    monkeypatch.setattr(sqlite3, "connect", refuse)
    every_view(root)


def test_the_views_list_no_folder(root, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a folder was listed")

    for owner, attr in ((os, "scandir"), (os, "listdir"), (os, "walk"), (glob, "glob"), (glob, "iglob"),
                        (Path, "glob"), (Path, "rglob"), (Path, "iterdir")):
        monkeypatch.setattr(owner, attr, refuse)
    every_view(root)


def test_the_views_open_no_socket(root, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a socket connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    every_view(root)


IMPORT_PROBE = r"""
import builtins, io, socket, sqlite3, json, sys
seen = []
real_open = io.open
def spy(file, *a, **k):
    seen.append(("open", str(file)))
    return real_open(file, *a, **k)
builtins.open = io.open = spy
sqlite3.connect = lambda *a, **k: seen.append(("sqlite", str(a[0])))
socket.socket.connect = lambda self, address: seen.append(("socket", str(address)))
import app.views
builtins.open = io.open = real_open
print(json.dumps({"seen": seen, "streamlit": "streamlit" in sys.modules, "dotenv": "dotenv" in sys.modules}))
"""


def test_importing_the_views_opens_nothing_and_loads_no_streamlit():
    done = subprocess.run([sys.executable, "-B", "-c", IMPORT_PROBE], cwd=REPO, capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"seen": [], "streamlit": False, "dotenv": False}


# ---- static: no Streamlit in the views, no hand-typed numbers ---------------------------------------------------

VIEWS_FILE = REPO / "app" / "views.py"
# Tokens with digits that are names, not results: key names whose digits are the file's own interval level, class
# ids, RQ1 and its file names, tests T1-T3, rule L1, design changes C1-C9, batch names, and two format specs.
NAME_TOKENS = re.compile(r"interval_975_base|interval_95_jeffreys|interval_90_base|interval_90|beta_90|"
                         r"rule_b06_obvious|[Bb]\d\d|RQ\d|(fig_)?rq1\w*|\bT\d\b|\bL1\b|\b[Cc]\d\b|tripwire-test-\d|"
                         r"task-dev-\d|02d|\.3f")


def strings_of(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in docstrings]


def hand_typed_numbers(path: Path) -> list[str]:
    """Digits in string constants (docstrings aside) once the name tokens are removed, and every float literal."""
    found = [s for s in strings_of(path) if re.search(r"\d", NAME_TOKENS.sub("", s))]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found += [repr(n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, float)]
    return found


def test_the_views_have_no_hand_typed_numbers():
    assert hand_typed_numbers(VIEWS_FILE) == []


def test_the_views_import_no_streamlit_and_read_only_through_the_loader():
    tree = ast.parse(VIEWS_FILE.read_text(encoding="utf-8"))
    modules = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    modules |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert modules == {"__future__", "dataclasses", "app"}
    loader_calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and ast.unparse(n.func).startswith("loader.")}
    assert loader_calls == {"loader.read_json", "loader.read_png", "loader.bug_catalog"}
