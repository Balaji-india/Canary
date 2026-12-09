"""Demo frontend, Part 3b: page 7 (trust and drift) and page 8 (what comes next), app/more_views.py.

Fast, on a made-up repository in tmp_path (tests/app_fixtures.py `build_part3b_root`): H9 (every shown value equals
its key, looked up here independently), the C7 labels verbatim, counts with their design-input rate and no invented
interval, the worst class beside every pooled count, drift's status and reproduction booleans only (decision 4), the
synthetic demo labelled as such, the Rogan-Gladen widget against hand values and against canary.trust (H10, C8), page
8's at most four numbers labelled "design simulation, no data" (decision 5) and its quoted plan headings, spies, static
checks. Slow: AppTest of both pages. Design: docs/plans/demo_frontend.md (sections 6 and 8; C7, C8; amendment 1).
"""
from __future__ import annotations

import ast
import builtins
import glob
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import app.more_views
from app import loader, more_views, views
from canary import trust  # the test may import canary.trust; the app may not (checked in test_app_loader.py)
from tests import app_fixtures as fx
from tests.test_app_notebook import hand_typed_3b

REPO = Path(loader.__file__).resolve().parents[1]
PAGE7 = REPO / "app" / "pages" / "7_Trust_and_drift.py"
PAGE8 = REPO / "app" / "pages" / "8_What_comes_next.py"
FILE_OF = {rel: name for name, rel in loader.ALLOWLIST.items()}
C7_EXACT = {"skeptic_d": "ceiling arm L (task-dev-2, ceiling-ext)", "tripwire_v1": "tripwire-test-1",
            "union": "ceiling-ext and task-dev-2 (task-dev-2 is tripwire development data)"}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    return fx.build_part3b_root(tmp_path_factory.mktemp("trust") / "repo")


@pytest.fixture(scope="module")
def trust_view(root):
    return more_views.trust_and_drift(root)


@pytest.fixture(scope="module")
def next_view(root):
    return more_views.what_comes_next(root)


def fixture_value(file: str, key: tuple):
    """The value at `key` in the made-up file, looked up independently of app code (a plan key is its line)."""
    if file == loader.ALLOWLIST["rq4_plan"]:
        (line,) = key
        text = fx.PLAN_TEXT.split("\n")[int(line.split()[1]) - 1]
        assert text.startswith("## ")
        return text[len("## "):]
    value = (fx.trust_documents() | fx.page_documents())[FILE_OF[file]]
    for part in key:
        value = value[part]
    return value


def check_values(view) -> None:
    shown = views.numbers(view)
    assert shown
    for num in shown:
        assert num.value == fixture_value(num.file, num.key), num


# ---- page 7: H9, C7, counts, worst beside pooled --------------------------------------------------------------------

def test_every_page_seven_value_equals_its_key(trust_view):
    check_values(trust_view)
    files = {n.file for n in views.numbers(trust_view)}
    assert files == {loader.ALLOWLIST[n] for n in ("rq4_power", "decisive_share", "drift_power", "tripwire_test")}


def test_rule_l1s_note_sits_under_the_table_only_when_both_files_describe_the_same_canaries(trust_view, root,
                                                                                         tmp_path):
    assert [(n.key, n.value) for n in trust_view["rule_l1"]] == [
        (("per_class", "B06", "canaries"), 13), (("rule_b06_obvious", "canaries"), 6),
        (("rule_b06_obvious", "caught_by_rule"), 5), (("rule_b06_obvious", "note"), "made-up rule note")]
    tripwire_n = next(b for b in trust_view["reviewers"] if b["reviewer"] == "tripwire_v1")["counts"]["B06"].n
    assert trust_view["rule_l1"][0].value == tripwire_n.value
    for change in ({"per_class_b06": 12}, {"batch": "another-batch"}, {"drop": True}):
        other = shutil.copytree(root, tmp_path / str(len(list(tmp_path.iterdir()))))
        path = fx.doc_path(other, "tripwire_test")
        doc = json.loads(path.read_text(encoding="utf-8"))
        if "per_class_b06" in change:
            doc["per_class"]["B06"]["canaries"] = change["per_class_b06"]
        elif "batch" in change:
            doc["batch"] = change["batch"]
        else:
            del doc["per_class"]["B06"]["canaries"]
        path.write_text(json.dumps(doc), encoding="utf-8")
        assert more_views.trust_and_drift(other)["rule_l1"] == [], change


