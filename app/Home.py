"""Page 1 of the demo frontend: the idea and the honest loop, in words only (no numbers on this page).

Start (PowerShell, repo folder): .venv\\Scripts\\python.exe -B -m streamlit run app\\Home.py
then open http://127.0.0.1:8501. Design: docs/plans/demo_frontend.md.

Amendment 2 (9 Dec 2026, "Canary in the coal mine"): a hero (the title and the story as native text beside a static
CSS 3D scene from app/ui.py) and the seven steps as cards on a mine-cart track. The look comes from app/ui.py, reached
as charts.ui like on every other page; no text of this page goes into raw HTML.
"""
import streamlit as st

from app import charts, guard

TITLE = "Canary"
LEAD = "A lab that measures its own reviewer."
STORY = ("Canary is a small AI scientist that measures its own reviewer: it gives the reviewer known-buggy and "
         "known-clean runs, blinded, so it knows how well the reviewer catches bugs, and only code decides verdicts "
         "and numbers.")
IDEA = "The idea: like a canary in a coal mine, it should warn early when the checking goes wrong."

st.set_page_config(page_title="Canary", layout="wide")

guard.require_safe(st)
ui = charts.ui
ui.apply_theme(st)

with ui.box(st, "hero"):
    words, scene = st.columns([5, 4], vertical_alignment="center")
    with words:
        st.title(TITLE)
        with ui.box(st, "lead"):
            st.markdown(LEAD)
        st.markdown(STORY)
        with ui.box(st, "idea"):
            st.markdown(IDEA)
    with scene:
        ui.hero(st)

st.markdown(
    "AI scientists use an AI reviewer to catch their own mistakes, but rarely **measure** whether that reviewer "
    "works. Canary borrows laboratory quality control: it mixes experiments with known planted bugs "
    "(*canaries*), known-clean ones (*controls*) and cosmetic-only ones (*shams*) into its work, **blinded**, so it "
    "measures its reviewer's real catch rate and false-alarm rate.")

st.subheader("The honest loop")
steps = [
    ("Propose", "The Scientist (a local LLM) proposes a hypothesis and an experiment."),
    ("Lock", "The pre-registration is hashed (SHA-256) before anything runs."),
    ("Run", "Code is generated from a fixed template and run in a sandbox."),
    ("Blind", "Run types (real, canary, control, sham) live in a sealed table; the reviewer sees blinded code only."),
    ("Review", "LLM reviewers and deterministic tripwires flag possible bugs."),
    ("Decide in code", "Verdicts and trust numbers are computed by code, never by an LLM."),
    ("Record", "Every step goes into a hash-chained, anchored ledger that cannot be changed quietly."),
]
# Amendment 2: the seven steps as cards on a mine-cart track (a lamp light travels from step 1 to step 7); each card
# has the step's number and name, then its text at body size and in the body colour (Part 3a, P4).
with ui.box(st, "track"):
    for number, (name, text) in enumerate(steps, start=1):
        with ui.box(st, f"step-{number}"):
            st.markdown(f"**{number}. {name}**")
            st.markdown(text)

st.subheader("What this demo shows")
with ui.box(st, "shows"):
    st.markdown(
        "- **Shown:** finished, already-analysed work only. Every number carries its source file and key.\n"
        "- **Not shown:** the sealed hidden-truth bank for RQ4 and anything still blind. It stays sealed until its "
        "review.\n"
        "- **Read-only:** this app reads an allowlist of files and verifies the ledger read-only. It writes nothing "
        "and calls no model.")
