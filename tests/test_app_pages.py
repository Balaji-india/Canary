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


def test_pages_draw_charts_images_and_tables_only_through_charts():
    """Part 3a (P2, P6): the fixed chart width and the body-size tables live in app/charts.py, so a page cannot
    bypass them."""
    for page in PAGES:
        called = {ast.unparse(n.func) for n in ast.walk(tree_of(APP_DIR / "pages" / page)) if isinstance(n, ast.Call)}
        assert not called & {"st.pyplot", "st.image", "st.table", "st.metric", "st.caption"}, page


class RecordingSt:
    """A stand-in for Streamlit that records which blocks a chart helper asks for."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
        return record

    def columns(self, n):
        import contextlib
        return [contextlib.nullcontext() for _ in range(n)]


def test_a_text_value_is_never_a_metric_beside_other_values_and_a_metric_carries_its_full_source():
    """Review fix (Part 3a, P8): a long text value (a model name) in a third of the page would be cut off as a metric,
    so beside other values it is written as a line; alone in a row it may be a metric. Numbers stay metrics with the
    full 'file -> key' as help and the short file name below."""
    from app import charts
    model = views.Num("Model", "openai/gpt-oss-120b", "eval/results/ceiling/arm_L.json", ("cells", "skeptic_d",
                                                                                         "models", 0))
    runs = views.Num("Runs", 120, "eval/results/ceiling/arm_L.json", ("cells", "skeptic_d", "runs"))
    st = RecordingSt()
    charts.row(st, [model, runs])
    kinds = [c[0] for c in st.calls]
    assert kinds == ["markdown", "caption", "metric", "caption"]
    assert plain(st.calls[0][1][0]) == "**Model:** openai/gpt-oss-120b"
    assert st.calls[2][1] == ("Runs", "120") and st.calls[2][2]["help"] == runs.source
    assert [plain(st.calls[i][1][0]) for i in (1, 3)] == ["arm_L.json", "arm_L.json"]
    st = RecordingSt()
    charts.row(st, [model])
    assert [c[0] for c in st.calls] == ["metric", "caption"] and st.calls[0][2]["help"] == model.source


def test_charts_render_at_the_fixed_width_and_fit_one_screen():
    """Part 3a (P2): every chart is CHART_WIDTH pixels wide on screen (about two-thirds of the ~900-pixel page body
    at 1366x768) and at most MAX_HEIGHT_IN inches tall at 100 pixels per inch (one screen below Streamlit's header)."""
    from app import charts
    assert charts.CHART_WIDTH <= 2 * 900 / 3 and charts.FIG_WIDTH_IN * charts.PX_PER_INCH == charts.CHART_WIDTH
    assert charts.MAX_HEIGHT_IN * charts.PX_PER_INCH <= 768 - 150
    tree = tree_of(APP_DIR / "charts.py")
    # Part 3b (F3): page 3's stored RQ1 figures are shown at the full content width by `image_full`, the one
    # exception; every other chart or image call keeps the fixed width.
    full = {id(n) for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "image_full" for n in ast.walk(f)}
    widths = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("st.pyplot", "st.image"):
            width = {k.arg: ast.unparse(k.value) for k in node.keywords}.get("width")
            widths.append(width)
            assert width == ("FULL_WIDTH" if id(node) in full else "CHART_WIDTH")
    assert widths.count("FULL_WIDTH") == 1 and widths.count("CHART_WIDTH") >= 2
    many = [(f"B{i:02d}", 0.5, 0.25, 0.75) for i in range(1, 31)]
    for fig in (charts.interval_chart(many, xlabel="x"),
                charts.paired_chart([r[0] for r in many], [("a", [r[1:] for r in many]), ("b", [r[1:] for r in many])],
                                    xlabel="x")):
        width, height = fig.get_size_inches()
        assert width == charts.FIG_WIDTH_IN and height <= charts.MAX_HEIGHT_IN
    width, height = charts.interval_chart(many[:4], xlabel="x").get_size_inches()
    assert height < charts.MAX_HEIGHT_IN  # a short chart stays short


def test_markdown_escaping_keeps_file_text_as_typed():
    from app import charts
    for text in ("X_train/y_train", "a | b", "$x$", "[link](http://x)", "![img](http://x/a.png)", "**bold**", "<b>", "feature = y + noise",
                 "0.500 to 0.500", "-0.021"):
        assert plain(charts.escape(text)) == text == charts.unescape(charts.escape(text))
        assert not [ch for i, ch in enumerate(charts.escape(text)) if ch in "_*|$[]<>"
                    and (i == 0 or charts.escape(text)[i - 1] != "\\")]
    assert md_tables([charts.md_table(("A", "B"), [("x|y", "z_1")])]) == [[["A", "B"], ["x|y", "z_1"]]]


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


PUNCT = set(__import__("string").punctuation)


def plain(markdown: str) -> str:
    """What the reader sees of a Markdown source: backslash escapes removed. Written here, not taken from
    app.charts, so the test does not trust the code it checks."""
    out, i = [], 0
    while i < len(markdown):
        if markdown[i] == "\\" and i + 1 < len(markdown) and markdown[i + 1] in PUNCT:
            out.append(markdown[i + 1])
            i += 2
        else:
            out.append(markdown[i])
            i += 1
    return "".join(out)


def md_tables(sources: list[str]) -> list[list[list[str]]]:
    """Every Markdown table on the page as rows of plain cell texts (header first, the --- line dropped)."""
    import re
    tables = []
    for source in sources:
        lines = source.split("\n")
        if len(lines) < 2 or not lines[0].startswith("| ") or not re.fullmatch(r"\|(---\|)+", lines[1]):
            continue
        tables.append([[plain(c.strip()) for c in re.split(r"(?<!\\)\|", line)[1:-1]]
                       for n, line in enumerate(lines) if n != 1])
    return tables


def rendered(at) -> dict[str, list]:
    markdown = [m.value for m in at.markdown]
    return {
        "metrics": [(m.label, m.value) for m in at.metric],
        "help": {(m.label, m.value): m.proto.help for m in at.metric},
        "captions": [plain(c.value) for c in at.caption],
        "markdown": [plain(m) for m in markdown] + [plain(i.value) for i in at.info] + [w.value for w in at.warning],
        "tables": md_tables(markdown),
        "text": " ".join([t.value for t in at.title] + [s.value for s in at.subheader] + [plain(m) for m in markdown]
                         + [plain(c.value) for c in at.caption] + [i.value for i in at.info]
                         + [w.value for w in at.warning] + [f"{m.label} {m.value} {m.proto.help}" for m in at.metric]
                         + [df.to_string() for df in (t.value for t in at.table)]),
    }


def sources_table(out: dict) -> list[list[str]]:
    """The page's Sources table: the last Markdown table, headed Shown as | File | Key."""
    table = out["tables"][-1]
    assert table[0] == ["Shown as", "File", "Key"], table[0]
    return table[1:]


@pytest.mark.slow
@pytest.mark.parametrize("page, view_name", sorted(PAGES.items()))
def test_page_shows_every_view_value_with_its_source_and_nothing_else(page, view_name, page_root, monkeypatch,
                                                                       streamlit_options):
    """H9 on screen (Part 3a: adapted to the compact sources, not weakened): each unit of the view appears with its
    value; every shown number's file and key are in the page's Sources table (each key written out in full); a metric
    carries its full 'file -> key' as help and its short file name below; no stray metric."""
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) == 0
    from app import charts
    out = rendered(at)
    view = views.PAGES[view_name](page_root)
    sources = sources_table(out)
    for num in views.numbers(view):  # traceability: every shown value's own file and key
        assert any(f == num.file and views.key_text(num.key) in keys.split("; ") for _, f, keys in sources), num
    expected_metrics = []
    for unit in units(view):
        if isinstance(unit, views.Image):
            assert [f"{unit.label} (figure)", unit.file, "the whole image"] in sources, unit.file
            assert views.short_file(unit.file) in out["captions"], unit.file
            continue
        if isinstance(unit, views.Takeaway):
            assert out["markdown"][0] == f"**{unit.text}**"  # the first line under the title
            for d in unit.derived:
                assert any(f == d.file and f"{d.text} = {d.how}" in keys.split("; ") for _, f, keys in sources), d
            continue
        short = views.short_file(views.numbers([unit])[0].file)
        if isinstance(unit, views.Table):
            rows = [list(unit.columns)] + [charts.cells(r) for r in unit.rows]
            assert rows in out["tables"], unit.title
            assert any(short in c for c in out["captions"]), short
            continue
        assert any(short in c for c in out["captions"]), short
        label, text = (unit.rate.label, unit.rate.text) if isinstance(unit, views.Gate) else (unit.label, unit.text)
        as_metric = (label, text) in out["metrics"]
        as_note = any(f"**{label}:** {text}" in m for m in out["markdown"]) or (
            isinstance(unit, views.Num) and isinstance(unit.value, str) and any(text in m for m in out["markdown"]))
        assert as_metric or as_note, (label, text)
        if as_metric:
            expected_metrics.append((label, text))
            assert out["help"][(label, text)] == unit.source, (label, out["help"][(label, text)])
        if isinstance(unit, (views.Rate, views.Estimate, views.Gate)):
            interval = unit.rate.interval_text if isinstance(unit, views.Gate) else unit.interval_text
            assert any(interval in m for m in out["markdown"]), interval
    assert sorted(out["metrics"]) == sorted(expected_metrics)  # every number on screen comes from the view
    assert [s.value for s in at.subheader][-1] == "Sources"
    assert plain(at.markdown[-1].value).startswith("| Shown as | File | Key |")  # the Sources table is last