def test_the_c7_labels_are_verbatim_and_every_reviewer_is_labelled(trust_view):
    assert more_views.C7_LABELS == C7_EXACT
    assert [(b["reviewer"], b["from"]) for b in trust_view["reviewers"]] == [
        (r, C7_EXACT[r]) for r in ("union", "skeptic_d", "tripwire_v1")]


def test_rates_are_counts_with_a_design_input_rate_and_no_invented_interval(trust_view):
    for block in trust_view["reviewers"]:
        for count in list(block["counts"].values()) + block["worst"] + [block["clean"]]:
            assert isinstance(count.k.value, int) and isinstance(count.n.value, int)
            assert count.text == f"{count.k.value} of {count.n.value}"
            assert count.rate_text == f"rate used as a design input: {views.fmt(count.rate.value)}"
            assert [p.key[-1] for p in count.parts()][-1] in ("rate", "specificity")
            assert not [p for p in count.parts() if "interval" in views.key_text(p.key)]
    assert not [n for n in views.numbers(trust_view["reviewers"]) if "interval" in views.key_text(n.key)]


def test_the_worst_class_is_the_lowest_design_rate_with_ties_and_sits_beside_the_pooled_count(trust_view):
    docs = fx.trust_documents()["rq4_power"]["rates"]
    expected = {"union": ["B03"], "skeptic_d": ["B07", "B08"], "tripwire_v1": ["B09"]}
    for block in trust_view["reviewers"]:
        r = block["reviewer"]
        assert [w.label.rsplit(" ", 1)[1] for w in block["worst"]] == expected[r]
        low = min(v["rate"] for v in docs[r]["hidden_truth"].values())
        assert all(w.rate.value == low for w in block["worst"])
        assert block["pooled"].k == sum(v["caught"] for v in docs[r]["hidden_truth"].values())
        assert block["pooled"].n == sum(v["n"] for v in docs[r]["hidden_truth"].values())
        assert block["pooled"] and block["worst"]  # never one without the other
    marks = {(cell.label, cell.worst) for row in trust_view["per_class"].rows for cell in row[1:]}
    assert {label for label, worst in marks if worst} == {"union B03", "skeptic_d B07", "skeptic_d B08",
                                                         "tripwire_v1 B09"}


def test_the_page_seven_takeaway(trust_view, root):
    t = trust_view["takeaway"]
    assert t.text == ("Each reviewer's pooled count hides a weak class: union 47 of 70 pooled, worst B03 2 of 7; "
                      "skeptic_d 34 of 70 pooled, worst B07 1 of 7, B08 1 of 7; tripwire_v1 102 of 130 pooled, worst "
                      "B09 3 of 13. These are measured counts, used as RQ4 design inputs.")
    assert [d.text for d in t.derived] == ["47 of 70", "34 of 70", "102 of 130"]
    for num in t.parts():
        assert num.value == fixture_value(num.file, num.key)
    rows = more_views.source_rows(trust_view)
    (take,) = [r for r in rows if r[0] == "Takeaway line"]
    assert "47 of 70 = sum of rates.union.hidden_truth.<class>.caught of the sum of .n" in take[2]


def edited(root: Path, tmp_path: Path, name: str, change) -> Path:
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    content = fx.trust_documents()[name]
    change(content)
    fx.doc_path(copy, name).write_text(json.dumps(content), encoding="utf-8")
    return copy


def test_the_weak_class_claim_needs_every_worst_share_below_its_pooled_share(root, tmp_path):
    def flat(d):
        d["rates"]["union"]["hidden_truth"] = fx._class_rates({b: 5 for b in fx.CLASSES}, 7)
        d["inputs"][2]["value"] = "assumed rates"

    t = more_views.trust_and_drift(edited(root, tmp_path, "rq4_power", flat))["takeaway"]
    assert t.text.startswith("Pooled count and worst class: union 50 of 70 pooled, worst B01 5 of 7, B02 5 of 7")
    assert "hides" not in t.text and "measured counts" not in t.text


@pytest.mark.parametrize("change, match", [
    (lambda d: d["rates"]["union"]["hidden_truth"]["B01"].update(caught=4.5), "no whole counts"),
    (lambda d: d["rates"]["union"]["hidden_truth"].pop("B10"), "B10"),
    (lambda d: d["inputs"].pop(1), "no single input named 'supports'"),
])
def test_a_malformed_rates_file_is_refused(root, tmp_path, change, match):
    with pytest.raises(views.ViewError, match=match):
        more_views.trust_and_drift(edited(root, tmp_path, "rq4_power", change))


