"""Demo frontend, Part 3b: page 2, the lab notebook (app/more_views.py `lab_notebook`, `verify_now`).

Fast, on a made-up repository in tmp_path whose ledger has the real first entries' shapes (tests/app_fixtures.py
`build_notebook_root`): H9 (every shown value equals its ledger key, read here independently with sqlite), only seq
1-12, no raw payload or run ID, the takeaway's claims only when the entries make them true, the read-only verify with
the C1 fields only and anew on every call, spies (files, sqlite, folder listing, socket). Slow: AppTest of the page,
before and after the button. Design: docs/plans/demo_frontend.md (sections 3, 6 and 8; C1; decision 6; amendment 1).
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
from contextlib import closing
from pathlib import Path

import pytest

import app.more_views
from app import loader, more_views, views
from tests import app_fixtures as fx

REPO = Path(loader.__file__).resolve().parents[1]
PAGE = REPO / "app" / "pages" / "2_Lab_notebook.py"
C1_FIELDS = {"status", "entries", "anchor_entry", "anchor_match", "head"}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    return fx.build_notebook_root(tmp_path_factory.mktemp("notebook") / "repo")


@pytest.fixture(scope="module")
def notebook(root):
    return more_views.lab_notebook(root)


def ledger_value(root: Path, key: tuple):
    """The value at a page-2 key ('seq n', field, ...) read straight from the fixture database (not via the app)."""
    seq = int(key[0].split()[1])
    with closing(sqlite3.connect(fx.ledger_db(root))) as db:
        row = db.execute("SELECT seq, status, payload FROM ledger WHERE seq = ?", (seq,)).fetchone()
    value = {"seq": row[0], "status": row[1], "payload": json.loads(row[2])}
    for part in key[1:]:
        value = value[part]
    return value


# ---- H9 and what may be shown ---------------------------------------------------------------------------------------

def test_every_shown_value_equals_its_ledger_key(notebook, root):
    shown = views.numbers(notebook)
    assert shown
    for num in shown:
        assert num.file == loader.LEDGER_DB
        assert num.value == ledger_value(root, num.key), num
    shorts = [n for n in shown if isinstance(n, more_views.Short)]
    assert [s.text for s in shorts] == [h[:12] for h in fx.NOTEBOOK_SHA]


def test_the_timeline_is_seq_1_to_12_with_only_the_needed_fields(notebook):
    table = notebook["timeline"]
    assert [row[0].value for row in table.rows] == list(range(1, 13))
    assert [row[1].value for row in table.rows] == [s for _, s, _ in fx.notebook_payloads()]
    labels = [[item.label for item in row[2].items] for row in table.rows]
    assert labels[0] == ["Hypothesis"] and labels[1] == ["Pre-registration SHA-256 (first 12 characters)"]
    assert labels[2] == ["Run", "Verdict", "Reason"]
    assert labels[5] == ["Run", "Verdict", "Mean effect", "Interval", "Alpha"]
    assert labels[9] == ["Cause"]
    assert labels[10] == labels[11] == ["Reviewer role", "Audit verdict", "Bug class", "Confidence"]
    assert row_text(table.rows[5]) == ("Run: ok; Verdict: inconclusive; Mean effect: 0.024; Interval: -0.023 to "
                                       "0.071; Alpha: 0.070")


def row_text(row) -> str:
    return row[2].text


def test_no_raw_payload_run_id_or_later_entry_reaches_the_view(notebook):
    texts = [n.text if hasattr(n, "text") else str(n.value) for n in views.numbers(notebook)]
    texts += [notebook["takeaway"].text] + [row_text(r) for r in notebook["timeline"].rows]
    assert not [t for t in texts if fx.BLIND in t or fx.NOT_SHOWN in t]
    keys = [views.key_text(n.key) for n in views.numbers(notebook)]
    assert not [k for k in keys if "run_id" in k or "evidence" in k or k.endswith("payload") or ".prereg." in k]
    assert {n.key[0] for n in views.numbers(notebook)} <= {f"seq {i}" for i in range(1, 13)}


def test_the_sources_rows_name_every_shown_values_key(notebook):
    rows = more_views.source_rows(notebook)
    for num in views.numbers(notebook):
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in rows), num
    (take,) = [r for r in rows if r[0] == "Takeaway line"]
    assert "three = entries with status proposed" in take[2] and "two = entries with status audited" in take[2]


# ---- the takeaway ------------------------------------------------------------------------------------------------------

def test_the_takeaway_tells_the_loop_from_the_entries(notebook, root):
    t = notebook["takeaway"]
    assert t.text == ("The loop really ran: three hypotheses were proposed, locked by SHA-256 and run; one run "
                      "crashed and went to the graveyard; the Skeptic (skeptic_x) audited the other two and flagged "
                      "both, naming B04. Every entry is hash-chained to the one before, so a quiet edit fails the "
                      "check below.")
    assert [d.text for d in t.derived] == ["three", "one", "two"]
    assert all(n.value == ledger_value(root, n.key) for n in t.parts())
    assert "false alarm" not in t.text and "no planted bug" not in t.text and "clean" not in t.text


def edited_ledger(tmp_path: Path, change) -> Path:
    """A copy of the notebook repository whose first 12 entries are rewritten by `change(list)` (chain rebuilt)."""
    copy = fx.build_page_root(tmp_path / "repo")
    payloads = fx.notebook_payloads()
    change(payloads)
    db = fx.ledger_db(copy)
    db.unlink(missing_ok=True)
    led = __import__("canary.ledger", fromlist=["Ledger"]).Ledger(db, anchor_path=fx.anchor_file(copy))
    for hypothesis_id, status, payload in payloads:
        led.append(hypothesis_id, status, payload)
    return copy


@pytest.mark.parametrize("change", [
    lambda p: p[11][2]["audit"].update(verdict="pass"),        # one audit passes: not "flagged both"
    lambda p: p[10][2]["audit"].update(bug_class="B02"),       # two classes: not "naming B04"
    lambda p: p[9][2].update(run_id=fx.NOTEBOOK_RUNS[1]),      # the graveyard holds another run, not the crashed one
])
def test_the_story_is_dropped_when_the_entries_do_not_make_it_true(tmp_path, change):
    t = more_views.lab_notebook(edited_ledger(tmp_path, change))["takeaway"]
    assert t.text == ("The first ledger entries record: three proposed, three preregistered, three ran, one "
                      "graveyard, two audited. Every entry is hash-chained to the one before, so a quiet edit fails "
                      "the check below.")
    assert "really ran" not in t.text and "flagged" not in t.text


# ---- the verify button: C1 fields only, read-only, anew each time --------------------------------------------------

def test_verify_shows_only_the_c1_fields_equal_to_the_read_only_verify(root):
    check = more_views.verify_now(root)
    assert set(check) == C1_FIELDS
    result = loader.ledger_verify_ro(root)
    assert result.ok and check["status"].value == "OK"
    assert (check["entries"].value, check["anchor_entry"].value, check["anchor_match"].value) == (
        result.entries, result.anchor_entry, result.anchor_match) == (30, 30, True)
    assert check["head"].text == result.head_hash12 and len(check["head"].text) == 12
    assert all(n.file == loader.LEDGER_DB and n.key[0] == more_views.VERIFY_KEY for n in views.numbers(check))


def test_verify_runs_anew_on_every_call(root, monkeypatch):
    calls = []
    real = loader.ledger_verify_ro

    def counting(r=None):
        calls.append(r)
        return real(r)

    monkeypatch.setattr(loader, "ledger_verify_ro", counting)
    more_views.verify_now(root)
    more_views.verify_now(root)
    assert len(calls) == 2


def test_a_rewritten_chain_shows_failed_and_no_problem_text(root, tmp_path):
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    fx.rewrite_from(fx.ledger_db(copy), 20, {"note": "edited"})
    check = more_views.verify_now(copy)
    assert check["status"].value == "FAILED" and check["anchor_match"].value is False
    texts = [n.text if hasattr(n, "text") else str(n.value) for n in views.numbers(check)]
    assert not [t for t in texts if "entry" in t or "anchor:" in t]


def test_verify_and_the_notebook_write_nothing(root):
    db = fx.ledger_db(root)
    before = (db.read_bytes(), db.stat().st_mtime_ns, fx.anchor_file(root).read_bytes())
    more_views.lab_notebook(root)
    more_views.verify_now(root)
    assert (db.read_bytes(), db.stat().st_mtime_ns, fx.anchor_file(root).read_bytes()) == before
    assert not db.with_name(db.name + "-journal").exists() and not db.with_name(db.name + "-wal").exists()


def test_an_unreadable_ledger_gives_a_view_error_not_a_traceback(tmp_path):
    copy = fx.build_page_root(tmp_path / "repo")
    fx.ledger_db(copy).unlink()
    with pytest.raises(views.ViewError, match="cannot be read read-only"):
        more_views.lab_notebook(copy)
    assert more_views.verify_now(copy)["status"].value == "FAILED"


# ---- spies (imported first, then patched: C4) ---------------------------------------------------------------------

def both(root):
    more_views.lab_notebook(root)
    more_views.verify_now(root)


def test_the_only_sql_is_the_loaders_read_only_selects(root, monkeypatch):
    seen = []
    real = sqlite3.connect

    class Recording:
        def __init__(self, con):
            self.con = con

        def execute(self, sql, *args):
            seen.append(" ".join(sql.split()))
            return self.con.execute(sql, *args)

        def close(self):
            self.con.close()

    def spy(target, *args, **kwargs):
        assert str(target).endswith("canary.db?mode=ro") and kwargs.get("uri") is True, target
        return Recording(real(target, *args, **kwargs))

    monkeypatch.setattr(sqlite3, "connect", spy)
    both(root)
    assert seen == ["SELECT seq, hypothesis_id, status, payload, created_at FROM ledger WHERE seq BETWEEN ? AND ? "
                    "ORDER BY seq",
                    "SELECT seq, hypothesis_id, status, payload, created_at, prev_hash, hash FROM ledger ORDER BY seq"]


def test_only_the_anchor_file_is_opened(root, monkeypatch):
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
    assert mine == {fx.anchor_file(root).resolve()}


def test_no_folder_is_listed_and_no_socket_is_opened(root, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("listed a folder or opened a socket")

    for owner, attr in ((os, "scandir"), (os, "listdir"), (os, "walk"), (glob, "glob"), (Path, "glob"),
                        (Path, "iterdir"), (socket.socket, "connect"), (socket, "create_connection")):
        monkeypatch.setattr(owner, attr, refuse)
    both(root)


# ---- static: the page --------------------------------------------------------------------------------------------

def tree() -> ast.Module:
    return ast.parse(PAGE.read_text(encoding="utf-8"))


def test_page_two_reads_only_through_its_views_and_has_one_button():
    t = tree()
    called = [ast.unparse(n.func) for n in ast.walk(t) if isinstance(n, ast.Call)]
    assert "charts.load(st, more_views.lab_notebook)" in [ast.unparse(n) for n in ast.walk(t) if
                                                          isinstance(n, ast.Call)]
    assert called.count("st.button") == 1
    assert not [c for c in called if c.startswith(("loader", "st.cache", "st.session_state", "st.slider",
                                                    "st.pyplot", "st.image", "st.table", "st.metric", "st.dataframe",
                                                    "st.html"))]
    imports = {f"{n.module}.{a.name}" for n in ast.walk(t) if isinstance(n, ast.ImportFrom) for a in n.names}
    imports |= {a.name for n in ast.walk(t) if isinstance(n, ast.Import) for a in n.names}
    assert imports == {"streamlit", "app.charts", "app.guard", "app.more_views"}
    assert "cache" not in PAGE.read_text(encoding="utf-8").replace("nothing is cached", "")
    (branch,) = [n for n in t.body if isinstance(n, ast.If)]
    assert ast.unparse(branch.test) == "st.button('Verify chain now')"
    assert "charts.load(st, more_views.verify_now)" in ast.unparse(branch)  # the verify runs inside the click only


# ---- slow: AppTest of page 2 ---------------------------------------------------------------------------------------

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


def run_page():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(PAGE), default_timeout=60).run()


def screen_text(at) -> str:
    from tests.test_app_pages import plain
    return " ".join([t.value for t in at.title] + [s.value for s in at.subheader] + [plain(m.value) for m in at.markdown]
                    + [plain(c.value) for c in at.caption] + [e.value for e in at.error]
                    + [f"{m.label} {m.value} {m.proto.help}" for m in at.metric])


@pytest.mark.slow
def test_page_two_shows_the_timeline_takeaway_and_sources_and_nothing_blind(root, monkeypatch, safe_streamlit):
    from app import charts
    from tests.test_app_pages import md_tables, plain
    monkeypatch.setattr(loader, "ROOT", root)
    at = run_page()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) == 0 and len(at.metric) == 0  # nothing is verified before the click
    view = more_views.lab_notebook(root)
    assert plain(at.markdown[0].value) == f"**{view['takeaway'].text}**"
    tables = md_tables([m.value for m in at.markdown])
    table = view["timeline"]
    assert [list(table.columns)] + [charts.cells(r) for r in table.rows] in tables
    sources = tables[-1]
    assert sources[0] == ["Shown as", "File", "Key"]
    for num in views.numbers(view):
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in sources[1:]), num
    text = screen_text(at)
    assert fx.BLIND not in text and fx.NOT_SHOWN not in text and "run_id" not in text
    assert [b.label for b in at.button] == ["Verify chain now"]


@pytest.mark.slow
def test_the_button_verifies_live_on_every_click_and_shows_the_c1_fields(root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root)
    calls = []
    real = loader.ledger_verify_ro

    def counting(r=None):
        calls.append(r)
        return real(r)

    monkeypatch.setattr(loader, "ledger_verify_ro", counting)
    at = run_page()
    assert calls == []
    at.button[0].click().run()
    assert not at.exception and len(at.error) == 0
    metrics = {m.label: m.value for m in at.metric}
    assert metrics == {"Chain check": "OK", "Entries": "30", "Anchor entry": "30", "Anchor matches": "yes"}
    help_of = {m.label: m.proto.help for m in at.metric}
    assert help_of["Entries"] == "data/canary.db -> [\"live verify\"].entries"
    result = real(root)
    assert any(f"**Head hash:** {result.head_hash12}" == __import__("tests.test_app_pages", fromlist=["plain"]).plain(
        m.value) for m in at.markdown)
    at.button[0].click().run()
    assert len(calls) == 2  # a second click verifies again: nothing is cached
    text = screen_text(at)
    assert "[FAIL]" not in text and "proposed:" not in text


@pytest.mark.slow
def test_a_failed_verify_says_failed_with_one_error(root, tmp_path, monkeypatch, safe_streamlit):
    copy = Path(shutil.copytree(root, tmp_path / "copy"))
    fx.rewrite_from(fx.ledger_db(copy), 20, {"note": "edited"})
    monkeypatch.setattr(loader, "ROOT", copy)
    at = run_page()
    at.button[0].click().run()
    assert not at.exception and len(at.error) == 1 and "canary.ledger check" in at.error[0].value
    assert {m.label: m.value for m in at.metric}["Chain check"] == "FAILED"


@pytest.mark.slow
def test_page_two_refuses_to_render_when_telemetry_is_on(root, monkeypatch, safe_streamlit):
    safe_streamlit.set_option("browser.gatherUsageStats", True)
    monkeypatch.setattr(loader, "ROOT", root)
    at = run_page()
    assert not at.exception and len(at.error) == 1 and len(at.title) == 0 and len(at.button) == 0


@pytest.mark.slow
def test_page_two_opens_only_the_anchor_and_the_ledger_read_only(root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root)
    seen: list[Path] = []
    real = io.open

    def spy(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            seen.append(Path(file).resolve())
        return real(file, *args, **kwargs)

    connects = []
    real_connect = sqlite3.connect

    def connect(target, *args, **kwargs):
        connects.append((str(target), kwargs.get("uri")))
        return real_connect(target, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    monkeypatch.setattr(sqlite3, "connect", connect)
    at = run_page()
    at.button[0].click().run()
    assert not at.exception
    in_root = {p for p in seen if root.resolve() in p.parents}
    assert in_root == {fx.anchor_file(root).resolve()}
    in_repo = {p.relative_to(REPO).as_posix() for p in seen if REPO in p.parents and ".venv" not in p.parts}
    assert in_repo <= {"app/pages/2_Lab_notebook.py", ".streamlit/config.toml"}
    assert connects and all(t.endswith("canary.db?mode=ro") and uri is True for t, uri in connects)


# ---- static: no hand-typed numbers in the Part 3b code ------------------------------------------------------------

# Tokens with digits that are names, not results: SHA-256, class ids, RQ4, steps B3-B6, batch names, snake_case key
# names (prereg_sha256, head_hash12), rules R1-R3, a date from the schedule ("15 Dec": after the judging), a format
# spec.
NAME_TOKENS_3B = __import__("re").compile(
    r"SHA-256|\b[Bb]\d\d?\b|-[Bb]\d\b|RQ\d|rq4[\w-]*|rq1[\w-]*|task-dev-\d|tripwire-test-\d|"
    r"\b15 Dec\b|\.3f|\b[a-z]+(?:_[a-z0-9]+)+\b|\bT\d\b|\bR\d\b|\bL1\b|\b[Cc]\d\b|\bG10\b")


def hand_typed_3b(path: Path, exempt_assignments: tuple[str, ...] = ()) -> list[str]:
    """Digits in string constants (docstrings aside) once the name tokens are removed, and every float literal,
    except inside the named assignments in `exempt_assignments` (page 7's illustration constants only)."""
    from tests.test_app_views import strings_of
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    exempt = {id(c) for n in ast.walk(tree) if isinstance(n, ast.Assign)
              and [ast.unparse(t) for t in n.targets][:1] and ast.unparse(n.targets[0]) in exempt_assignments
              for c in ast.walk(n.value)}
    exempt_strings = {c.value for n in ast.walk(tree) if id(n) in exempt for c in [n]
                      if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    found = [s for s in strings_of(path) if s not in exempt_strings
             and __import__("re").search(r"\d", NAME_TOKENS_3B.sub("", s))]
    found += [repr(n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, float)
              and id(n) not in exempt]
    return found


def test_page_two_and_its_views_have_no_hand_typed_numbers():
    assert hand_typed_3b(PAGE) == []
    assert hand_typed_3b(REPO / "app" / "more_views.py", ("ILLUSTRATION",)) == []