@pytest.mark.slow
@pytest.mark.parametrize("page", sorted(PAGES))
def test_no_long_source_caption_is_left_under_a_number(page, page_root, monkeypatch, streamlit_options):
    """Part 3a (P1): captions carry short file names (and chart notes), never the long 'source: file -> key'."""
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    out = rendered(run_page(page))
    assert out["captions"] and not [c for c in out["captions"] if "source:" in c or " -> " in c or "/" in c]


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
    # Part 3a (P7): the box no longer reads "Exploratory: not part of the locked test. exploratory: ...". It now
    # starts with the file's own status as written (which says exploratory) and says "Not part of the locked test."
    # once.
    (box,) = [plain(i.value) for i in at.info]
    assert box == "exploratory: made-up status. Not part of the locked test."
    assert box.lower().count("exploratory") == 1 and box.count("Not part of the locked test") == 1
    assert any("exploratory" in s.value.lower() for s in at.subheader)
    pass_rules = [m for m in (plain(m.value) for m in at.markdown) if "Pass rule:" in m]
    assert [m.split("\n")[-1] for m in pass_rules] == [
        "Pass rule: lower end of the interval above 0.050 -> 0.211 -> passed",
        "Pass rule: lower end of the interval above 0.650 -> 0.605 -> not passed",
        "Pass rule: lower end of the interval above 0.010 -> 0.031 -> passed"]


