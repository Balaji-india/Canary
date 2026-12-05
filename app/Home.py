"""Page 1 of the demo frontend: the idea and the honest loop, in words only (no numbers on this page).

Start (PowerShell, repo folder): .venv\\Scripts\\python.exe -B -m streamlit run app\\Home.py
then open http://127.0.0.1:8501. Design: docs/plans/demo_frontend.md.
"""
import streamlit as st

from app import guard

TITLE = "Canary: a lab that measures its own reviewer"

st.set_page_config(page_title="Canary", layout="wide")

guard.require_safe(st)

st.title(TITLE)
st.markdown(
    "AI scientists use an AI reviewer to catch their own mistakes, but rarely **measure** whether that reviewer "
    "works. Canary borrows laboratory quality control: it mixes experiments with known planted bugs "
    "(*canaries*), known-clean ones (*controls*) and cosmetic-only ones (*shams*) into its work, **blinded**, so it "
    "always knows its reviewer's real catch rate and false-alarm rate.")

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
# Part 3a (P4): the steps numbered 1-7 with an arrow between them, then each step's text at body size and in the
# body colour (it was a small grey caption, hard to read on a projector).
st.markdown("#### " +" → ".join(f"{number} {name}" for number, (name, _) in enumerate(steps, start=1)))
st.markdown("\n".join(f"{number}. **{name}:** {text}" for number, (name, text) in enumerate(steps, start=1)))

st.subheader("What this demo shows")
st.markdown(
    "- **Shown:** finished, already-analysed work only. Every number carries its source file and key.\n"
    "- **Not shown:** the sealed hidden-truth bank for RQ4 and anything still blind. It stays sealed until its "
    "review.\n"
    "- **Read-only:** this app reads an allowlist of files and verifies the ledger read-only. It writes nothing "
    "and calls no model.")
