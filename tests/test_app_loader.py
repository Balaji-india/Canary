"""Demo frontend, Part 1: the allowlist loader, the read-only ledger verify, the startup guard and the Home page.

Design: docs/plans/demo_frontend.md (tests H1-H8, H11, H12 and change C3). Everything runs on a fake repository in
tmp_path (tests/app_fixtures.py); no test reads the real data/ folder. The spies import every module first, then
patch, and check every path under the fixture root and the repository root; files in the venv are not checked (C4).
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

import pytest

import app.guard
import app.loader
import canary.ledger
from app import guard, loader
from canary.ledger import Ledger
from tests import app_fixtures as fx

REPO = Path(loader.__file__).resolve().parents[1]
APP_DIR = REPO / "app"
VENV_PARTS = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
SAFE_OPTIONS = {"browser.gatherUsageStats": False, "server.address": "127.0.0.1", "server.headless": True,
                "server.showEmailPrompt": False}


@pytest.fixture
def root(template, tmp_path):
    """A private copy of the fake repository, for tests that change it (copying is faster than rebuilding)."""
    return Path(shutil.copytree(template, tmp_path / "repo"))


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The fake repository, built once per module. Tests that only read use it directly; never write to it."""
    return fx.build_root(tmp_path_factory.mktemp("app") / "repo")


def every_read(root: Path) -> None:
    """Call every reading function of the loader once, on the given root."""
    for name, rel in loader.ALLOWLIST.items():
        reader = {".json": loader.read_json, ".png": loader.read_png}.get(Path(rel).suffix, loader.read_text)
        reader(name, root)
    loader.bug_catalog(root)
    loader.ledger_verify_ro(root)
    loader.ledger_entries_ro(root)


def in_venv(path: Path) -> bool:
    return any(path == v or v in path.parents for v in VENV_PARTS) or "site-packages" in path.parts


def checked(paths, *roots: Path) -> list[Path]:
    """The opened paths that sit under one of the roots and outside the venv (C4)."""
    return [p for p in paths if not in_venv(p) and any(r == p or r in p.parents for r in roots)]


