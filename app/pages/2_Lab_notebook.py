"""Page 2 of the demo frontend: the lab notebook. Ledger entries seq 1-12 (Missions 1.4 and 1.5) as a short timeline,
only the fields that tell the story (never a raw payload or a run ID), and a live, read-only "Verify chain now" button
that shows only the design's C1 fields. Every value comes from app.more_views with its source.
Design: docs/plans/demo_frontend.md (sections 3 and 6, change C1, decision 6; amendment 1).
"""
import streamlit as st

from app import charts, guard, more_views

st.set_page_config(page_title="Canary: lab notebook", layout="wide")

guard.require_safe(st)

st.title("Lab notebook: the first entries of the ledger")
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
    charts.row(st, [check["status"]])
    if check["status"].value != "OK":
        st.error("The chain check failed. For the details, run "
                 "`.venv\\Scripts\\python.exe -B -m canary.ledger check` in a second window (it writes nothing).")
    charts.row(st, [check["entries"], check["anchor_entry"], check["anchor_match"]])
    charts.note(st, check["head"])
    shown.append(check)

charts.sources_from_rows(st, more_views.source_rows(shown))
