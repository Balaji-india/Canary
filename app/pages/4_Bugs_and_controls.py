"""Page 4 of the demo frontend: the saboteur's catalog and the proof that decoys remove the script-size cue.
No effect-size numbers (no result file holds them). Every value comes from app.views with its source.
Design: docs/plans/demo_frontend.md section 6, decision 3.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: bugs and controls", layout="wide")

guard.require_safe(st)

st.title("Bugs and controls")
view = charts.load(st, views.bugs_and_controls)

st.markdown(
    "Each bug class has an **obvious** and a **subtle** tier. The saboteur plants one of them into a copy of a clean "
    "experiment (a **canary**). **Controls** are clean copies; **shams** are clean copies with cosmetic changes only. "
    "The reviewer never knows which is which.")
charts.table(st, view["catalog"])

st.subheader("Decoys: no size cue")
st.markdown(
    "A buggy script could give itself away by its size alone. So each clean run gets a harmless **decoy**: code "
    "with the same size and shape as one bug's edit, in the canaries' proportions, and then every script is padded "
    "to one length. The proof below asks, for each size feature, whether it separates buggy from clean scripts: an "
    "AUC of one half, with an interval that holds one half, means it does not.")
charts.note(st, view["rule"])
charts.row(st, [view["passes"]])
for plan in view["plans"]:
    st.markdown(f"#### {plan['name']}")
    charts.row(st, [plan["decoys"], plan["passes"]])
    charts.row(st, [plan["runs"], plan["buggy"]])
    features = plan["features"]
    rows = [(r[0], r[1].value, r[2].value[0], r[2].value[1]) for r in features.rows]
    left, right = st.columns(2)
    with left:
        charts.figure(st, charts.interval_chart(rows, xlabel="AUC (buggy vs clean)", reference=charts.CHANCE_AUC,
                                                reference_label="no cue"),
                      "dots: AUC; bars: its interval  \n" + f"source: {features.source}")
    with right:
        charts.table(st, features)
