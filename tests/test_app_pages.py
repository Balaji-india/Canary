"""Demo frontend, Part 2: pages 3-6 and app/charts.py.

Fast: static checks (each page reads only through its view, no hand-typed numbers, charts never saved, matplotlib
only in charts.py). Slow (marker chosen before building, design section 8): AppTest of each page against the made-up
repository in tmp_path, the guard refusal per page, and matplotlib rendering in memory.
Design: docs/plans/demo_frontend.md (sections 6 and 8).
"""
from __future__ import annotations

import ast
import builtins
import io
import os
import sqlite3
from pathlib import Path

import pytest

from app import loader, views
from tests import app_fixtures as fx
from tests.test_app_views import hand_typed_numbers, strings_of

REPO = Path(loader.__file__).resolve().parents[1]
APP_DIR = REPO / "app"
PAGES = {"3_RQ1.py": "rq1", "4_Bugs_and_controls.py": "bugs_and_controls", "5_Ceiling.py": "ceiling",
         "6_Tripwires.py": "tripwires"}
SAFE_OPTIONS = {"browser.gatherUsageStats": False, "server.address": "127.0.0.1", "server.headless": True,
                "server.showEmailPrompt": False}


def tree_of(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


# ---- fast, static ------------------------------------------------------------------------------------------------

def test_pages_three_to_six_exist():
    assert {p.name for p in (APP_DIR / "pages").glob("*.py")} >= set(PAGES)


@pytest.mark.parametrize("page, view", sorted(PAGES.items()))
def test_each_page_builds_its_own_view_and_touches_no_loader_or_file(page, view):
    tree = tree_of(APP_DIR / "pages" / page)
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert f"charts.load(st, views.{view})" in calls
    names = {ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not [n for n in names if n.startswith("loader") or n.startswith("views.") and n != f"views.{view}"]
    imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imports |= {f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert imports == {"streamlit", "app.charts", "app.guard", "app.views"}


@pytest.mark.parametrize("page", sorted(PAGES))
def test_pages_have_no_hand_typed_numbers(page):
    assert hand_typed_numbers(APP_DIR / "pages" / page) == []


@pytest.mark.parametrize("page", sorted(PAGES))
def test_pages_use_no_animation_or_interactive_widgets(page):
    """Static output only (design section 6): no spinners, progress bars, balloons, inputs or editable tables."""
    called = {ast.unparse(n.func) for n in ast.walk(tree_of(APP_DIR / "pages" / page)) if isinstance(n, ast.Call)}
    banned = {"st.spinner", "st.progress", "st.balloons", "st.snow", "st.toast", "st.button", "st.slider",
              "st.text_input", "st.number_input", "st.data_editor", "st.file_uploader", "st.dataframe", "st.html",
              "st.components", "st.markdown_unsafe"}
    assert not called & banned
    for node in ast.walk(tree_of(APP_DIR / "pages" / page)):
        assert not (isinstance(node, ast.keyword) and node.arg == "unsafe_allow_html"), page


def test_charts_are_never_saved_and_pyplot_is_never_imported():
    """Figures stay in memory: no savefig, imsave or file write in app code; Streamlit's st.pyplot renders them."""
    for path in sorted(APP_DIR.rglob("*.py")):
        tree = tree_of(path)
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not attrs & {"savefig", "imsave", "print_png", "print_figure", "write_bytes", "write_text"}, path.name
        modules = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        modules |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert "matplotlib.pyplot" not in modules, path.name
        if path.name != "charts.py":
            assert not {m for m in modules if m.startswith("matplotlib")}, path.name


def test_charts_hold_no_hand_typed_numbers_in_text():
    """Review fix: the drawing module's strings carry no digits except colour codes (its floats are sizes)."""
    strings = [s for s in strings_of(APP_DIR / "charts.py")
               if not (s.startswith("#") and len(s) == 7)]
    assert [s for s in strings if any(ch.isdigit() for ch in s)] == []


def test_charts_choose_the_agg_backend_before_importing_figures():
    tree = tree_of(APP_DIR / "charts.py")
    body = [ast.unparse(n) for n in tree.body if isinstance(n, (ast.Expr, ast.Import, ast.ImportFrom))]
    assert body.index("matplotlib.use('Agg')") < body.index(
        "from matplotlib.backends.backend_agg import FigureCanvasAgg")


# ---- slow: AppTest of pages 3-6 on the made-up repository ---------------------------------------------------------

@pytest.fixture(scope="module")
def page_root(tmp_path_factory):
    return fx.build_page_root(tmp_path_factory.mktemp("pages") / "repo")


@pytest.fixture
def streamlit_options():
    from streamlit import config as st_config
    old = {name: st_config.get_option(name) for name in SAFE_OPTIONS}

    def apply(options):
        for name, value in options.items():
            st_config.set_option(name, value)

    yield apply
    apply(old)


def run_page(page: str):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(APP_DIR / "pages" / page), default_timeout=60).run()


def units(view):
    """What a page shows as one block: values, rates, estimates, gates and tables (never a bare list or dict)."""
    if isinstance(view, dict):
        for v in view.values():
            yield from units(v)
    elif isinstance(view, (list, tuple)):
        for v in view:
            yield from units(v)
    elif not isinstance(view, str):
        yield view


def rendered(at) -> dict[str, list]:
    tables = [t.value for t in at.table]
    return {
        "metrics": [(m.label, m.value) for m in at.metric],
        "captions": [c.value for c in at.caption],
        "markdown": [m.value for m in at.markdown] + [i.value for i in at.info] + [w.value for w in at.warning],
        "tables": [df.astype(str).values.tolist() for df in tables],
        "text": " ".join([t.value for t in at.title] + [s.value for s in at.subheader] + [m.value for m in at.markdown]
                         + [c.value for c in at.caption] + [i.value for i in at.info] + [w.value for w in at.warning]
                         + [f"{m.label} {m.value}" for m in at.metric] + [df.to_string() for df in tables]),
    }


@pytest.mark.slow
@pytest.mark.parametrize("page, view_name", sorted(PAGES.items()))
def test_page_shows_every_view_value_with_its_source_and_nothing_else(page, view_name, page_root, monkeypatch,
                                                                       streamlit_options):
    """H9 on screen: each unit of the view appears with its value and its source caption; no stray metric."""
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) == 0
    from app import charts
    out = rendered(at)
    view = views.PAGES[view_name](page_root)
    expected_metrics = []
    for unit in units(view):
        if isinstance(unit, views.Image):
            assert any(c == f"source: {unit.source}" for c in out["captions"]), unit.source
            continue
        if isinstance(unit, views.Table):
            rows = [charts.cells(r) for r in unit.rows]
            assert rows in out["tables"], unit.title
            assert any(c.endswith(f"source: {unit.source}") or f"source: {unit.source}" in c
                       for c in out["captions"]), unit.source
            continue
        caption = f"source: {unit.source}"
        assert any(caption in c for c in out["captions"]), caption
        label, text = (unit.rate.label, unit.rate.text) if isinstance(unit, views.Gate) else (unit.label, unit.text)
        as_metric = (label, text) in out["metrics"]
        as_note = any(f"**{label}:** {text}" in m for m in out["markdown"]) or (
            isinstance(unit, views.Num) and isinstance(unit.value, str) and any(text in m for m in out["markdown"]))
        assert as_metric or as_note, (label, text)
        if as_metric:
            expected_metrics.append((label, text))
        if isinstance(unit, (views.Rate, views.Estimate, views.Gate)):
            interval = unit.rate.interval_text if isinstance(unit, views.Gate) else unit.interval_text
            assert any(interval in c for c in out["captions"]), interval
    assert sorted(out["metrics"]) == sorted(expected_metrics)  # every number on screen comes from the view


@pytest.mark.slow
@pytest.mark.parametrize("page", sorted(PAGES))
def test_no_run_id_hidden_list_or_unshown_feature_reaches_the_screen(page, page_root, monkeypatch, streamlit_options):
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    text = rendered(run_page(page))["text"]
    assert fx.BLIND not in text and fx.NOT_SHOWN not in text and "run_id" not in text


@pytest.mark.slow
def test_page_six_labels_the_side_by_side_as_different_batches(page_root, monkeypatch, streamlit_options):
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page("6_Tripwires.py")
    assert any(views.C6_LABEL in w.value for w in at.warning)


@pytest.mark.slow
def test_page_five_labels_the_breakdown_exploratory(page_root, monkeypatch, streamlit_options):
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page("5_Ceiling.py")
    assert [i.value.split(".")[0] for i in at.info] == ["Exploratory: not part of the locked test"]
    assert any("exploratory" in s.value.lower() for s in at.subheader)


@pytest.mark.slow
@pytest.mark.parametrize("page", sorted(PAGES))
def test_pages_read_only_allowlisted_files_and_open_no_database(page, page_root, monkeypatch, streamlit_options):
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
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
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    allowed = {fx.doc_path(page_root, n).resolve() for n in loader.ALLOWLIST}
    in_root = {p for p in seen if page_root.resolve() in p.parents}
    assert in_root and in_root <= allowed
    in_repo = {p.relative_to(REPO).as_posix() for p in seen if REPO in p.parents and ".venv" not in p.parts}
    assert in_repo <= {f"app/pages/{page}", ".streamlit/config.toml"}


@pytest.mark.slow
@pytest.mark.parametrize("page", sorted(PAGES))
def test_each_page_refuses_to_render_when_telemetry_is_on(page, page_root, monkeypatch, streamlit_options):
    streamlit_options({**SAFE_OPTIONS, "browser.gatherUsageStats": True})
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page(page)
    assert not at.exception and len(at.error) == 1 and "browser.gatherUsageStats" in at.error[0].value
    assert len(at.metric) == 0 and len(at.title) == 0


@pytest.mark.slow
def test_a_page_with_a_broken_file_shows_why_and_no_numbers(page_root, tmp_path, monkeypatch, streamlit_options):
    import shutil
    copy = Path(shutil.copytree(page_root, tmp_path / "copy"))
    fx.doc_path(copy, "tripwire_test").write_text("{not json", encoding="utf-8")
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", copy)
    at = run_page("6_Tripwires.py")
    assert not at.exception and len(at.error) == 1 and at.error[0].value.startswith("Not shown:")
    assert len(at.metric) == 0


# ---- slow: matplotlib, in memory ---------------------------------------------------------------------------------

@pytest.mark.slow
def test_a_chart_renders_to_png_in_memory_and_writes_no_file(tmp_path, monkeypatch):
    from app import charts
    written: list[str] = []
    real = io.open

    def spy(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and any(m in mode for m in "wax+"):
            written.append(str(file))
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    rows = [("full", 1.0, 0.86, 0.998), ("none", 0.0, 0.0, 0.13), ("unmeasured", None, 0.05, 0.95),
            ("flat", 0.5, 0.5, 0.5)]
    fig = charts.interval_chart(rows, xlabel="share", title="t", reference=charts.CHANCE_AUC, reference_label="ref")
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png")
    assert buffer.getvalue().startswith(b"\x89PNG") and written == []
    assert type(fig.canvas).__name__ == "FigureCanvasAgg"
    ax = fig.axes[0]
    assert [t.get_text() for t in ax.get_yticklabels()] == ["full", "none", "unmeasured", "flat"]
    points = [line for line in ax.lines if line.get_marker() == "o"]
    assert [list(p.get_xdata()) for p in points] == [[1.0], [0.0], [0.5]]  # the None point is not drawn
    assert [list(line.get_xdata()) for line in ax.lines if line.get_linestyle() == "--"] == [[0.5, 0.5]]


@pytest.mark.slow
def test_the_error_bars_span_the_files_interval_exactly():
    from app import charts
    fig = charts.interval_chart([("a", 1.0, 0.25, 0.75)], xlabel="x")
    segments = [c for c in fig.axes[0].collections if c.get_segments()]
    ends = sorted({round(float(x), 9) for c in segments for seg in c.get_segments() for x, _ in seg})
    assert ends[0] == 0.25 and ends[-1] == 0.75


@pytest.mark.slow
def test_a_row_of_more_than_three_values_is_refused():
    from app import charts

    class FakeSt:
        def columns(self, n):
            raise AssertionError("must refuse before laying out")

    num = views.Num("x", 1, "f.json", ("x",))
    with pytest.raises(ValueError, match="at most 3"):
        charts.row(FakeSt(), [num] * 4)