def test_the_decisive_share_and_g10_are_the_files_base_level_values(trust_view):
    d = trust_view["decisive"]
    assert [(e.label, e.value.key, e.interval.key) for e in d["estimates"]] == [
        ("Decisive share D (base level)", ("pooled", "D", "base_level", "share"),
         ("pooled", "D", "base_level", "interval_bootstrap")),
        ("G10 (base level)", ("pooled", "G10", "base_level", "share"),
         ("pooled", "G10", "base_level", "interval_bootstrap"))]
    assert d["estimates"][0].interval_text == "bootstrap interval over bases: 0.543 to 0.765"
    assert d["bases"].value == 11


def test_drift_shows_only_its_status_and_the_reproduction_booleans(trust_view):
    drift_nums = [n for n in views.numbers(trust_view) if n.file == loader.ALLOWLIST["drift_power"]]
    assert drift_nums[0].key == ("status",)
    assert all(n.key[0] == "reproduction" and isinstance(n.value, bool) for n in drift_nums[1:])
    assert [views.key_text(n.key) for n in drift_nums[1:]] == [
        "reproduction.same_choice_as_design", "reproduction.same_worst_case_table_as_design",
        "reproduction.same_fresh_charts_as_design.fake_chart_a",
        "reproduction.same_fresh_charts_as_design.fake_chart_b"]


def test_the_demo_charts_are_r1_r2_r3_and_labelled_synthetic(trust_view):
    demo = trust_view["drift"]["demo"]
    assert [d.rule for d in demo] == ["R1", "R2", "R3"]
    for d in demo:
        assert more_views.SYNTHETIC in d.chart_title and d.caption.startswith("Synthetic demo, not data: ")
        assert d.counts[d.fired_at] >= min(d.r1, d.r2) or d.rule == "R3"
        assert d.parts() == []
    assert "their sum where it fires" in demo[2].caption
    rows = more_views.source_rows(trust_view)
    assert [r for r in rows if r[1] == "canary/drift.py"] == [
        (f"{r} demo chart (synthetic demo, not data)", "canary/drift.py", "demo_scenarios()") for r in ("R1", "R2",
                                                                                                       "R3")]


def test_the_sources_rows_name_every_shown_values_file_and_key(trust_view, next_view):
    for view in (trust_view, next_view):
        rows = more_views.source_rows(view)
        for num in views.numbers(view):
            assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in rows), num


# ---- H10 / C8: the Rogan-Gladen widget -----------------------------------------------------------------------------

def test_rogan_gladen_hand_value():
    assert more_views.rogan_gladen(0.8, 0.9, 0.3) == pytest.approx(0.2857, abs=5e-5)
    assert more_views.rogan_gladen(0.8, 0.9, 0.3) == pytest.approx(2 / 7)
    assert float(trust.prevalence_draws(np.array([0.8]), np.array([0.9]), np.array([0.3]))[0]) == pytest.approx(2 / 7)


def test_rogan_gladen_matches_canary_trust_where_it_computes_and_refuses_otherwise():
    grid = np.linspace(0, 1, 11)
    for se in grid:
        for sp in grid:
            for p in grid:
                mine = more_views.rogan_gladen(float(se), float(sp), float(p))
                if se + sp > 1:
                    assert mine == pytest.approx(float(trust.prevalence_draws(se, sp, p)), abs=1e-12)
                    assert 0 <= mine <= 1
                else:
                    assert mine is None  # C8: not computed (canary.trust gives the worst case, 1, there)


def test_the_illustration_constants_are_in_one_labelled_place():
    ill = more_views.ILLUSTRATION
    assert (ill["se"], ill["sp"], ill["flag_rate"]) == (0.8, 0.9, 0.3)
    assert more_views.ILLUSTRATION_LABEL == "illustration, your inputs"
    text = PAGE7.read_text(encoding="utf-8")
    sliders = [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Call) and ast.unparse(n.func) == "st.slider"]
    assert len(sliders) == 3
    for call in sliders:  # every slider number comes from the illustration constants
        assert all(ast.unparse(a).startswith("ill[") for a in call.args[1:]), ast.unparse(call)


# ---- page 8: the plan headings and at most four numbers -------------------------------------------------------------

