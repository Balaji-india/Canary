"""Page 7 of the demo frontend: trust and drift. The per-class counts that the RQ4 design simulation uses as inputs,
each reviewer labelled with the analysed batches it came from (change C7), the worst class beside the pooled count;
the decisive share D and G10; drift: the design study's status and reproduction checks (decision 4) and the synthetic
R1-R3 demo; a Rogan-Gladen widget, an illustration with your inputs (C8). Every file value comes from
app.more_views with its source. Design: docs/plans/demo_frontend.md (section 6, decisions 4-5, C7, C8; amendment 1).
Amendment 2: the Canary look; the synthetic demo and the illustration boxes in Bluebell (still st.info), word for
word; the drift status (provisional) in the limit colour.
"""
import streamlit as st

from app import charts, guard, more_views

st.set_page_config(page_title="Canary: trust and drift", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "Trust and drift: how much to trust each reviewer, and would we notice a change?")
view = charts.load(st, more_views.trust_and_drift)
charts.takeaway(st, view["takeaway"])

st.subheader("Canaries caught per class: the RQ4 design inputs")
st.markdown(
    "For each reviewer: how many planted bugs of each class it caught in already-analysed batches, and the rate the "
    "RQ4 design simulation uses for that class (a **rate used as a design input**). The file stores no interval for "
    "these rates, so none is shown. A pooled count is never shown without the reviewer's worst class beside it.")
charts.note(st, view["how_rates"])
charts.note(st, view["supports"])
for column, block in zip(st.columns(len(view["reviewers"])), view["reviewers"]):
    with column:
        st.markdown(f"#### {charts.escape(block['reviewer'])}")
        st.markdown(f"**From:** {charts.escape(block['from'])}")
        charts.show_pooled(st, block["pooled"])
        for worst in block["worst"]:
            charts.show_count(st, worst)
        charts.show_count(st, block["clean"])
charts.table(st, view["per_class"])
if view["rule_l1"]:
    charts.notes_line(st, view["rule_l1"], "tripwire_v1, class B06: rule L1's canaries are inside this count")

st.subheader("Decisive share")
d = view["decisive"]
st.markdown(
    "Meaning, from the plan section that the file's rule names (Measures):\n\n"
    "- **D, the decisive share:** the runs whose verdict is supported or not_supported, over all runs. The base "
    "level decides: the mean over bases of each base's share.\n"
    "- **G10, what ten seeds could add:** the share of all runs that are inconclusive now but would be decisive "
    "with ten seeds. A projection, not a verdict.")
charts.row(st, d["estimates"] + [d["bases"]])
charts.notes_line(st, [d["rule"], d["batches"]])

st.subheader("Drift")
dr = view["drift"]
with charts.ui.limit(st, "notes-drift"):
    charts.note(st, dr["status"])
charts.table(st, dr["reproduction"])
with charts.ui.synthetic(st, "drift"):
    st.info("The three charts below are a **synthetic demo, not data**: made-up records in code "
            "(canary.drift.demo_scenarios), each built so that exactly one rule fires once.")
for demo in dr["demo"]:
    charts.figure(st, charts.demo_chart(demo), demo.caption)

st.subheader("Rogan-Gladen: from a flag rate to a share of buggy runs")
ill = more_views.ILLUSTRATION
with charts.ui.synthetic(st, "illustration"):
    st.info(f"**{more_views.ILLUSTRATION_LABEL.capitalize()}.** {charts.escape(ill['formula'])}. The sliders start "
            "at made-up illustration values, not results.")
left, middle, right = st.columns(3)
with left:
    se = st.slider("Se: share of buggy runs flagged", ill["low"], ill["high"], ill["se"], ill["step"])
with middle:
    sp = st.slider("Sp: share of clean runs passed", ill["low"], ill["high"], ill["sp"], ill["step"])
with right:
    flag_rate = st.slider("Flag rate on the runs to judge", ill["low"], ill["high"], ill["flag_rate"], ill["step"])
charts.illustration(st, more_views.rogan_gladen(se, sp, flag_rate), more_views.ILLUSTRATION_LABEL)

charts.sources_from_rows(st, more_views.source_rows(view))