@pytest.mark.slow
def test_the_exploratory_label_is_kept_when_a_status_does_not_say_it(page_root, tmp_path, monkeypatch,
                                                                     streamlit_options):
    import shutil
    copy = Path(shutil.copytree(page_root, tmp_path / "copy"))
    content = fx.page_documents()["ceiling_arm_l_breakdown"]
    content["status"] = "small groups"
    fx.doc_path(copy, "ceiling_arm_l_breakdown").write_text(__import__("json").dumps(content), encoding="utf-8")
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", copy)
    at = run_page("5_Ceiling.py")
    assert [plain(i.value) for i in at.info] == ["Exploratory: small groups. Not part of the locked test."]


@pytest.mark.slow
def test_page_four_shows_the_largest_plan_in_one_chart_and_one_line_per_other_plan(page_root, monkeypatch,
                                                                                    streamlit_options):
    streamlit_options(SAFE_OPTIONS)
    monkeypatch.setattr(loader, "ROOT", page_root)
    at = run_page("4_Bugs_and_controls.py")
    assert not at.exception and len(at.error) == 0
    md = [plain(m.value) for m in at.markdown]
    assert any(m.startswith("**fake plan B (9 runs)** — **Decoys plan passes:** yes · **Old design passes:** no")
               for m in md)
    assert any(m.startswith("**fake plan A** — **Decoys plan passes:** yes · **Old design passes:** no")
               for m in md)
    tables = md_tables([m.value for m in at.markdown])
    assert len(tables) == 3  # the catalog, the one decoy table, the Sources table
    assert "Decoys" not in [s.value for s in at.subheader] and len(at.get("image")) == 1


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


