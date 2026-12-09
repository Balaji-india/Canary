"""Demo frontend, Amendment 2 ("Canary in the coal mine", 9 Dec 2026): the redesign keeps every rule.

All slow (the 6 Dec timing decision: no new fast test before the review). (a) every page link on Home points to a
page that exists; (b) raw HTML only in app/ui.py, built from static constants with nothing external in them, and no
components.html anywhere; (c) every must-keep honesty label of Amendment 2 item 8 is still on its page, word for
word, and each honesty box keeps its element type inside its colour wrapper; (d) the stylesheet switches all motion
off for prefers-reduced-motion. Pages render in AppTest against the made-up repositories of tests/app_fixtures.py,
never the real data/ folder.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from app import loader, more_views, ui, views
from tests import app_fixtures as fx
from tests.test_app_pages import plain
from tests.test_app_views import edited_root, headline_says_how

pytestmark = pytest.mark.slow

REPO = Path(loader.__file__).resolve().parents[1]
APP_DIR = REPO / "app"
SAFE_OPTIONS = {"browser.gatherUsageStats": False, "server.address": "127.0.0.1", "server.headless": True,
                "server.showEmailPrompt": False}


@pytest.fixture
def safe_streamlit():
    from streamlit import config as st_config
    old = {name: st_config.get_option(name) for name in SAFE_OPTIONS}
    for name, value in SAFE_OPTIONS.items():
        st_config.set_option(name, value)
    yield
    for name, value in old.items():
        st_config.set_option(name, value)


def run(path: Path):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(path), default_timeout=60).run()


def screen(at) -> dict:
    markdown = [plain(m.value) for m in at.markdown]
    return {"markdown": markdown, "info": [plain(i.value) for i in at.info],
            "warning": [plain(w.value) for w in at.warning], "captions": [plain(c.value) for c in at.caption],
            "subheaders": [s.value for s in at.subheader], "metrics": [m.label for m in at.metric],
            "titles": [t.value for t in at.title]}


# ---- (a) Home's page links ------------------------------------------------------------------------------------------

def test_every_page_link_on_home_points_to_an_existing_page(safe_streamlit):
    tree = ast.parse((APP_DIR / "Home.py").read_text(encoding="utf-8"))
    (works,) = [n.value for n in tree.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "WORKS"]
    rows = ast.literal_eval(works)
    targets = [row[3] for row in rows]
    assert len(rows) == 10 and all(t.startswith("pages/") and (APP_DIR / t).is_file() for t in targets), targets
    names = {p.stem.split("_", 1)[1].replace("_", " ") for p in (APP_DIR / "pages").glob("*.py")}
    assert {row[4] for row in rows} <= names | {"RQ1"}  # each link is labelled with its page's sidebar name
    links = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "st.page_link"]
    assert links == ["st.page_link(page, label=f'See it: {page_name}')"]  # the one call, fed only from WORKS
    at = run(APP_DIR / "Home.py")
    assert not at.exception and len(at.error) == 0
    shown = [p.proto.page for p in at.get("page_link")]
    assert shown == [Path(t).stem.split("_", 1)[1] for t in targets]  # Streamlit's URL name of each target page
    assert {row[1] for row in rows} <= set(ui.STATUS_WORDS)  # only the fixed status words


# ---- (b) raw HTML only in app/ui.py, static and local ---------------------------------------------------------------

def app_files() -> list[Path]:
    return sorted(APP_DIR.rglob("*.py"))


def test_raw_html_appears_only_in_ui_and_nothing_uses_components_html():
    for path in app_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        unsafe = [n for n in ast.walk(tree) if isinstance(n, ast.keyword) and n.arg == "unsafe_allow_html"]
        html = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "html"]
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        modules = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert "components" not in attrs and not [m for m in names | modules if "components" in m], path.name
        if path.name != "ui.py":
            assert not unsafe and not html, path.name
    tree = ast.parse((APP_DIR / "ui.py").read_text(encoding="utf-8"))
    # ui.py imports nothing (so no file value can reach it) and never formats text with .format
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert [ast.unparse(n) for n in imports] == ["from __future__ import annotations"]
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "format"]
    # every raw-HTML call sends a module constant (or a constant wrapped in literal tags), never a parameter
    constants = {"CSS", "HERO", "CHAIN_LINKS"}
    raw_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and (
        ast.unparse(n.func) == "st.html" or any(k.arg == "unsafe_allow_html" for k in n.keywords))]
    assert len(raw_calls) == 3  # the stylesheet, the hero, the chain links
    for call in raw_calls:
        used = {n.id for n in ast.walk(call.args[0]) if isinstance(n, ast.Name)}
        literal = [n.value for n in ast.walk(call.args[0]) if isinstance(n, ast.Constant)]
        assert used and used <= constants and all(isinstance(v, str) for v in literal), ast.unparse(call)
    # f-strings in ui.py only build container keys and an error message, never HTML
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for f in (n for n in ast.walk(node) if isinstance(n, ast.JoinedStr)):
                assert ast.unparse(f).startswith(("f'cn-", "f'pill-", "f'limit-", "f'synthetic-", "f'passed-",
                                                  "f'plain-", "f'not a status word")), ast.unparse(f)


@pytest.mark.parametrize("name", ["CSS", "HERO", "CHAIN_LINKS"])
def test_the_html_and_css_constants_load_nothing_from_outside(name):
    text = getattr(ui, name)
    for url in re.findall(r"https?://[^\s'\")]+", text):
        assert url.startswith(("http://127.0.0.1", "http://localhost")), url
    low = text.lower()
    assert "@import" not in low and "<script" not in low and "javascript:" not in low
    assert "<iframe" not in low and "<img" not in low and "<link" not in low and "src=" not in low
    assert not re.search(r"\son[a-z]+\s*=", low), "event attribute"
    for target in re.findall(r"url\(([^)]*)\)", text):
        assert target.strip("'\" ").startswith(("#", "data:")), target  # a local gradient or inline data only
    assert not re.search(r"\{[A-Za-z_][A-Za-z_0-9]*\}", text) and "{%" not in text  # no placeholder left unfilled


# ---- (c) the must-keep labels (Amendment 2 item 8) -----------------------------------------------------------------

HOME_STATEMENTS = [
    "- **Shown:** finished, already-analysed work only. Every number carries its source file and key.",
    "- **Not shown:** the sealed hidden-truth bank for RQ4 and anything still blind. It stays sealed until its review.",
    "- **Read-only:** this app reads an allowlist of files and verifies the ledger read-only. It writes nothing and "
    "calls no model.",
]


def test_home_keeps_its_three_statements(safe_streamlit):
    out = screen(run(APP_DIR / "Home.py"))
    (box,) = [m for m in out["markdown"] if m.startswith("- **Shown:**")]
    assert box.split("\n") == [plain(s) for s in HOME_STATEMENTS]
    assert out["titles"] == ["Canary"]


@pytest.fixture(scope="module")
def page_root(tmp_path_factory):
    return fx.build_page_root(tmp_path_factory.mktemp("polish") / "repo")


@pytest.fixture(scope="module")
def root_3b(tmp_path_factory):
    return fx.build_part3b_root(tmp_path_factory.mktemp("polish3b") / "repo")


def test_page_five_keeps_the_exploratory_labels(page_root, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", page_root)
    out = screen(run(APP_DIR / "pages" / "5_Ceiling.py"))
    assert "Breakdown (exploratory)" in out["subheaders"]
    (box,) = out["info"]
    assert "exploratory" in box.lower() and box.endswith("Not part of the locked test.")
    assert "**Canaries flagged per class (exploratory)**" in out["markdown"]


def test_page_six_keeps_its_takeaway_bracket_limits_and_batches_label(page_root, tmp_path, monkeypatch,
                                                                       safe_streamlit):
    def passed(d):  # the real file's shape: passed, every chain canary fired, the note says how it counts
        d["bars"].update(outcome="PASSED")
        d["bars"]["recall_fired_chain"].update(successes=43)
        headline_says_how(d)

    copy = edited_root(page_root, tmp_path, "tripwire_test", passed)
    monkeypatch.setattr(loader, "ROOT", copy)
    view = views.tripwires(copy)
    out = screen(run(APP_DIR / "pages" / "6_Tripwires.py"))
    assert out["markdown"][0] == f"**{view['takeaway'].text}**"
    assert out["markdown"][0].endswith("(the file counts a clean run that fired or could not be verified as not "
                                       "passed).**")
    for item in (view["b09"], view["held_out"], view["rule_note"]):
        assert f"**{item.label}:** {item.text}" in out["markdown"], item.label
    (box,) = out["warning"]
    assert box == (f"Read with care: **{view['c6']['label']}**. Each side has its own runs, its own k of n and its "
                   "own interval.")
    assert "not a paired comparison" in view["c6"]["label"]


def test_page_seven_keeps_synthetic_illustration_and_pooled_beside_worst(root_3b, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root_3b)
    out = screen(run(APP_DIR / "pages" / "7_Trust_and_drift.py"))
    assert ("The three charts below are a **synthetic demo, not data**: made-up records in code "
            "(canary.drift.demo_scenarios), each built so that exactly one rule fires once.") in out["info"]
    assert sum(c.startswith("Synthetic demo, not data: ") for c in out["captions"]) == 3
    assert any(i.startswith("**Illustration, your inputs.**") and i.endswith(
        "The sliders start at made-up illustration values, not results.") for i in out["info"])
    assert any(m.startswith("**Illustration, your inputs:** estimated share of buggy runs = ") for m in out["markdown"])
    intro = [m for m in out["markdown"] if "rate used as a design input" in m]
    assert intro and "A pooled count is never shown without the reviewer's worst class beside it." in intro[0]
    assert any(m.startswith("**Status:**") for m in out["markdown"])
    metrics = out["metrics"]
    pooled = [i for i, label in enumerate(metrics) if label.endswith(": pooled over the classes")]
    assert pooled
    for i in pooled:  # the worst class sits right after its pooled count, for the same reviewer
        reviewer = metrics[i].split(":")[0]
        assert metrics[i + 1].startswith(f"{reviewer}: worst class "), metrics[i:i + 2]


def test_page_eight_keeps_the_design_simulation_label(root_3b, monkeypatch, safe_streamlit):
    monkeypatch.setattr(loader, "ROOT", root_3b)
    out = screen(run(APP_DIR / "pages" / "8_What_comes_next.py"))
    assert out["info"] == ["**Design simulation, no data.** These numbers set up the RQ4 analysis before any review; "
                           "none comes from the sealed bank."]
    assert any("The bank of runs is built and sealed; nothing of it has been reviewed or shown." in m
               for m in out["markdown"])
    steps = more_views.what_comes_next(root_3b)["steps"]
    assert not [p for s in steps for p in (s.words, *s.points) if "your " in p]  # student-neutral (Amendment 2)


@pytest.mark.parametrize("page, boxes", [
    ("5_Ceiling.py", {"st.info": "charts.ui.limit"}),
    ("6_Tripwires.py", {"st.warning": "charts.ui.limit"}),
    ("7_Trust_and_drift.py", {"st.info": "charts.ui.synthetic"}),
    ("8_What_comes_next.py", {"st.info": "charts.ui.synthetic"}),
])
def test_each_honesty_box_keeps_its_element_type_inside_its_colour_wrapper(page, boxes):
    tree = ast.parse((APP_DIR / "pages" / page).read_text(encoding="utf-8"))
    found = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.With):
            context = node.items[0].context_expr
            if not isinstance(context, ast.Call):  # a column (`with left:`) is no colour wrapper
                continue
            wrapper = ast.unparse(context.func)
            inner = [ast.unparse(n.value.func) for n in node.body if isinstance(n, ast.Expr)
                     and isinstance(n.value, ast.Call)]
            for call, wanted in boxes.items():
                if call in inner:
                    assert wrapper == wanted, (page, call, wrapper)
                    found += 1
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert found == sum(calls.count(call) for call in boxes) > 0


# ---- (d) reduced motion -------------------------------------------------------------------------------------------

def test_the_stylesheet_switches_all_motion_off_for_reduced_motion():
    css = ui.CSS
    start = css.index("@media (prefers-reduced-motion: reduce)")
    block = css[start:]
    assert "animation:none !important" in block and "transition:none !important" in block
    assert "*,*::before,*::after{" in block
    assert css.count("@keyframes") >= 5 and "prefers-reduced-motion" in ui.REDUCED_MOTION_CSS