def test_every_page_eight_value_equals_its_key_and_only_plan_and_simulation_are_read(next_view):
    check_values(next_view)
    assert {n.file for n in views.numbers(next_view)} == {loader.ALLOWLIST["rq4_plan"], loader.ALLOWLIST["rq4_power"]}


def test_page_eight_shows_at_most_four_simulation_numbers(next_view):
    sim = [n for n in views.numbers(next_view) if n.file == loader.ALLOWLIST["rq4_power"]]
    assert len(sim) == 4 <= 4
    assert [views.key_text(n.key) for n in sim] == ["banks", "splits_per_bank", "pass_marks.mean_error_within",
                                                    "pass_marks.gate_wrongly_open_at_most"]
    assert "Design simulation, no data" in PAGE8.read_text(encoding="utf-8")


def test_page_eight_steps_rest_on_quoted_headings(next_view):
    titles = [s.title for s in next_view["steps"]]
    assert titles == ["Before the week, steps B3 to B6", "The review week", "Sentinel drift checks",
                      "Then the analysis, once"]
    # Amendment 2 (9 Dec 2026): the reader-addressed "in your window" became student-neutral on purpose.
    assert [p.split(":")[0] for p in next_view["steps"][0].points] == [
        "B3, in the student's own window", "B4", "B5", "B6"]
    assert all(s.cites for s in next_view["steps"])
    t = next_view["takeaway"]
    assert t.text == ("After 15 Dec, the sealed bank is reviewed blind in a fixed order, sentinel checks watch for "
                      "drift, and RQ4 is locked before any analysis.")
    cited = " ".join(n.value for n in t.used)
    assert "fixed order" in cited and "the sentinel rule" in cited and "the RQ4 lock" in cited


def test_a_changed_plan_heading_is_refused(root, tmp_path):
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    fx.doc_path(copy, "rq4_plan").write_text(fx.PLAN_TEXT.replace("(fixed order)", "(any order)"), encoding="utf-8")
    with pytest.raises(views.ViewError, match="fixed order"):
        more_views.what_comes_next(copy)


def test_nothing_of_the_blind_batches_is_read_or_named_by_number(next_view):
    for num in views.numbers(next_view):
        assert "rq4-bank-1" not in views.key_text(num.key) and "rq4-b09" not in views.key_text(num.key)
    assert not [n for n in views.numbers(next_view) if n.file == loader.ALLOWLIST["rq4_plan"]
                and not n.key[0].startswith("line ")]


# ---- spies (imported first, then patched: C4) ---------------------------------------------------------------------

def both(root):
    more_views.trust_and_drift(root)
    more_views.what_comes_next(root)


