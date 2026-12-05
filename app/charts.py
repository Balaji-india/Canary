"""How pages 3-6 draw: interval charts (matplotlib, Agg) and the small blocks that show a value with its source.

Why here: pages only arrange; `app.views` only picks values. This module turns a view item into something on screen
and always puts the caption "source: <file> -> <key>" under it, so no page can show a number without its source.

Charts: the Agg backend (no window, no GUI toolkit), one `Figure` per chart that is never attached to pyplot, and
never saved to disk: `st.pyplot` renders it into memory. Each interval is drawn as an error bar from the file's low
end to its high end, and the dot is the file's own point estimate. Style (design section 6): light background, large
type, one muted colour (intervals, text) plus one accent (points, reference lines), no animation.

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
INK = "#222831"
FONT = 13
CHANCE_AUC = 0.5  # an AUC of one half: the feature does not separate buggy from clean runs (a definition, no result)
MAX_PER_ROW = 3  # at most three numbers side by side (design section 6)


# ---- charts ------------------------------------------------------------------------------------------------------

def interval_chart(rows: list[tuple[str, float | None, float, float]], *, xlabel: str, title: str = "",
                   reference: float | None = None, reference_label: str = "", xlim: tuple[float, float] = (0, 1)
                   ) -> Figure:
    """One horizontal row per (label, point, low, high), top to bottom. All four values come from a file."""
    fig = Figure(figsize=(8, 0.55 * len(rows) + 1.6), facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    for y, (_, point, low, high) in enumerate(rows):
        half = (high - low) / 2
        ax.errorbar([low + half], [y], xerr=[[half], [half]], fmt="none", ecolor=MUTED, elinewidth=4, capsize=7,
                    capthick=2)
        if point is not None:
            ax.plot([point], [y], "o", color=ACCENT, markersize=10, zorder=3)
    if reference is not None:
        ax.axvline(reference, color=ACCENT, linestyle="--", linewidth=1.5, label=reference_label or None)
        if reference_label:
            ax.legend(loc="lower right", fontsize=FONT - 1, frameon=False)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=FONT)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    pad = (xlim[1] - xlim[0]) * 0.03  # so a dot at an end of the axis is not cut in half
    ax.set_xlim(xlim[0] - pad, xlim[1] + pad)
    ax.set_xlabel(xlabel, fontsize=FONT, color=INK)
    ax.tick_params(axis="x", labelsize=FONT - 1, colors=INK)
    ax.grid(axis="x", color="#e6e8eb")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if title:
        ax.set_title(title, fontsize=FONT + 2, color=INK, loc="left")
    fig.tight_layout()
    return fig


def rate_rows(rates: list) -> list[tuple[str, float | None, float, float]]:
    """Chart rows from view rates (views.Rate): label, the file's point estimate and the file's interval."""
    return [(r.label, r.point.value, r.interval.value[0], r.interval.value[1]) for r in rates]


def table_rates(table: views.Table) -> list:
    """The rates of a table, in row order (one per row)."""
    return [cell for row in table.rows for cell in row if isinstance(cell, views.Rate)]


# ---- Streamlit blocks (st passed in) ---------------------------------------------------------------------------

def source_caption(item) -> str:
    return f"source: {item.source}"


def load(st, build):
    """Build a page's view; if a file is missing or has the wrong shape, show why and stop (never a partial page)."""
    try:
        return build()
    except (ValueError, OSError) as exc:  # ViewError and LoaderError are ValueErrors; a broken JSON file too
        st.error(f"Not shown: {exc}")
        st.stop()


def show(st, item) -> None:
    """One value as a metric, with its interval, bar and source in a small caption below."""
    if isinstance(item, views.Gate):
        st.metric(item.rate.label, item.rate.text)
        st.caption(f"{item.rate.interval_text}  \nbar {item.bar.text} on the interval's lower end; meets the bar: "
                   f"{item.meets.text}  \n{source_caption(item)}")
    elif isinstance(item, views.Estimate):
        st.metric(item.label, item.text)
        lines = [item.interval_text]
        if item.bar is not None:
            lines.append(f"bar {item.bar.text} on the interval's lower end; passed: "
                         f"{item.passed.text if item.passed is not None else '-'}")
        st.caption("  \n".join(lines + [source_caption(item)]))
    elif isinstance(item, views.Rate):
        st.metric(item.label, item.text)
        st.caption(f"{item.interval_text}  \n{source_caption(item)}")
    elif isinstance(item, views.Num):
        st.metric(item.label, item.text)
        st.caption(source_caption(item))
    else:
        raise TypeError(f"cannot show {type(item).__name__}")


def row(st, items: list) -> None:
    """Up to three values side by side."""
    if len(items) > MAX_PER_ROW:
        raise ValueError(f"{len(items)} values in one row; at most {MAX_PER_ROW}")
    for column, item in zip(st.columns(len(items)), items):
        with column:
            show(st, item)


def note(st, item: views.Num) -> None:
    """A text value from a file (a label, a rule), shown as a line of text with its source."""
    st.markdown(f"**{item.label}:** {item.text}")
    st.caption(source_caption(item))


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
    """A static table (no sorting or scrolling widgets) with one source caption for its key pattern."""
    st.markdown(f"**{t.title}**")
    st.table([dict(zip(t.columns, cells(r))) for r in t.rows])
    st.caption(f"source: {t.source}")


def figure(st, fig: Figure, caption: str) -> None:
    """A chart rendered in memory by Streamlit, with the sources of its values below it."""
    st.pyplot(fig, width="stretch")
    st.caption(caption)
