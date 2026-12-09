"""Page 3 of the demo frontend: RQ1, Skeptic A on rq1-full, with Skeptic B beside it. Aggregates only: the loader
removes the per-run records before this page could see them. Every number comes from app.views with its source.
Part 3a: a takeaway line, Skeptic A shown once (beside Skeptic B), a Sources table at the bottom.
Part 3b (F3): the stored figures at the full content width.
Amendment 2: the Canary look; the intro's definitions as a short list (no sentence dropped).
Design: docs/plans/demo_frontend.md section 6.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: RQ1", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "RQ1: can a small local reviewer tell buggy runs from clean ones?")
view = charts.load(st, views.rq1)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "The reviewer saw blinded scripts: canaries (a planted bug), controls (clean) and shams (clean, cosmetic changes "
    "only). It did not know which was which.\n\n"
    "- **Recall** is how many canaries it flagged.\n"
    "- **Specificity** is how many clean runs it passed.\n"
    "- **Youden's J** is recall plus specificity minus one: near zero means the reviewer cannot tell buggy runs from "
    "clean ones, however often it flags.")
charts.note(st, view["batch"])
charts.row(st, view["counts"])

st.subheader("Skeptic A and Skeptic B (same batch)")
for column, reviewer in zip(st.columns(len(view["reviewers"])), view["reviewers"]):
    with column:
        st.markdown(f"#### {reviewer['label']}")
        for key in ("model", "recall", "specificity", "j"):
            charts.show(st, reviewer[key])

st.subheader("Skeptic A in more detail")
charts.row(st, view["detail"])

rates = [r[key] for key in ("recall", "specificity") for r in view["reviewers"]]
charts.figure(st, charts.interval_chart(charts.rate_rows(rates), xlabel="share of runs",
                                        title="Canaries flagged and clean runs passed"),
              "dots: the files' raw rates; bars: their intervals; " + charts.short_files(rates))

st.subheader("Figures from the RQ1 evaluation")
for image in view["figures"]:  # Part 3b (F3): each at the full content width, one under the other
    charts.image_full(st, image)

charts.sources(st, view)
