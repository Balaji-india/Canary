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
    v = all_views["rq1"]
    assert [r.text for r in v["headline"][:2]] == ["23 of 25", "8 of 12"]
    assert v["headline"][2].text == "0.123" and v["headline"][2].interval.value == [-0.052, 0.317]
    assert v["headline"][0].interval_name == "90% interval"
    assert [r["model"].text for r in v["comparison"]] == ["fake-model:1b", "other-model:2b"]
    assert [r["recall"].text for r in v["comparison"]] == ["23 of 25", "19 of 25"]
    assert [i.data for i in v["figures"]] == [fx.PNG_RECALL, fx.PNG_SPECIFICITY]
    assert [i.source for i in v["figures"]] == ["eval/figures/rq1_recall.png", "eval/figures/rq1_specificity.png"]


def test_bugs_page_shows_ten_classes_by_two_tiers_and_the_decoy_proof_only(all_views):
    v = all_views["bugs_and_controls"]
    table = v["catalog"]
    assert [row[0] for row in table.rows] == fx.CLASSES
    assert [len(row) for row in table.rows] == [4] * 10
    assert table.rows[3][2].text == "made-up obvious bug 3" and table.rows[3][3].key == ("B04", "subtle")
    assert [p["name"] for p in v["plans"]] == list(fx.page_documents()["decoy_proof"]["script_features"])
    assert v["plans"][1]["features"].rows[1][1].text == "0.181"
    text = repr(v)
    assert fx.NOT_SHOWN not in text and "result_features" not in text and "effect" not in text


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