@pytest.fixture
def opened(monkeypatch):
    """Every path passed to open() (builtins.open and io.open, which pathlib uses), resolved."""
    seen: list[Path] = []
    real = io.open

    def spy(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            seen.append(Path(file).resolve())
        return real(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    return seen


# ---- H1: the allowlist ------------------------------------------------------------------------------------------

def test_every_allowlisted_file_exists_in_the_repo_by_stat_only():
    """Catches a typo in a path. Only a stat: no file of the real repository is opened."""
    missing = [rel for rel in loader.ALLOWLIST.values() if not (REPO / rel).is_file()]
    assert missing == []


def test_the_real_allowlist_has_no_data_file_and_only_the_simulation_under_rq4():
    rels = list(loader.ALLOWLIST.values())
    assert not [r for r in rels if r.startswith("data/")]
    assert [r for r in rels if r.startswith("eval/results/rq4/")] == ["eval/results/rq4/power.json"]
    assert not [r for r in rels if "sealed" in r or "runs/" in r or r.startswith("eval/figures/rq4")]
    assert loader.LEDGER_DB == "data/canary.db" and list(loader.DISPLAY_SEQS) == list(range(1, 13))


@pytest.mark.parametrize("rel", [
    "data/sealed.db", "data/sealed_plans/rq4-bank-1.json", "data/runs/r1/results.json", "data/tripwires/v1/r.json",
    "eval/results/rq4/review_order.json", "eval/results/rq4/b09_gate.json", "eval/results/rq4/rq4.json",
    "eval/results/rq4/run_ids.json", "eval/results/rq4/once_more.json", "eval/results/rq4/lock_manifest.json",
    "eval/figures/rq4_estimate_vs_truth.png", ".env", "../outside.json", "/abs/x.json", "C:/x.json",
    "eval\\results\\x.json", "./eval/x.json", "eval/./x.json", "eval//x.json", "eval/results/x.txt",
    "data/canary.db", "",
])
def test_a_bad_allowlist_entry_is_refused(rel):
    with pytest.raises(loader.LoaderError):
        loader.validate_allowlist({"x": rel})


@pytest.mark.parametrize("name", ["data/sealed.db", "sealed", "ledger", "../ledger_anchor.json", "LEDGER_ANCHOR",
                                  "ledger_anchor.json", "", "rq4_review_order"])
def test_a_name_outside_the_allowlist_is_refused_before_any_file_is_touched(name, template, opened):
    for call in (loader._path_for, loader.read_json, loader.read_text, loader.read_png):
        with pytest.raises(loader.LoaderError):
            call(name, template)
    assert opened == []


def test_a_file_is_read_only_as_its_own_kind(template):
    with pytest.raises(loader.LoaderError):
        loader.read_json("bug_catalog", template)
    with pytest.raises(loader.LoaderError):
        loader.read_text("fig_rq1_recall", template)
    assert loader.read_json("rq1_skeptic_a", template) == {"fixture": "rq1_skeptic_a"}
    assert loader.read_png("fig_rq1_recall", template) == fx.PNG_STUB
    assert loader.bug_catalog(template)["B01"]["name"] == "preprocessing_leakage"


def test_hidden_keys_never_reach_a_page(root):
    """Per-run lists (run IDs) and drift's provisional numbers are removed inside the loader (review fix)."""
    fx.doc_path(root, "rq1_skeptic_a").write_text(json.dumps({"reviewed": 2, "records": [{"run_id": "r1"}]}),
                                                  encoding="utf-8")
    fx.doc_path(root, "tripwire_test").write_text(json.dumps({
        "misses": [1], "false_alarms": [1], "no_op_canaries": [1], "unverifiable_canaries": [1], "runs": 3,
        "bars": {"outcome": "PASSED", "specificity": {"successes": 1, "false_alarm_runs": ["r2"]},
                 "recall_fired_chain": {"n": 1, "missed_runs": []}}}), encoding="utf-8")
    fx.doc_path(root, "drift_power").write_text(json.dumps({"status": "s", "reproduction": {"same": True},
                                                            "measured": {"x": 1}}), encoding="utf-8")
    assert loader.read_json("rq1_skeptic_a", root) == {"reviewed": 2}
    assert loader.read_json("tripwire_test", root) == {"runs": 3, "bars": {"outcome": "PASSED",
                                                       "specificity": {"successes": 1}, "recall_fired_chain": {"n": 1}}}
    assert loader.read_json("drift_power", root) == {"status": "s", "reproduction": {"same": True}}
    assert set(loader.HIDDEN_KEYS) <= set(loader.ALLOWLIST)


@pytest.mark.parametrize("inside", ["data", "eval", "eval/results", ".", ".."])
def test_a_root_inside_or_above_the_repository_is_refused(inside, opened):
    base = (REPO / inside).resolve()
    if base == REPO:
        assert loader._base(REPO) == REPO
        return
    for call in (loader.read_json, loader.read_text):
        with pytest.raises(loader.LoaderError):
            call("decisive_share" if call is loader.read_json else "bug_catalog", base)
    assert not loader.ledger_verify_ro(base).ok
    assert opened == []


def test_a_link_out_of_the_allowlisted_path_is_refused(root, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    link = fx.doc_path(root, "decisive_share")
    link.unlink()
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    with pytest.raises(loader.LoaderError):
        loader.read_json("decisive_share", root)


# ---- H2-H4, H6: spies (modules imported at the top of this file, patched here) ------------------------------------

def test_only_allowlisted_files_are_opened_and_nothing_of_the_repo(template, opened):
    every_read(template)
    allowed = {fx.doc_path(template, n).resolve() for n in loader.ALLOWLIST}
    seen = checked(opened, template.resolve(), REPO)
    assert seen and set(seen) <= allowed
    assert not checked(opened, REPO)  # with an explicit root, the real repository is never opened
    assert not [p for p in opened if p.name == ".env" or "sealed" in p.name or "sealed_plans" in p.parts
                or "runs" in p.parts]


def test_the_default_root_goes_through_the_same_allowlist(template, opened, monkeypatch):
    monkeypatch.setattr(loader, "ROOT", template)
    every_read(None)
    allowed = {fx.doc_path(template, n).resolve() for n in loader.ALLOWLIST}
    assert set(checked(opened, template.resolve(), REPO)) <= allowed


def test_the_only_database_connection_is_a_read_only_uri_on_the_ledger(template, monkeypatch):
    calls = []
    real = sqlite3.connect

    def spy(database, *args, **kwargs):
        calls.append((database, kwargs.get("uri")))
        return real(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy)
    every_read(template)
    expected = fx.ledger_db(template).resolve().as_uri() + "?mode=ro"
    assert calls and all(c == (expected, True) for c in calls)


def test_nothing_lists_a_folder(template, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a folder was listed")

    for owner, attr in ((os, "scandir"), (os, "listdir"), (os, "walk"), (glob, "glob"), (glob, "iglob"),
                        (Path, "glob"), (Path, "rglob"), (Path, "iterdir")):
        monkeypatch.setattr(owner, attr, refuse)
    every_read(template)


def test_no_socket_is_opened(template, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a socket connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    every_read(template)


# ---- H5 and C3: imports ------------------------------------------------------------------------------------------

APP_IMPORTS = {"__future__", "json", "sqlite3", "contextlib", "dataclasses", "pathlib", "yaml", "streamlit", "app",
               "canary"}
# Part 2: matplotlib only in charts.py (design sections 8-9: matplotlib rendering), nowhere else in app/.
EXTRA_IMPORTS = {"charts.py": {"matplotlib"}}
FORBIDDEN_CANARY = {"canary.llm", "canary.sealed", "canary.saboteur", "canary.trust", "canary.mixer", "canary.cli",
                    "canary.skeptic", "canary.blinding", "canary.prompts", "canary.review_tasks",
                    "canary.tripwires", "canary.tripwire_ledger", "canary.sandbox", "canary.scientist"}
NETWORK_OR_ENV = {"socket", "requests", "urllib", "http", "httpx", "dotenv", "subprocess", "ollama"}


def imports_of(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            if node.module == "canary":
                found.update(f"canary.{a.name}" for a in node.names)
    return found


def reachable_canary(start: set[str]) -> set[str]:
    """Every canary module reachable from `start` through imports (static)."""
    seen, todo = set(), [m for m in start if m.split(".")[0] == "canary"]
    while todo:
        module = todo.pop()
        if module in seen or module == "canary":
            continue
        seen.add(module)
        file = REPO.joinpath(*module.split(".")).with_suffix(".py")
        if not file.exists():
            file = REPO.joinpath(*module.split("."), "__init__.py")
        todo += [m for m in imports_of(file) if m.split(".")[0] == "canary"]
    return seen


def app_files() -> list[Path]:
    return sorted(APP_DIR.rglob("*.py"))


def test_app_code_imports_only_the_allowed_modules():
    assert app_files()
    for path in app_files():
        top = {m.split(".")[0] for m in imports_of(path)}
        allowed = APP_IMPORTS | EXTRA_IMPORTS.get(path.name, set())
        assert top <= allowed, (path.name, top - allowed)


def test_no_forbidden_canary_module_and_no_network_or_env_module_is_reachable():
    canary_modules = reachable_canary(set().union(*(imports_of(p) for p in app_files())))
    # Part 3b: canary.drift for page 7's synthetic demo (design section 7 allows it; it imports numpy and scipy only).
    assert canary_modules == {"canary.ledger", "canary.config", "canary.prereg", "canary.drift"}
    assert not canary_modules & FORBIDDEN_CANARY
    files = [REPO.joinpath(*m.split(".")).with_suffix(".py") for m in canary_modules] + app_files()
    for file in files:  # app files by path, so pages in app/pages/ are checked too (Part 2)
        assert not {m.split(".")[0] for m in imports_of(file)} & NETWORK_OR_ENV, file.name


def test_app_code_never_names_a_ledger_writer_or_the_env_file():
    for path in app_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
        assert not names & {"Ledger", "write_anchor", "open_epoch", "load_dotenv", "SealedTable"}, path.name
        denied = {id(c) for n in ast.walk(tree) if isinstance(n, ast.Assign)
                  and [ast.unparse(t) for t in n.targets] == ["FORBIDDEN_PREFIXES"] for c in ast.walk(n.value)}
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and id(n) not in denied]  # the denylist of prefixes may name .env; nothing else may
        assert not [s for s in strings if s.strip() == ".env" or s.endswith("/.env")], path.name


def test_the_one_database_connect_in_app_code_is_read_only():
    calls = []
    for path in app_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "connect":
                calls.append((path.name, ast.unparse(node)))
    assert calls == [("loader.py", "sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)")]


def page_files() -> list[Path]:
    return [APP_DIR / "Home.py"] + sorted((APP_DIR / "pages").glob("*.py"))


def test_every_page_runs_the_guard_before_showing_anything():
    """Streamlit serves each page by its own URL, so every page checks the options itself (review fix)."""
    for path in page_files():
        calls = [ast.unparse(n.value.func) for n in ast.parse(path.read_text(encoding="utf-8")).body
                 if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
        st_calls = [c for c in calls if c.startswith(("st.", "guard."))]
        assert st_calls[:2] == ["st.set_page_config", "guard.require_safe"], path.name


def test_only_the_loader_touches_files_or_databases():
    """Pages and the guard get contents from the loader only: no open, no paths, no sqlite, no loader internals."""
    for path in app_files():
        if path.name == "loader.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not {c for c in called if c in {"open", "Path", "io.open"}}, path.name
        assert not attrs & {"read_text", "read_bytes", "write_text", "write_bytes", "connect", "unlink", "mkdir"}
        assert not [a for a in attrs if a.startswith("_") and not a.startswith("__")], path.name
        assert "sqlite3" not in {m.split(".")[0] for m in imports_of(path)}, path.name


def test_the_config_file_gives_exactly_the_options_the_guard_requires():
    import tomllib
    cfg = tomllib.loads((REPO / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    options = {f"{section}.{key}": value for section, table in cfg.items() for key, value in table.items()}
    assert guard.problems(options) == []
    assert options["server.fileWatcherType"] == "none" and options["server.runOnSave"] is False


IMPORT_PROBE = r"""
import builtins, io, socket, sqlite3, json
seen = []
real_open = io.open
def spy(file, *a, **k):
    seen.append(("open", str(file)))
    return real_open(file, *a, **k)
builtins.open = io.open = spy
real_connect = sqlite3.connect
sqlite3.connect = lambda *a, **k: seen.append(("sqlite", str(a[0]))) or real_connect(*a, **k)
socket.socket.connect = lambda self, address: seen.append(("socket", str(address)))
import app.loader, app.guard
builtins.open = io.open = real_open
print(json.dumps({"seen": seen, "dotenv": "dotenv" in __import__("sys").modules}))
"""


def test_importing_the_app_modules_opens_no_file_no_database_no_socket_and_loads_no_dotenv():
    """C3: a fresh interpreter, so canary.ledger, canary.config and canary.prereg really run their import-time code."""
    done = subprocess.run([sys.executable, "-B", "-c", IMPORT_PROBE], cwd=REPO, capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout.strip().splitlines()[-1])
    assert report == {"seen": [], "dotenv": False}


# ---- H7, H8: the read-only ledger --------------------------------------------------------------------------------

def tamper(case: str, db: Path) -> None:
    con = sqlite3.connect(db)
    with con:
        if case == "edited":
            con.execute("UPDATE ledger SET payload = '{\"note\": \"changed\"}' WHERE seq = 5")
        elif case == "deleted_newest":
            con.execute("DELETE FROM ledger WHERE seq > 20")
        elif case == "missing_middle":
            con.execute("DELETE FROM ledger WHERE seq = 7")
    con.close()
    if case == "rewritten":
        fx.rewrite_from(db, 5, {"note": "rewritten"})


@pytest.mark.parametrize("case", ["honest", "edited", "deleted_newest", "missing_middle", "rewritten"])
def test_read_only_verify_finds_the_same_problems_as_ledger_verify(case, root):
    db = fx.ledger_db(root)
    tamper(case, db)
    mine = loader.ledger_verify_ro(root)
    theirs = Ledger(db, anchor_path=fx.anchor_file(root)).verify()
    assert mine.problems == theirs
    assert fx.BLIND not in str(mine)  # problems name entry numbers, never contents
    assert mine.ok is (case == "honest")
    if case == "honest":
        assert (mine.entries, mine.anchor_entry, mine.anchor_match) == (30, 30, True)
        assert str(mine).startswith("Ledger verify (read-only): OK, 30 entries, anchor entry 30 match True, head ")
    if case in ("deleted_newest", "rewritten"):
        assert mine.anchor_match is False and theirs  # the chain alone could pass; the anchor catches it


def test_an_anchor_older_than_the_head_still_matches(tmp_path):
    root = fx.build_root(tmp_path / "repo", entries=30, anchor_at=18)
    result = loader.ledger_verify_ro(root)
    assert (result.ok, result.entries, result.anchor_entry, result.anchor_match) == (True, 30, 18, True)


@pytest.mark.parametrize("text", ["not json", "{}", '{"entries": "x", "head_hash": "y"}', "[]"])
def test_an_unreadable_anchor_fails_closed_without_crashing(root, text):
    fx.anchor_file(root).write_text(text, encoding="utf-8")
    result = loader.ledger_verify_ro(root)
    assert not result.ok and not result.anchor_match and result.problems[-1].startswith("anchor: ")


def test_no_anchor_file_is_not_ok(tmp_path):
    root = fx.build_root(tmp_path / "repo", anchor_at=None)
    result = loader.ledger_verify_ro(root)
    assert (result.ok, result.anchor_entry, result.problems) == (False, None, [])


def test_verify_and_entries_write_nothing(root):
    db = fx.ledger_db(root)
    before = (db.read_bytes(), db.stat().st_mtime_ns, sorted(p.name for p in db.parent.iterdir()))
    loader.ledger_verify_ro(root)
    loader.ledger_entries_ro(root)
    assert (db.read_bytes(), db.stat().st_mtime_ns, sorted(p.name for p in db.parent.iterdir())) == before


@pytest.mark.parametrize("suffix", ["-journal", "-wal"])
def test_a_journal_beside_the_ledger_fails_closed(root, suffix):
    db = fx.ledger_db(root)
    db.with_name(db.name + suffix).write_bytes(b"")
    result = loader.ledger_verify_ro(root)
    assert not result.ok and result.entries == 0 and "cannot verify read-only" in result.problems[0]
    with pytest.raises(loader.LoaderError):
        loader.ledger_entries_ro(root)


def test_a_missing_ledger_fails_closed(root):
    fx.ledger_db(root).unlink()
    result = loader.ledger_verify_ro(root)
    assert not result.ok and "cannot verify read-only" in result.problems[0]
    assert not fx.ledger_db(root).exists()  # a read-only open never creates the file


def test_only_entries_1_to_12_are_ever_returned_and_no_later_content_leaks(template):
    entries = loader.ledger_entries_ro(template)
    assert [e["seq"] for e in entries] == list(range(1, 13))
    assert fx.BLIND not in repr(entries)
    assert fx.BLIND not in str(loader.ledger_verify_ro(template))
    assert set(loader.VerifyResult.__dataclass_fields__) == {"ok", "entries", "anchor_entry", "anchor_match",
                                                              "head_hash12", "problems"}  # C1: no status counts


# ---- H11: the guard ----------------------------------------------------------------------------------------------

def test_the_guard_accepts_the_safe_options():
    assert guard.problems(SAFE_OPTIONS) == []
    assert guard.problems({**SAFE_OPTIONS, "server.address": "localhost"}) == []


@pytest.mark.parametrize("name, value", [
    ("browser.gatherUsageStats", True), ("browser.gatherUsageStats", "false"), ("browser.gatherUsageStats", None),
    ("server.address", "0.0.0.0"), ("server.address", ""), ("server.address", None), ("server.address", "192.168.1.5"),
    ("server.headless", False), ("server.headless", None), ("server.showEmailPrompt", True),
])
def test_the_guard_refuses_an_unsafe_option(name, value):
    found = guard.problems({**SAFE_OPTIONS, name: value})
    assert len(found) == 1 and found[0].startswith(name)


def test_the_guard_refuses_a_missing_option():
    for name in guard.OPTION_NAMES:
        options = dict(SAFE_OPTIONS)
        del options[name]
        assert guard.problems(options) == [f"{name}: not set; must be {guard.REQUIRED[name][1]}"]


# ---- H12: the Home page ------------------------------------------------------------------------------------------

@pytest.fixture
def streamlit_options():
    """Set Streamlit options for one test and put the old values back."""
    from streamlit import config as st_config
    old = {name: st_config.get_option(name) for name in guard.OPTION_NAMES}

    def apply(options):
        for name, value in options.items():
            st_config.set_option(name, value)

    yield apply
    apply(old)


def run_home():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(APP_DIR / "Home.py"), default_timeout=30).run()


def test_home_renders_its_title_and_no_error(streamlit_options, opened):
    streamlit_options(SAFE_OPTIONS)
    at = run_home()
    assert not at.exception
    assert [t.value for t in at.title] == ["Canary"]  # Amendment 2, G3 (9 Dec 2026): the hero title
    assert len(at.error) == 0
    repo_files = {p.relative_to(REPO).as_posix() for p in checked(opened, REPO)}
    assert repo_files <= {"app/Home.py", ".streamlit/config.toml"}


@pytest.mark.slow
def test_home_refuses_to_render_when_telemetry_is_on(streamlit_options):
    streamlit_options({**SAFE_OPTIONS, "browser.gatherUsageStats": True})
    at = run_home()
    assert not at.exception and len(at.error) == 1 and "browser.gatherUsageStats" in at.error[0].value
    assert [t.value for t in at.title] == []
