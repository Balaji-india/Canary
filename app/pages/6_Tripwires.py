"""Page 6 of the demo frontend: the locked tripwire test (bars, per class, B09 not covered) and, beside it, the LLM's
B06/B09 from ceiling arm L, labelled as different batches and not a paired comparison (change C6). Never the run-ID
lists: the loader removes them. Every value comes from app.views with its source.
Part 3a: a takeaway line, short file names under the numbers, a Sources table at the bottom.
Design: docs/plans/demo_frontend.md section 6.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: tripwires", layout="wide")

guard.require_safe(st)

st.title("Tripwires: deterministic checks beside the LLM")
view = charts.load(st, views.tripwires)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "Tripwires are plain code checks that replay a run and look for the known shape of each bug class. They were "
    "tested once, on a fresh batch, against bars fixed before the run.")
charts.row(st, [view["outcome"]])
charts.notes_line(st, [view["batch"], view["label"]])
charts.row(st, view["counts"])

st.subheader("The locked bars")
charts.note(st, view["chain_classes"])
charts.row(st, view["gates"])
charts.row(st, view["split"])
charts.note(st, view["b09"])
charts.note(st, view["held_out"])

st.subheader("Per class")
charts.note(st, view["rule_note"])
rates = charts.table_rates(view["per_class"])
charts.figure(st, charts.interval_chart(charts.rate_rows(rates), xlabel="share of canaries the tripwires fired on",
                                        title="Tripwires per class"),
              "dots: the file's rates; bars: its intervals; " + charts.short_files([view["per_class"]]))
charts.table(st, view["per_class"])

st.subheader("The LLM beside the tripwires on B06 and B09")
c6 = view["c6"]
st.warning(f"Read with care: **{c6['label']}**. Each side has its own runs, its own k of n and its own interval.")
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