# ---- slow: Home (Part 3a, P4) --------------------------------------------------------------------------------------

@pytest.mark.slow
def test_home_numbers_the_seven_steps_with_arrows_and_writes_them_at_body_size(streamlit_options):
    """The loop's steps numbered 1-7, in order, and each step's text as body text (not a caption).
    Amendment 2 (9 Dec 2026; layout changed on purpose): the arrow line and the numbered list became seven step cards
    on the track; each card shows '**<n>. <name>**' and then the step's text as its own Markdown block. The checks
    stay: seven steps, numbered 1-7 in order, the same names, every text at body size and none as a caption."""
    import re
    from streamlit.testing.v1 import AppTest
    streamlit_options(SAFE_OPTIONS)
    at = AppTest.from_file(str(APP_DIR / "Home.py"), default_timeout=60).run()
    assert not at.exception and len(at.error) == 0
    md = [m.value for m in at.markdown]
    heads = [i for i, m in enumerate(md) if re.fullmatch(r"\*\*\d+\. [^*]+\*\*", m)]
    assert len(heads) == 7
    assert [md[i][2:].split(".", 1)[0] for i in heads] == [str(i) for i in range(1, 8)]
    names = [md[i][2:-2].split(". ", 1)[1] for i in heads]
    assert names == ["Propose", "Lock", "Run", "Blind", "Review", "Decide in code", "Record"]
    texts = [md[i + 1] for i in heads]
    assert all(t and not t.startswith(("**", "#")) for t in texts)
    captions = [c.value for c in at.caption]
    assert not [c for c in captions for t in texts if t in c]


# ---- Part 3b (F3): page 3's stored RQ1 figures at the full content width ----------------------------------------

def test_page_three_shows_the_stored_figures_at_full_width_one_under_the_other():
    """F3: the figures go through charts.image_full (width 'stretch', Streamlit's full content width), outside any
    columns, so they stack; no other page uses it."""
    from app import charts
    tree = tree_of(APP_DIR / "pages" / "3_RQ1.py")
    called = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert "charts.image_full" in called and "charts.image" not in called
    loop = [n for n in tree.body if isinstance(n, ast.For) and "image_full" in ast.unparse(n)]
    assert len(loop) == 1 and ast.unparse(loop[0].iter) == "view['figures']"  # top level: not inside st.columns
    for page in PAGES:
        if page != "3_RQ1.py":
            assert "image_full" not in (APP_DIR / "pages" / page).read_text(encoding="utf-8"), page
    st = RecordingSt()
    img = views.Image("Recall per class", "eval/figures/rq1_recall.png", b"png")
    charts.image_full(st, img)
    assert [c[0] for c in st.calls] == ["image", "caption"]
    assert st.calls[0][2] == {"caption": "Recall per class", "width": "stretch"}
    assert plain(st.calls[1][1][0]) == "rq1_recall.png"
