"""Data-quality and internal-control checks run before the numbers are reported."""
from __future__ import annotations

import pandas as pd

from .accruals import compute_accruals
from .data import Dataset, period_end

OVER_INVOICE_TOLERANCE = 0.05   # 5 % above the PO amount


def run_checks(ds: Dataset, period: str) -> pd.DataFrame:
    cutoff = period_end(period)
    a = ds.actuals[ds.actuals["posting_date"] <= cutoff]
    er = ds.expense_requests
    issues: list[tuple] = []

    def add(check, severity, ref, detail, amount=None):
        issues.append((check, severity, ref, detail, amount))

    # 1. Master data mapping
    for name, df in [("GL posting", a), ("Expense request", er)]:
        ref_col = "document_id" if name == "GL posting" else "request_id"
        for r in df[~df["cost_center"].isin(ds.cost_centers["cost_center"])].itertuples():
            add("Unknown cost centre", "High", getattr(r, ref_col), f"{name} on {r.cost_center}", getattr(r, "amount", None))
        for r in df[~df["gl_account"].isin(ds.gl_accounts["gl_account"])].itertuples():
            add("Unknown GL account", "High", getattr(r, ref_col), f"{name} on {r.gl_account}", getattr(r, "amount", None))

    # 2. Possible duplicate supplier invoices (same vendor, cost centre, amount within 30 days)
    ap = a[a["source"] == "AP invoice"].sort_values("posting_date")
    for _, g in ap.groupby(["vendor", "cost_center", "amount"]):
        if len(g) > 1 and (g["posting_date"].max() - g["posting_date"].min()).days <= 30:
            add("Possible duplicate invoice", "High", ", ".join(g["document_id"]),
                f"{g['vendor'].iloc[0]} - {len(g)} invoices of EUR {g['amount'].iloc[0]:,.0f}", float(g["amount"].iloc[0]))

    # 3. Invoices on PO-driven accounts without an expense request (maverick spend)
    po_accounts = set(ds.gl_accounts.loc[ds.gl_accounts["accrual_eligible"], "gl_account"])
    mav = ap[ap["gl_account"].isin(po_accounts) & ap["request_id"].isna()]
    for r in mav.itertuples():
        add("Invoice without purchase order", "Medium", r.document_id, f"{r.vendor} on {r.cost_center}/{r.gl_account}", r.amount)

    # 4. Invoice above PO amount
    inv = er[er["invoiced_amount"].notna()]
    over = inv[inv["invoiced_amount"] > inv["po_amount"] * (1 + OVER_INVOICE_TOLERANCE)]
    for r in over.itertuples():
        add("Invoice above PO amount", "Medium", r.request_id,
            f"PO {r.po_amount:,.0f} vs invoiced {r.invoiced_amount:,.0f}", r.invoiced_amount - r.po_amount)

    # 5. Posting date outside the accounting period
    wrong = a[a["posting_date"].dt.strftime("%Y-%m") != a["period"]]
    for r in wrong.itertuples():
        add("Posting date outside period", "Low", r.document_id,
            f"Dated {r.posting_date:%Y-%m-%d} but booked in {r.period}", r.amount)

    # 6. Stale accruals (received long ago, still no invoice)
    for r in compute_accruals(ds, period).query("stale").itertuples():
        add("Stale accrual (> 90 days)", "Medium", r.request_id,
            f"{r.vendor} - received {r.received_date:%Y-%m-%d}, chase invoice or release", r.accrual_amount)

    return pd.DataFrame(issues, columns=["check", "severity", "reference", "detail", "amount"])
