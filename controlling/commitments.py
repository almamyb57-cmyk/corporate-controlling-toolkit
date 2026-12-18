"""Budget consumption, open commitments and the expense-request pipeline."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import Dataset, period_end

OPEN_STATUSES = {"PO issued", "Received"}
APPROVAL_SLA_DAYS = 10


def open_commitments(ds: Dataset, period: str) -> pd.DataFrame:
    """Approved spend not yet received (PO amount minus what was received)."""
    cutoff = period_end(period)
    er = ds.expense_requests
    approved = er["approved_date"].notna() & (er["approved_date"] <= cutoff)
    received = er["received_date"].notna() & (er["received_date"] <= cutoff)
    rec_amt = er["received_amount"].where(received, 0.0).fillna(0.0)
    out = er[approved].copy()
    out["open_commitment"] = (out["po_amount"] - rec_amt[approved]).clip(lower=0).round(2)
    return out[out["open_commitment"] > 0.005]


def budget_consumption(variance: pd.DataFrame, commitments: pd.DataFrame) -> pd.DataFrame:
    by_cc = variance.groupby(["function", "cost_center", "name"], as_index=False)[["budget_fy", "actual_ytd"]].sum()
    com = commitments.groupby("cost_center", as_index=False)["open_commitment"].sum()
    out = by_cc.merge(com, on="cost_center", how="left").fillna({"open_commitment": 0.0})
    out["consumed"] = out["actual_ytd"] + out["open_commitment"]
    out["available"] = out["budget_fy"] - out["consumed"]
    out["consumption_pct"] = np.where(out["budget_fy"] > 0, out["consumed"] / out["budget_fy"], np.nan)
    return out


def request_pipeline(ds: Dataset, period: str, variance: pd.DataFrame) -> pd.DataFrame:
    """Requests awaiting approval, with ageing and a budget check per cost centre and account."""
    cutoff = period_end(period)
    er = ds.expense_requests
    not_approved = er["approved_date"].isna() | (er["approved_date"] > cutoff)
    pending = er[(er["submitted_date"] <= cutoff) & not_approved & (er["status"] != "Rejected")].copy()
    pending["days_pending"] = (cutoff - pending["submitted_date"]).dt.days
    pending["overdue_approval"] = pending["days_pending"] > APPROVAL_SLA_DAYS

    com = open_commitments(ds, period).groupby(["cost_center", "gl_account"], as_index=False)["open_commitment"].sum()
    line = variance[["cost_center", "gl_account", "budget_fy", "actual_ytd"]].merge(
        com, on=["cost_center", "gl_account"], how="left").fillna({"open_commitment": 0.0})
    line["available_line"] = line["budget_fy"] - line["actual_ytd"] - line["open_commitment"]
    pending = pending.merge(line[["cost_center", "gl_account", "available_line"]],
                            on=["cost_center", "gl_account"], how="left")
    pending["available_line"] = pending["available_line"].fillna(0.0)
    pending["budget_check"] = np.where(pending["amount_requested"] > pending["available_line"],
                                       "Exceeds remaining budget", "Within budget")
    cols = ["request_id", "cost_center", "gl_account", "vendor", "description", "amount_requested",
            "submitted_date", "days_pending", "overdue_approval", "available_line", "budget_check"]
    return pending[cols].sort_values("amount_requested", ascending=False).reset_index(drop=True)
