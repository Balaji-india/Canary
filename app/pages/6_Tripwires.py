"""Page 6 of the demo frontend: the locked tripwire test (bars, per class, B09 not covered) and, beside it, the LLM's
B06/B09 from ceiling arm L, labelled as different batches and not a paired comparison (change C6). Never the run-ID
lists: the loader removes them. Every value comes from app.views with its source.
Part 3a: a takeaway line, short file names under the numbers, a Sources table at the bottom.
Amendment 2: the Canary look; the limits (B09, held-out shapes, rule L1) and the different-batches box in the
limit colour, word for word; the outcome green only when the file says PASSED.
Design: docs/plans/demo_frontend.md section 6.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: tripwires", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "Tripwires: deterministic checks beside the LLM",
                      "Can plain code checks catch the planted bugs, without an LLM?")
view = charts.load(st, views.tripwires)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "Tripwires are plain code checks that replay a run and look for the known shape of each bug class. They were "
    "tested once, on a fresh batch, against bars fixed before the run.")
with charts.ui.verdict(st, "outcome", view["outcome"].value):
    charts.row(st, [view["outcome"]])
charts.notes_line(st, [view["batch"], view["label"]])
charts.row(st, view["counts"])

st.subheader("The locked bars")
charts.note(st, view["chain_classes"])
charts.row(st, view["gates"])
charts.row(st, view["split"])
with charts.ui.limit(st, "notes-coverage"):
    charts.note(st, view["b09"])
    charts.note(st, view["held_out"])

st.subheader("Per class")
with charts.ui.limit(st, "notes-rule"):
    charts.note(st, view["rule_note"])
rates = charts.table_rates(view["per_class"])
charts.figure(st, charts.interval_chart(charts.rate_rows(rates), xlabel="share of canaries the tripwires fired on",
                                        title="Tripwires per class"),
              "dots: the file's rates; bars: its intervals; " + charts.short_files([view["per_class"]]))
charts.table(st, view["per_class"])

st.subheader("The LLM beside the tripwires on B06 and B09")
c6 = view["c6"]
with charts.ui.limit(st, "batches"):
    st.warning(f"Read with care: **{c6['label']}**. Each side has its own runs, its own k of n and its own "
               "interval.")
left, right = st.columns(2)
with left:
    st.markdown("**LLM reviewer (ceiling arm L)**")
    charts.show(st, c6["llm_model"])
    charts.show(st, c6["llm_batches"])
    for rate in c6["llm"]:
        charts.show(st, rate)
with right:
    st.markdown("**Tripwires (locked test)**")
    charts.show(st, c6["tripwire_batch"])
    charts.note(st, c6["tripwire_note"])
    for rate in c6["tripwires"]:
        charts.show(st, rate)

charts.sources(st, view)
