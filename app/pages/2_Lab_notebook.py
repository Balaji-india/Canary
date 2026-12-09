"""Page 2 of the demo frontend: the lab notebook. Ledger entries seq 1-12 (Missions 1.4 and 1.5) as a short timeline,
only the fields that tell the story (never a raw payload or a run ID), and a live, read-only "Verify chain now" button
that shows only the design's C1 fields. Every value comes from app.more_views with its source.
Design: docs/plans/demo_frontend.md (sections 3 and 6, change C1, decision 6; amendment 1).
Amendment 2: the Canary look; on a verify that says OK the status is green and a row of chain links lights up.
"""
import streamlit as st

from app import charts, guard, more_views

st.set_page_config(page_title="Canary: lab notebook", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "Lab notebook: the first entries of the ledger",
                      "What did the loop record, and is the record still intact?")
view = charts.load(st, more_views.lab_notebook)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "Every step of the loop writes an entry to the ledger: the Scientist's hypothesis, its pre-registration (locked "
    "by its SHA-256 before anything runs), the run with the verdict computed by code, a crashed run going to the "
    "graveyard, and the reviewer's audit. These are the first entries, from the first missions; later entries are "
    "counted by the check below, never shown.")
charts.table(st, view["timeline"])

st.subheader("Verify the chain now")
st.markdown(
    "Each entry stores the hash of the one before it, and an anchor file stores the newest entry's hash. The check "
    "recomputes every hash from the database, read-only, each time you press the button.")
shown = [view]
if st.button("Verify chain now"):
    check = charts.load(st, more_views.verify_now)  # runs anew on every click: nothing is cached
    with charts.ui.verdict(st, "verify", check["status"].value):  # green only when the check says OK
        charts.row(st, [check["status"]])
    if check["status"].value != "OK":
        st.error("The chain check failed. For the details, run "
                 "`.venv\\Scripts\\python.exe -B -m canary.ledger check` in a second window (it writes nothing).")
    else:
        charts.ui.chain_links(st)  # the chain links light up one after another, once
    charts.row(st, [check["entries"], check["anchor_entry"], check["anchor_match"]])
    with charts.ui.box(st, "mono-head"):  # the hash in the mono font
        charts.note(st, check["head"])
    shown.append(check)

charts.sources_from_rows(st, more_views.source_rows(shown))
