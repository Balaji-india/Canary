"""How pages 3-6 draw: interval charts (matplotlib, Agg) and the small blocks that show a value with its source.

Why here: pages only arrange; `app.views` only picks values. This module turns a view item into something on screen,
so no page can show a number without its source. Part 3a (projector polish): under each number only the short file
name; the full "<file> -> <key>" is the metric's hover help, and every page ends with a Sources table that lists every
shown value's file and keys (`views.source_rows`). Text values (a model name, a batch list, a rule) are written as a
line of text, not as a big metric, so a long value is never cut off. Tables are Markdown tables, so their text is the
page's base size (Streamlit draws `st.table` smaller); every cell is escaped, so no file text can turn into
formatting, a link or a formula.

Charts: the Agg backend (no window, no GUI toolkit), one `Figure` per chart that is never attached to pyplot, and
never saved to disk: `st.pyplot` renders it into memory. Each chart is drawn at a fixed width (CHART_WIDTH pixels,
about two-thirds of the page at 1366x768 with the sidebar open) and a height capped so it fits one screen. Each
interval is an error bar from the file's low end to its high end; the dot is the file's own point estimate. Style
(design section 6): light background, large type, one muted colour (intervals, text) plus one accent (points,
reference lines), no animation.

Streamlit is passed in as `st` (like `guard.require_safe`), so this module does not import it.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402  (after choosing the backend)
from matplotlib.figure import Figure  # noqa: E402

from app import views  # noqa: E402

MUTED = "#8b929c"
ACCENT = "#1f5fbf"
SECOND = "#c2571a"  # the second series of a paired chart (the old design on page 4)
INK = "#222831"
FONT = 12
CHANCE_AUC = 0.5  # an AUC of one half: the feature does not separate buggy from clean runs (a definition, no result)
MAX_PER_ROW = 3  # at most three numbers side by side (design section 6)

# Size on screen (Part 3a, P2). st.pyplot shows the chart CHART_WIDTH pixels wide; the figure is drawn at
# PX_PER_INCH, so its fonts appear at their point size. At 1366x768 the page body is about 900 pixels wide with the
# sidebar open, and about 650 pixels of it are visible below Streamlit's header: a chart is at most MAX_HEIGHT_IN tall.
CHART_WIDTH = 600
PX_PER_INCH = 100
FIG_WIDTH_IN = CHART_WIDTH / PX_PER_INCH
ROW_IN = 0.42
FRAME_IN = 1.3
MAX_HEIGHT_IN = 5.6

SEPARATOR = " · "  # the middle dot between values written on one line


# ---- charts ------------------------------------------------------------------------------------------------------

def chart_height(rows: int, per_row: float = ROW_IN) -> float:
    """Inches: room for the rows plus the axis and title, never taller than one screen."""
    return min(per_row * rows + FRAME_IN, MAX_HEIGHT_IN)


def _axes(fig: Figure, labels: list[str], *, xlabel: str, title: str, reference: float | None,
          reference_label: str, xlim: tuple[float, float]):
    ax = fig.add_subplot()
    if reference is not None:
        ax.axvline(reference, color=ACCENT, linestyle="--", linewidth=1.5, label=reference_label or None)
    ax.set_yticks(range(len(labels)), labels, fontsize=FONT)
    ax.set_ylim(len(labels) - 0.5, -0.5)
    pad = (xlim[1] - xlim[0]) * 0.03  # so a dot at an end of the axis is not cut in half
    ax.set_xlim(xlim[0] - pad, xlim[1] + pad)
    ax.set_xlabel(xlabel, fontsize=FONT, color=INK)
    ax.tick_params(axis="x", labelsize=FONT - 1, colors=INK)
    ax.grid(axis="x", color="#e6e8eb")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if title:
        ax.set_title(title, fontsize=FONT + 1, color=INK, loc="left")
    return ax


def _interval(ax, y: float, point: float | None, low: float, high: float, colour: str, marker: str,
              label: str | None = None) -> None:
    half = (high - low) / 2
    ax.errorbar([low + half], [y], xerr=[[half], [half]], fmt="none", ecolor=MUTED, elinewidth=3, capsize=5,
                capthick=1.5)
    if point is not None:
        ax.plot([point], [y], marker, color=colour, markersize=9, zorder=3, label=label)


def interval_chart(rows: list[tuple[str, float | None, float, float]], *, xlabel: str, title: str = "",
                   reference: float | None = None, reference_label: str = "", xlim: tuple[float, float] = (0, 1)
                   ) -> Figure:
    """One horizontal row per (label, point, low, high), top to bottom. All four values come from a file."""
    fig = Figure(figsize=(FIG_WIDTH_IN, chart_height(len(rows))), dpi=PX_PER_INCH, facecolor="white")
    FigureCanvasAgg(fig)
    ax = _axes(fig, [r[0] for r in rows], xlabel=xlabel, title=title, reference=reference,
               reference_label=reference_label, xlim=xlim)
    for y, (_, point, low, high) in enumerate(rows):
        _interval(ax, y, point, low, high, ACCENT, "o")
    if reference_label:
        ax.legend(loc="lower right", fontsize=FONT - 1, frameon=False)
    fig.tight_layout()
    return fig


def paired_chart(labels: list[str], series: list[tuple[str, list[tuple[float | None, float, float]]]], *,
                 xlabel: str, title: str = "", reference: float | None = None, reference_label: str = "",
                 xlim: tuple[float, float] = (0, 1)) -> Figure:
    """Two series in one chart (Part 3a, P6): one row per label, each series a little above or below the row's line,
    with its own marker and colour, and a legend. series = [(name, [(point, low, high) per label]), (name, ...)]."""
    if len(series) != 2 or any(len(points) != len(labels) for _, points in series):
        raise ValueError("a paired chart takes two series with one point per label")
    fig = Figure(figsize=(FIG_WIDTH_IN, chart_height(len(labels), per_row=ROW_IN * 1.5)), dpi=PX_PER_INCH,
                 facecolor="white")
    FigureCanvasAgg(fig)
    ax = _axes(fig, labels, xlabel=xlabel, title=title, reference=reference, reference_label=reference_label,
               xlim=xlim)
    for (name, points), offset, colour, marker in zip(series, (-0.17, 0.17), (ACCENT, SECOND), ("o", "s")):
        for y, (point, low, high) in enumerate(points):
            _interval(ax, y + offset, point, low, high, colour, marker, label=name if y == 0 else None)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3, fontsize=FONT - 1, frameon=False)
    fig.tight_layout()
    return fig


def rate_rows(rates: list) -> list[tuple[str, float | None, float, float]]:
    """Chart rows from view rates (views.Rate): label, the file's point estimate and the file's interval."""
    return [(r.label, r.point.value, r.interval.value[0], r.interval.value[1]) for r in rates]


def table_rates(table: views.Table) -> list:
    """The rates of a table, in row order (one per row)."""
    return [cell for row in table.rows for cell in row if isinstance(cell, views.Rate)]


# ---- Markdown text (every value from a file is escaped) --------------------------------------------------------

PUNCTUATION = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")  # ASCII punctuation (string.punctuation), written out


def escape(text: str) -> str:
    """Backslash before every ASCII punctuation mark (CommonMark allows it for all of them), so file text such as
    'X_train/y_train', '$' or '[...](...)' shows as typed and never as italics, a formula or a link."""
    return "".join("\\" + ch if ch in PUNCTUATION else ch for ch in str(text))


def unescape(text: str) -> str:
    """The text a reader sees: the inverse of `escape` (used by tests)."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in PUNCTUATION:
            out.append(text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def md_table(columns, rows) -> str:
    """A Markdown table; every cell escaped (a pipe inside a cell becomes '\\|')."""
    lines = ["| " + " | ".join(escape(c) for c in columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(escape(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def pair(label: str, text: str) -> str:
    return f"**{escape(label)}:** {escape(text)}"


# ---- Streamlit blocks (st passed in) ---------------------------------------------------------------------------

def load(st, build):
    """Build a page's view; if a file is missing or has the wrong shape, show why and stop (never a partial page)."""
    try:
        return build()
    except (ValueError, OSError) as exc:  # ViewError and LoaderError are ValueErrors; a broken JSON file too
        st.error(f"Not shown: {exc}")
        st.stop()


def is_number(item) -> bool:
    """Shown as a big metric: counts, rates, estimates, booleans. Text values are written as a line instead."""
    return not isinstance(item, views.Num) or isinstance(item.value, (int, float))


def show(st, item, full_width: bool = False) -> None:
    """One value: a metric with the full source as its help, then its interval (and bar or pass rule) at body size,
    then the short file name. A text value is written as one line ('label: value') with the short file name, unless
    it has the full page width to itself (an outcome such as PASSED), where a metric cannot be cut off."""
    if not is_number(item) and not full_width:
        note(st, item)
        return
    lines = []
    if isinstance(item, views.Gate):
        st.metric(item.rate.label, item.rate.text, help=item.source)
        lines = [item.rate.interval_text,
                 f"bar {item.bar.text} on the interval's lower end; meets the bar: {item.meets.text}"]
        file = item.rate.k.file
    elif isinstance(item, views.Estimate):
        st.metric(item.label, item.text, help=item.source)
        lines = [item.interval_text]
        if item.bar is not None and item.passed is not None:
            lines.append(views.pass_rule(item))
        file = item.value.file
    elif isinstance(item, views.Rate):
        st.metric(item.label, item.text, help=item.source)
        lines = [item.interval_text]
        file = item.k.file
    elif isinstance(item, views.Num):
        st.metric(item.label, item.text, help=item.source)
        file = item.file
    else:
        raise TypeError(f"cannot show {type(item).__name__}")
    if lines:
        st.markdown("  \n".join(escape(line) for line in lines))
    st.caption(escape(views.short_file(file)))


def row(st, items: list) -> None:
    """Up to three values side by side."""
    if len(items) > MAX_PER_ROW:
        raise ValueError(f"{len(items)} values in one row; at most {MAX_PER_ROW}")
    for column, item in zip(st.columns(len(items)), items):
        with column:
            show(st, item, full_width=len(items) == 1)


def note(st, item: views.Num) -> None:
    """A text value from a file (a label, a rule), shown as a line of text with the short file name."""
    st.markdown(pair(item.label, item.text))
    st.caption(escape(views.short_file(item.file)))


def notes_line(st, items: list, lead: str = "") -> None:
    """Several values written on one line ('label: value · label: value'), with their short file names."""
    text = SEPARATOR.join(pair(i.label, i.text) for i in items)
    st.markdown(f"**{escape(lead)}** — {text}" if lead else text)
    st.caption(escape(short_files(items)))


def short_files(items) -> str:
    """The short names of the files the items come from, once each, in order."""
    return ", ".join(dict.fromkeys(views.short_file(n.file) for n in views.numbers(list(items))))


def files_caption(st, items) -> None:
    """The short file names of the items, as the small line under a block."""
    st.caption(escape(short_files(items)))


def exploratory_banner(status: views.Num) -> str:
    """The exploratory box of page 5, worded once (Part 3a, P7): the file's own status as written (it starts with
    'exploratory'), then 'Not part of the locked test.' If a status does not say 'exploratory' itself, the box adds
    the word in front, so the label is always there."""
    text = status.text.strip().rstrip(".")
    if not text.lower().startswith("exploratory"):
        text = f"Exploratory: {text}"
    return f"{escape(text)}\\. Not part of the locked test\\."


def takeaway(st, t: views.Takeaway) -> None:
    """The page's one-line takeaway, in bold, right under the title."""
    st.markdown(f"**{escape(t.text)}**")


def cells(row_: tuple) -> list[str]:
    out = []
    for cell in row_:
        if isinstance(cell, str):
            out.append(cell)
        elif isinstance(cell, views.Rate):
            out += [cell.text, cell.interval.text]
        else:
            out.append(cell.text)
    return out


def table(st, t: views.Table) -> None:
    """A static Markdown table (no sorting or scrolling widgets) at body size, with the short file name below."""
    st.markdown(f"**{escape(t.title)}**")
    st.markdown(md_table(t.columns, [cells(r) for r in t.rows]))
    st.caption(escape(short_files([t])))


def figure(st, fig: Figure, caption: str) -> None:
    """A chart rendered in memory by Streamlit at the fixed chart width, with a short caption below it."""
    st.pyplot(fig, width=CHART_WIDTH)
    st.caption(escape(caption))


def image(st, img: views.Image) -> None:
    """A stored figure at the chart width, with its label and short file name."""
    st.image(img.data, caption=img.label, width=CHART_WIDTH)
    st.caption(escape(views.short_file(img.file)))


FULL_WIDTH = "stretch"  # Streamlit's width option: as wide as the page body


def image_full(st, img: views.Image) -> None:
    """A stored figure at the full content width, with its label and short file name (Part 3b, F3: the stored RQ1
    figures have small fonts, so page 3 shows them as wide as the page, one under the other)."""
    st.image(img.data, caption=img.label, width=FULL_WIDTH)
    st.caption(escape(views.short_file(img.file)))


SOURCES_COLUMNS = ("Shown as", "File", "Key")


def sources(st, view) -> None:
    """The Sources table at the bottom of every page: each shown value's file and its keys, written out in full."""
    st.subheader("Sources")
    st.markdown(md_table(SOURCES_COLUMNS, views.source_rows(view)))


def sources_from_rows(st, rows: list[tuple[str, str, str]]) -> None:
    """The same Sources table from rows already built (pages 2, 7 and 8: `more_views.source_rows`)."""
    st.subheader("Sources")
    st.markdown(md_table(SOURCES_COLUMNS, rows))
