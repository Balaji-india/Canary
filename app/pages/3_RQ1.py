"""Page 3 of the demo frontend: RQ1, Skeptic A on rq1-full, with Skeptic B beside it. Aggregates only: the loader
removes the per-run records before this page could see them. Every number comes from app.views with its source.
Design: docs/plans/demo_frontend.md section 6.
"""
import streamlit as st

from app import charts, guard, views

st.set_page_config(page_title="Canary: RQ1", layout="wide")

guard.require_safe(st)

st.title("RQ1: can a small local reviewer tell buggy runs from clean ones?")
view = charts.load(st, views.rq1)

st.markdown(
    "The reviewer saw blinded scripts: canaries (a planted bug), controls (clean) and shams (clean, cosmetic changes "
    "only). It did not know which was which. **Recall** is how many canaries it flagged; **specificity** is how many "
    "clean runs it passed. **Youden's J** is recall plus specificity minus one: near zero means the reviewer cannot "
    "tell buggy runs from clean ones, however often it flags.")
charts.note(st, view["batch"])
charts.row(st, [view["model"]] + view["counts"])

st.subheader("Skeptic A")
charts.row(st, view["headline"])
charts.row(st, view["detail"])

st.subheader("Skeptic B beside Skeptic A (same batch)")
for column, reviewer in zip(st.columns(len(view["comparison"])), view["comparison"]):
    with column:
        st.markdown(f"**{reviewer['label']}**")
        for key in ("model", "recall", "specificity", "j"):
            charts.show(st, reviewer[key])
rates = [r[key] for key in ("recall", "specificity") for r in view["comparison"]]
charts.figure(st, charts.interval_chart(charts.rate_rows(rates), xlabel="share of runs",
                                        title="Canaries flagged and clean runs passed"),
              "dots: the files' raw rates; bars: their intervals  \n"
              + "  \n".join(charts.source_caption(r) for r in rates))

st.subheader("Figures from the RQ1 evaluation")
for column, image in zip(st.columns(len(view["figures"])), view["figures"]):
    with column:
        st.image(image.data, caption=image.label)
        st.caption(f"source: {image.source}")
