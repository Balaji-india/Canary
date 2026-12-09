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

# Amendment 2 item 7: what works, in words only (no numbers), each with its status word and a link to its evidence.
# Every status and line was checked against PROGRESS.md and the evidence page's own text on 9 Dec 2026.
WORKS = [
    ("Scientist loop: propose, lock, run, record", "Ran for real",
     "Proposed, locked, ran and recorded its first experiments.", "pages/2_Lab_notebook.py", "Lab notebook"),
    ("Pre-registration locked by SHA-256 before running", "Ran for real",
     "Each plan is hashed before anything runs.", "pages/2_Lab_notebook.py", "Lab notebook"),
    ("Hash-chained ledger and anchor", "Shown live",
     "Press Verify chain now: every hash is recomputed, read-only.", "pages/2_Lab_notebook.py", "Lab notebook"),
    ("Blinded reviewer measured on canaries, controls and shams (RQ1)", "Measured",
     "Shows whether the reviewer can tell buggy runs from clean ones.", "pages/3_RQ1.py", "RQ1"),
    ("Saboteur: bug classes, decoys, equal-length padding", "Measured",
     "Bugs in an obvious and a subtle tier; decoys and one script length remove the size cue.",
     "pages/4_Bugs_and_controls.py", "Bugs and controls"),
    ("Ceiling check: a much larger reviewer against locked tests", "Locked test passed",
     "A much larger model passed every locked test: the task can be done.", "pages/5_Ceiling.py", "Ceiling"),
    ("Tripwires: plain code checks", "Locked test passed",
     "Passed their locked test; B09 is not covered.", "pages/6_Tripwires.py", "Tripwires"),
    ("Trust numbers: pooled beside the worst class, decisive share D", "Measured",
     "Catch counts per class, the pooled count always beside the worst class, and the decisive share D.",
     "pages/7_Trust_and_drift.py", "Trust and drift"),
    ("Drift rules R1-R3", "Synthetic demo only",
     "Shown on made-up records; not yet run on real reviews.", "pages/7_Trust_and_drift.py", "Trust and drift"),
    ("RQ4 hidden-truth test (bank sealed)", "Designed, not run yet",
     "The bank is built and sealed; nothing of it has been reviewed or shown.", "pages/8_What_comes_next.py",
     "What comes next"),
]
LEGEND = ("**Shown live:** works on screen during the demo. **Ran for real:** ran on real runs and is recorded in "
          "the ledger. **Locked test passed:** passed a test whose bars were fixed before the run. **Measured:** "
          "measured on already-analysed runs. **Synthetic demo only:** shown on made-up records only. **Designed, "
          "not run yet:** planned and written down; not run yet.")

st.subheader("What works")
with ui.box(st, "legend-row"):
    with st.container(horizontal=True, key="cn-legend"):
        for word in ui.STATUS_WORDS:
            ui.status_pill(st, word, "legend")
    st.markdown(LEGEND)
with ui.box(st, "works"):
    for number, (name, status, line, page, page_name) in enumerate(WORKS, start=1):
        with ui.box(st, f"work-{number}"):
            st.markdown(f"**{name}**")
            ui.status_pill(st, status, str(number))
            st.markdown(line)
            st.page_link(page, label=f"See it: {page_name}")

st.subheader("Live parts of this demo")
with ui.box(st, "live"):
    st.markdown(
        "- **Page 2, Verify chain now:** a separate read-only check that recomputes every hash of the ledger each "
        "time you press it.\n"
        "- **The drift rules, in a second window:** `.venv\\Scripts\\python.exe -B -m canary.drift --demo` fires "
        "R1, R2 and R3 once each on synthetic records. No ledger, no model, no sealed table; it writes nothing.")

st.subheader("What this demo shows")
with ui.box(st, "shows"):
    st.markdown(
        "- **Shown:** finished, already-analysed work only. Every number carries its source file and key.\n"
        "- **Not shown:** the sealed hidden-truth bank for RQ4 and anything still blind. It stays sealed until its "
        "review.\n"
        "- **Read-only:** this app reads an allowlist of files and verifies the ledger read-only. It writes nothing "
        "and calls no model.")