def test_pages_seven_and_eight_open_only_their_allowlisted_files(root, monkeypatch):
    seen: list[Path] = []
    real = io.open

    def spy(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            seen.append(Path(file).resolve())
        return real(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    both(root)
    mine = {p for p in seen if root.resolve() in p.parents or REPO in p.parents}
    assert mine == {fx.doc_path(root, n).resolve() for n in ("rq4_power", "decisive_share", "drift_power",
                                                             "tripwire_test", "rq4_plan")}


def test_pages_seven_and_eight_open_no_database_folder_or_socket(root, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("opened a database, listed a folder or opened a socket")

    for owner, attr in ((sqlite3, "connect"), (os, "scandir"), (os, "listdir"), (os, "walk"), (glob, "glob"),
                        (Path, "glob"), (Path, "iterdir"), (socket.socket, "connect"), (socket, "create_connection")):
        monkeypatch.setattr(owner, attr, refuse)
    both(root)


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
import app.more_views
app.more_views.drift_demo()
builtins.open = io.open = real_open
mine = [s for s in seen if "site-packages" not in s[1] and "Python3" not in s[1] and "python3" not in s[1]]
print(json.dumps({"seen": mine, "dotenv": "dotenv" in sys.modules, "trust": "canary.trust" in sys.modules,
                  "streamlit": "streamlit" in sys.modules}))
"""


def test_importing_the_views_and_the_drift_demo_opens_nothing_of_the_repo():
    """C3 for canary.drift: a fresh interpreter imports app.more_views and builds the demo; nothing of the repository
    is opened (library files of the interpreter aside), no database or socket, no dotenv, no canary.trust."""
    done = subprocess.run([sys.executable, "-B", "-c", IMPORT_PROBE], cwd=REPO, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    repo = str(REPO).lower()
    assert [s for s in out["seen"] if s[0] != "open" or s[1].lower().startswith(repo)] == []
    assert out == {**out, "dotenv": False, "trust": False, "streamlit": False}


# ---- static: pages 7 and 8 ---------------------------------------------------------------------------------------

def page_calls(path: Path) -> list[str]:
    return [ast.unparse(n.func) for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call)]


@pytest.mark.parametrize("page, view, widgets", [(PAGE7, "trust_and_drift", {"st.slider"}),
                                                 (PAGE8, "what_comes_next", set())])
def test_pages_seven_and_eight_read_only_through_their_view(page, view, widgets):
    tree = ast.parse(page.read_text(encoding="utf-8"))
    assert f"charts.load(st, more_views.{view})" in [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    called = page_calls(page)
    banned = {"st.button", "st.slider", "st.text_input", "st.number_input", "st.data_editor", "st.file_uploader",
              "st.dataframe", "st.html", "st.spinner", "st.progress", "st.balloons", "st.toast", "st.pyplot",
              "st.image", "st.table", "st.metric", "st.caption"} - widgets
    assert not set(called) & banned
    assert not [c for c in called if c.startswith(("loader", "st.cache"))]
    imports = {f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    imports |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert imports == {"streamlit", "app.charts", "app.guard", "app.more_views"}
    for node in ast.walk(tree):
        assert not (isinstance(node, ast.keyword) and node.arg == "unsafe_allow_html")


def test_pages_seven_and_eight_have_no_hand_typed_numbers():
    assert hand_typed_3b(PAGE7) == [] and hand_typed_3b(PAGE8) == []
    assert hand_typed_3b(REPO / "app" / "more_views.py", ("ILLUSTRATION",)) == []


def test_the_new_chart_helpers_hold_no_digits_in_text():
    from tests.test_app_views import strings_of
    strings = [s for s in strings_of(REPO / "app" / "charts.py") if not (s.startswith("#") and len(s) == 7)]
    assert [s for s in strings if any(ch.isdigit() for ch in s)] == []


# ---- slow: AppTest of pages 7 and 8 --------------------------------------------------------------------------------

SAFE_OPTIONS = {"browser.gatherUsageStats": False, "server.address": "127.0.0.1", "server.headless": True,
                "server.showEmailPrompt": False}


@pytest.fixture
def safe_streamlit():
    from streamlit import config as st_config
    old = {name: st_config.get_option(name) for name in SAFE_OPTIONS}
    for name, value in SAFE_OPTIONS.items():
        st_config.set_option(name, value)
    yield st_config
    for name, value in old.items():
        st_config.set_option(name, value)


def run(page: Path):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(page), default_timeout=60).run()


def screen(at) -> dict:
    from tests.test_app_pages import md_tables, plain
    markdown = [m.value for m in at.markdown]
    return {
        "metrics": [(m.label, m.value) for m in at.metric],
        "help": {(m.label, m.value): m.proto.help for m in at.metric},
        "markdown": [plain(m) for m in markdown],
        "tables": md_tables(markdown),
        "text": " ".join([t.value for t in at.title] + [s.value for s in at.subheader] + [plain(m) for m in markdown]
                         + [plain(c.value) for c in at.caption] + [i.value for i in at.info]
                         + [f"{m.label} {m.value} {m.proto.help}" for m in at.metric]),
        "info": [i.value for i in at.info],
        "captions": [plain(c.value) for c in at.caption],
    }


@pytest.mark.slow
def test_page_seven_shows_every_value_with_its_source_and_honest_labels(root, monkeypatch, safe_streamlit):
    from app import charts
    monkeypatch.setattr(loader, "ROOT", root)
    at = run(PAGE7)
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) == 0
    out = screen(at)
    view = more_views.trust_and_drift(root)
    assert out["markdown"][0] == f"**{view['takeaway'].text}**"
    expected = []
    for block in view["reviewers"]:
        assert f"**From:** {block['from']}" in out["markdown"]
        expected.append((block["pooled"].label, block["pooled"].text))
        assert out["help"][expected[-1]] == block["pooled"].source
        for count in block["worst"] + [block["clean"]]:
            expected.append((count.label, count.text))
            assert out["help"][expected[-1]] == count.source
            assert count.rate_text in out["markdown"]
    for estimate in view["decisive"]["estimates"]:
        expected.append((estimate.label, estimate.text))
        assert any(estimate.interval_text in m for m in out["markdown"])
    expected.append((view["decisive"]["bases"].label, view["decisive"]["bases"].text))
    assert sorted(out["metrics"]) == sorted(expected)  # every metric on screen comes from the view
    table = view["per_class"]
    assert [list(table.columns)] + [charts.cells(r) for r in table.rows] in out["tables"]
    l1 = charts.SEPARATOR.join(f"**{n.label}:** {n.text}" for n in view["rule_l1"])  # screen() unescapes
    assert view["rule_l1"] and any(l1 in m and "rule L1" in m for m in out["markdown"]), out["markdown"]
    sources = out["tables"][-1]
    assert sources[0] == ["Shown as", "File", "Key"]
    for num in views.numbers(view):
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in sources[1:]), num
    assert any("synthetic demo, not data" in i for i in out["info"])
    assert sum(c.startswith("Synthetic demo, not data: ") for c in out["captions"]) == 3
    assert len(at.get("image")) == 3  # the three demo charts, rendered in memory by st.pyplot
    assert any("Illustration, your inputs" in i for i in out["info"])
    assert "**Illustration, your inputs:** estimated share of buggy runs = 0.286" in out["markdown"]
    assert fx.BLIND not in out["text"] and fx.NOT_SHOWN not in out["text"]


@pytest.mark.slow
def test_the_rogan_gladen_sliders_compute_live_and_refuse_below_chance(root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root)
    at = run(PAGE7)
    assert [s.value for s in at.slider] == [0.8, 0.9, 0.3]
    at.slider[2].set_value(0.5).run()
    expected = views.fmt(float(more_views.rogan_gladen(0.8, 0.9, 0.5)))
    assert f"**Illustration, your inputs:** estimated share of buggy runs = {expected}" in screen(at)["markdown"]
    at.slider[0].set_value(0.4).run()
    at.slider[1].set_value(0.6).run()
    assert ("**Illustration, your inputs:** estimated share of buggy runs = not computed (Se + Sp must be above one)"
            in screen(at)["markdown"])
    assert not at.exception and len(at.error) == 0


@pytest.mark.slow
def test_page_eight_shows_four_simulation_numbers_and_the_quoted_headings(root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root)
    at = run(PAGE8)
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) == 0
    out = screen(at)
    view = more_views.what_comes_next(root)
    assert out["markdown"][0] == f"**{view['takeaway'].text}**"
    assert sorted(out["metrics"]) == sorted((n.label, n.text) for n in view["design"])
    assert len(out["metrics"]) == 4
    assert any(i.startswith("**Design simulation, no data.**") for i in out["info"])
    for step in view["steps"]:
        for point in step.points:
            assert any(f"- {point}" in m for m in out["markdown"]), point
        for cite in step.cites:
            assert any(f"**Plan heading:** {cite.text}" in m for m in out["markdown"]), cite.text
    assert "9.87" not in out["text"] and fx.NOT_SHOWN not in out["text"] and "77" in out["text"]
    sources = out["tables"][-1]
    for num in views.numbers(view):
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in sources[1:]), num


@pytest.mark.slow
@pytest.mark.parametrize("page", [PAGE7, PAGE8])
def test_pages_seven_and_eight_refuse_to_render_when_telemetry_is_on(page, root, monkeypatch, safe_streamlit):
    safe_streamlit.set_option("browser.gatherUsageStats", True)
    monkeypatch.setattr(loader, "ROOT", root)
    at = run(page)
    assert not at.exception and len(at.error) == 1 and len(at.title) == 0 and len(at.metric) == 0


@pytest.mark.slow
@pytest.mark.parametrize("page", [PAGE7, PAGE8])
def test_pages_seven_and_eight_read_only_allowlisted_files_and_no_database(page, root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root)
    seen: list[Path] = []
    real = io.open

    def spy(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            seen.append(Path(file).resolve())
        return real(file, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise AssertionError("a page opened a database")

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    monkeypatch.setattr(sqlite3, "connect", refuse)
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    allowed = {fx.doc_path(root, n).resolve() for n in loader.ALLOWLIST}
    in_root = {p for p in seen if root.resolve() in p.parents}
    assert in_root and in_root <= allowed
    in_repo = {p.relative_to(REPO).as_posix() for p in seen if REPO in p.parents and ".venv" not in p.parts}
    assert in_repo <= {f"app/pages/{page.name}", ".streamlit/config.toml"}
