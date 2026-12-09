"""Page 8 of the demo frontend: what comes next. The RQ4 hidden-truth week in plain words, each step resting on
headings quoted from docs/plans/mission_4_2_hidden_truth.md (read through the loader), and at most four numbers from
eval/results/rq4/power.json, labelled "design simulation, no data" (decision 5). Nothing of rq4-bank-1 or rq4-b09.
Design: docs/plans/demo_frontend.md (section 6, decision 5; amendment 1).
Amendment 2: the Canary look; the design-simulation box in Bluebell (still st.info), word for word.
"""
import streamlit as st

from app import charts, guard, more_views

st.set_page_config(page_title="Canary: what comes next", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "What comes next: the RQ4 hidden-truth week",
                      "What happens to the sealed bank after the review?")
view = charts.load(st, more_views.what_comes_next)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "RQ4 asks whether Canary's estimate of the share of buggy runs (the prevalence) is right. The truth is hidden "
    "from the estimator: it sees only the reviewer's flags, and code compares its answer with the share of buggy runs "
    "we planted. The bank of runs is built and sealed; nothing of it has been reviewed or shown.")

st.subheader("The steps, in order")
for number, step in enumerate(view["steps"], start=1):
    st.markdown(f"**{number}. {charts.escape(step.title)}:** {charts.escape(step.words)}")
    if step.points:
        st.markdown("\n".join(f"- {charts.escape(point)}" for point in step.points))
    charts.notes_line(st, list(step.cites))

st.subheader("The design simulation behind it")
with charts.ui.synthetic(st, "design"):
    st.info("**Design simulation, no data.** These numbers set up the RQ4 analysis before any review; none comes "
            "from the sealed bank.")
charts.row(st, view["design"][:2])
charts.row(st, view["design"][2:])

charts.sources_from_rows(st, more_views.source_rows(view))
