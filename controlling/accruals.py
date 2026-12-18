"""Month-end accruals for goods and services received but not yet invoiced (GRNI).

Rule (receipt-based accrual): for every expense request whose service was
received on or before the cut-off date, the accrual is the received amount
minus what has been invoiced by the cut-off. The accrual is booked on the last
day of the month and automatically reversed on the first day of the next one,
when the real invoice is expected.
"""
from __future__ import annotations

import pandas as pd

from .data import Dataset, period_end

ACCRUAL_ACCOUNT = "408100"   # Fournisseurs - factures non parvenues (French GAAP)
STALE_DAYS = 90


def compute_accruals(ds: Dataset, period: str) -> pd.DataFrame:
    """Open GRNI lines at the end of `period`."""
    cutoff = period_end(period)
    er = ds.expense_requests.copy()
    received = er["received_date"].notna() & (er["received_date"] <= cutoff)
    er = er[received].copy()
    invoiced = er["invoice_date"].notna() & (er["invoice_date"] <= cutoff)
    er["invoiced_to_date"] = er["invoiced_amount"].where(invoiced, 0.0).fillna(0.0)
    er["accrual_amount"] = (er["received_amount"] - er["invoiced_to_date"]).clip(lower=0).round(2)
    er = er[er["accrual_amount"] > 0.005].copy()
    er["days_since_receipt"] = (cutoff - er["received_date"]).dt.days
    er["aging"] = pd.cut(er["days_since_receipt"], [-1, 30, 60, 90, 10_000],
                         labels=["0-30 days", "31-60 days", "61-90 days", "> 90 days"]).astype(str)
    er["stale"] = er["days_since_receipt"] > STALE_DAYS
    cols = ["request_id", "po_number", "cost_center", "gl_account", "vendor", "description",
            "received_date", "received_amount", "invoiced_to_date", "accrual_amount",
            "days_since_receipt", "aging", "stale"]
    return er[cols].sort_values("accrual_amount", ascending=False).reset_index(drop=True)


def accrual_balance(ds: Dataset, period: str) -> pd.DataFrame:
    """Accrual balance by cost centre and account at the end of `period`."""
    acc = compute_accruals(ds, period)
    return (acc.groupby(["cost_center", "gl_account"], as_index=False)["accrual_amount"].sum()
               .rename(columns={"accrual_amount": "amount"}))


def journal_entries(accruals: pd.DataFrame, period: str) -> pd.DataFrame:
    """Accrual entries at period end and their reversal on day 1 of next period."""
    end = period_end(period)
    reversal_date = end + pd.Timedelta(days=1)
    lines = []
    for i, r in enumerate(accruals.itertuples(), start=1):
        je = f"ACR-{period}-{i:03d}"
        text = f"GRNI accrual {r.request_id} {r.vendor}"
        lines += [
            (je, end, "Accrual", r.gl_account, r.cost_center, r.accrual_amount, 0.0, text),
            (je, end, "Accrual", ACCRUAL_ACCOUNT, "", 0.0, r.accrual_amount, text),
            (je + "-R", reversal_date, "Reversal", ACCRUAL_ACCOUNT, "", r.accrual_amount, 0.0, "Reversal " + text),
            (je + "-R", reversal_date, "Reversal", r.gl_account, r.cost_center, 0.0, r.accrual_amount, "Reversal " + text),
        ]
    return pd.DataFrame(lines, columns=["journal_id", "posting_date", "type", "gl_account",
                                        "cost_center", "debit", "credit", "text"])
