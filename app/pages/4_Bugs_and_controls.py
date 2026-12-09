"""Page 4 of the demo frontend: the saboteur's catalog and the proof that decoys remove the script-size cue.
No effect-size numbers (no result file holds them). Every value comes from app.views with its source.
Part 3a: a takeaway line; the decoy proof trimmed to the largest plan (decoys vs the old design in one chart and one
table) plus one line per other plan; a Sources table at the bottom.
Amendment 2: the Canary look; the decoy paragraph split in two (no sentence dropped).
Design: docs/plans/demo_frontend.md section 6, decision 3.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: bugs and controls", layout="wide")

guard.require_safe(st)
charts.ui.apply_theme(st)  # Amendment 2: the Canary look (app/ui.py, reached as charts.ui)

charts.ui.page_header(st, "Bugs and controls",
                      "What must the reviewer find, and could script size give the answer away?")
view = charts.load(st, views.bugs_and_controls)
charts.takeaway(st, view["takeaway"])

st.markdown(
    "The saboteur plants one bug (obvious or subtle tier) into a copy of a clean experiment: a **canary**. "
    "**Controls** are clean copies; **shams** are clean copies with cosmetic changes only. The reviewer never knows "
    "which is which.")
charts.table(st, view["catalog"])

st.subheader("Decoys: no size cue")
d = view["decoys"]
st.markdown(
    "A buggy script could give itself away by its size alone. So each clean run gets a harmless **decoy** (code with "
    "the size and shape of one bug's edit), and every script is padded to one length.\n\nFor each size feature the "
    "proof asks whether it separates buggy from clean scripts: an AUC of one half, with an interval that holds one "
    f"half, means it does not. A plan passes when that holds for every feature. Intervals: {d['interval_name']}.")
charts.notes_line(st, d["passes"] + d["size"], lead=d["plan"])
rows = d["features"].rows
labels = [r[0] for r in rows]
series = [(d["with_label"], [(r[1].value, r[2].value[0], r[2].value[1]) for r in rows]),
          (d["without_label"], [(r[4].value, r[5].value[0], r[5].value[1]) for r in rows])]
charts.figure(st, charts.paired_chart(labels, series, xlabel="AUC (buggy vs clean)", reference=charts.CHANCE_AUC,
                                      reference_label="no cue (one half)", title=d["plan"]),
              "markers: AUC; bars: its interval; " + charts.short_files([d["features"]]))
charts.table(st, d["features"])
for other in d["others"]:
    charts.notes_line(st, other["passes"], lead=other["plan"])

charts.sources(st, view)
