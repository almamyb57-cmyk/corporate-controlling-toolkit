"""Interactive month-end dashboard.   Run: streamlit run app/streamlit_app.py"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from controlling.data import load_dataset  # noqa: E402
from controlling.report import build_pack, write_pack  # noqa: E402
from controlling.variance import Materiality  # noqa: E402

REQUIRED = ["cost_centers", "gl_accounts", "budget", "forecast", "actuals", "expense_requests"]
NAVY, RED, GREEN, GREY = "#1F3A5F", "#C0392B", "#1E8449", "#AAB7C4"

st.set_page_config(page_title="Corporate Functions Controlling", layout="wide")
st.title("Corporate Functions Controlling")
st.caption("Month-end close: budget vs actual, accruals, commitments and data checks. "
           "Sample data describe a fictional company.")

# ------------------------------------------------------------------ data
with st.sidebar:
    st.header("Data")
    files = st.file_uploader("Upload your 6 CSV files (optional)", type="csv", accept_multiple_files=True,
                             help="Same columns as data/sample: " + ", ".join(f"{n}.csv" for n in REQUIRED))
    folder = ROOT / "data" / "sample"
    if files:
        names = {Path(f.name).stem for f in files}
        missing = [n for n in REQUIRED if n not in names]
        if missing:
            st.warning("Missing: " + ", ".join(missing) + ". Using sample data.")
        else:
            tmp = Path(tempfile.mkdtemp())
            for f in files:
                (tmp / f.name).write_bytes(f.getvalue())
            folder = tmp
    ds = load_dataset(folder)
    period = st.selectbox("Closing period", ds.periods[::-1])
    st.header("Materiality")
    abs_t = st.number_input("Threshold (EUR)", 0, 1_000_000, 25_000, step=5_000)
    pct_t = st.slider("Threshold (%)", 0, 50, 10) / 100
    hard_t = st.number_input("Always explain above (EUR)", 0, 5_000_000, 100_000, step=25_000)

mat = Materiality(abs_t, pct_t, hard_t)
pack = build_pack(ds, period, mat)
v = pack.variance

# ------------------------------------------------------------------ KPIs
k = st.columns(5)
k[0].metric("YTD actual", f"€{v.actual_ytd.sum() / 1e6:,.2f}m",
            f"{(v.actual_ytd.sum() - v.budget_ytd.sum()) / 1e3:+,.0f}k vs budget", delta_color="inverse")
k[1].metric("FY landing", f"€{v.landing_fy.sum() / 1e6:,.2f}m",
            f"{(v.landing_fy.sum() - v.budget_fy.sum()) / 1e3:+,.0f}k vs budget", delta_color="inverse")
k[2].metric("Accruals booked", f"€{pack.accruals.accrual_amount.sum() / 1e3:,.0f}k", f"{len(pack.accruals)} lines",
            delta_color="off")
k[3].metric("Lines to explain", int(v.flag.sum()))
k[4].metric("Data issues", len(pack.checks),
            f"{(pack.checks.severity == 'High').sum()} high", delta_color="inverse")

st.download_button("Download the Excel controlling pack", write_pack(pack, mat=mat),
                   file_name=f"controlling_pack_{period}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

tabs = st.tabs(["Overview", "Variances", "Month-end accruals", "Budget & requests", "Data checks"])

# ------------------------------------------------------------------ overview
with tabs[0]:
    f = pack.by_function.sort_values("budget_ytd")
    fig = go.Figure()
    fig.add_bar(y=f.function, x=f.budget_ytd, name="Budget YTD", orientation="h", marker_color=GREY)
    fig.add_bar(y=f.function, x=f.actual_ytd, name="Actual YTD", orientation="h", marker_color=NAVY)
    fig.update_layout(barmode="group", height=420, title="YTD actual vs budget by function (EUR)",
                      margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)

    # Bridge from FY budget to FY landing, by function
    d = pack.by_function.assign(gap=lambda x: x.landing_fy - x.budget_fy).sort_values("gap", ascending=False)
    d = d[d.gap.abs() > 1]
    wf = go.Figure(go.Waterfall(
        x=["FY budget"] + d.function.tolist() + ["FY landing"],
        y=[v.budget_fy.sum()] + d.gap.tolist() + [0],
        measure=["absolute"] + ["relative"] * len(d) + ["total"],
        increasing=dict(marker=dict(color=RED)), decreasing=dict(marker=dict(color=GREEN)),
        totals=dict(marker=dict(color=NAVY))))
    wf.update_layout(height=420, title="Full-year budget to landing (EUR)", margin=dict(l=10, r=10, t=50, b=10))
    lo = min(v.budget_fy.sum(), v.landing_fy.sum())
    wf.update_yaxes(range=[lo * 0.97, max(v.budget_fy.sum(), v.landing_fy.sum()) * 1.01])
    st.plotly_chart(wf, use_container_width=True)

# ------------------------------------------------------------------ variances
with tabs[1]:
    st.subheader("Lines above materiality")
    st.caption("Costs: positive variance = overspend. 'Timing' means the full-year landing is back in line with "
               "budget; 'Permanent' means it is not.")
    flagged = v[v.flag].sort_values("var_ytd", key=abs, ascending=False)
    st.dataframe(flagged[["cost_center", "name", "description", "actual_ytd", "budget_ytd", "var_ytd",
                          "var_ytd_pct", "landing_vs_budget", "nature", "driver"]],
                 hide_index=True, use_container_width=True,
                 column_config={"var_ytd_pct": st.column_config.NumberColumn("var %", format="percent"),
                                **{c: st.column_config.NumberColumn(format="euro") for c in
                                   ["actual_ytd", "budget_ytd", "var_ytd", "landing_vs_budget"]}})
    with st.expander("All lines"):
        st.dataframe(v, hide_index=True, use_container_width=True)

# ------------------------------------------------------------------ accruals
with tabs[2]:
    st.subheader(f"Received not invoiced at {period} close")
    st.dataframe(pack.accruals, hide_index=True, use_container_width=True)
    je = pack.journal
    bal = round(je.debit.sum() - je.credit.sum(), 2)
    st.markdown(f"**Proposed journal entries** - debit {je.debit.sum():,.0f} / credit {je.credit.sum():,.0f} "
                f"({'balanced' if bal == 0 else 'NOT balanced'})")
    st.dataframe(je, hide_index=True, use_container_width=True)

# ------------------------------------------------------------------ commitments
with tabs[3]:
    c = pack.consumption.sort_values("consumption_pct", ascending=False)
    fig = go.Figure()
    fig.add_bar(y=c.name, x=c.actual_ytd, name="Actual YTD", orientation="h", marker_color=NAVY)
    fig.add_bar(y=c.name, x=c.open_commitment, name="Open commitments", orientation="h", marker_color="#5DADE2")
    fig.add_bar(y=c.name, x=c.available.clip(lower=0), name="Available", orientation="h", marker_color="#E5E8EC")
    fig.update_layout(barmode="stack", height=420, title="Full-year budget consumption by cost centre (EUR)",
                      margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)
    st.subheader("Requests awaiting approval")
    st.dataframe(pack.pipeline, hide_index=True, use_container_width=True)

# ------------------------------------------------------------------ checks
with tabs[4]:
    st.subheader("Data-quality and internal-control checks")
    st.dataframe(pack.checks, hide_index=True, use_container_width=True)
