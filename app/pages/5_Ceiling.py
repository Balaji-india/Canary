"""Page 5 of the demo frontend: the ceiling check, arm L (a large cloud model as reviewer), its locked outcome with
tests T1-T3, and the per-class breakdown labelled exploratory. Every value comes from app.views with its source.
Part 3a: a takeaway line, each test's pass rule written out, the exploratory box worded once, a Sources table.
Amendment 2: the Canary look; the tests T1-T3 as a short list (no sentence dropped); the exploratory box in the
limit colour (still st.info); the outcome green only when the file says SOLVABLE.
Design: docs/plans/demo_frontend.md section 6.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: ceiling", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "Ceiling: can any reviewer do this task?")
view = charts.load(st, views.ceiling)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "Before blaming the small local reviewers, the ceiling check asked whether a much larger model can tell buggy "
    "runs from clean ones on the same kind of blinded scripts. The test was locked before the run and run once. "
    "Each test uses the lower end of its interval.\n\n"
    "- **T1**: the verdict works (J above its bar).\n"
    "- **T2**: it is strong enough (AUC above its bar).\n"
    "- **T3**: it beats the strongest trivial feature (script size or a result number), so it is not reading a "
    "trivial cue.")
with charts.ui.verdict(st, "outcome", view["outcome"].value):
    charts.row(st, [view["outcome"]])
charts.notes_line(st, [view["model"], view["batches"]])
charts.note(st, view["claim"])

st.subheader("The locked tests")
charts.row(st, view["tests"])
charts.note(st, view["strongest"])
charts.row(st, view["counts"])
charts.row(st, [view["bases"], view["sensitivity_agrees"]])

st.subheader("Breakdown (exploratory)")
e = view["exploratory"]
with charts.ui.limit(st, "exploratory"):
    st.info(charts.exploratory_banner(e["status"]))
charts.files_caption(st, [e["status"]])
charts.note(st, e["interval"])
charts.row(st, e["overall"])
charts.row(st, e["tiers"])
rates = charts.table_rates(e["by_class"])
charts.figure(st, charts.interval_chart(charts.rate_rows(rates), xlabel="share of canaries flagged",
                                        title="Canaries flagged per class (exploratory)"),
              "dots: the file's rates; bars: its intervals; " + charts.short_files([e["by_class"]]))
charts.table(st, e["by_class"])

charts.sources(st, view)
