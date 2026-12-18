"""Unit tests on a tiny hand-made dataset where every number can be checked by hand."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controlling.accruals import compute_accruals, journal_entries  # noqa: E402
from controlling.checks import run_checks  # noqa: E402
from controlling.commitments import open_commitments, request_pipeline  # noqa: E402
from controlling.data import Dataset, load_dataset  # noqa: E402
from controlling.variance import Materiality, variance_table  # noqa: E402

T = pd.Timestamp


def er(rid, amount, received=None, invoiced=None, inv_amount=None, approved=T("2027-01-02"),
       submitted=T("2027-01-01"), status="Invoiced", cc="CC1", gl="622800"):
    return dict(request_id=rid, cost_center=cc, gl_account=gl, vendor="V", description=rid, requester="x",
                amount_requested=amount, status=status, submitted_date=submitted, approved_date=approved,
                po_number="PO" + rid, po_amount=amount, received_date=received,
                received_amount=amount if received is not None else None,
                invoice_date=invoiced, invoiced_amount=(inv_amount if inv_amount is not None else amount)
                if invoiced is not None else None)


@pytest.fixture
def ds() -> Dataset:
    budget = pd.DataFrame([(2027, f"2027-{m:02d}", "CC1", "622800", 100.0) for m in range(1, 13)],
                          columns=["fiscal_year", "period", "cost_center", "gl_account", "amount"])
    requests = pd.DataFrame([
        er("A", 100.0, T("2027-01-10"), T("2027-01-20")),            # received and invoiced in Jan
        er("B", 50.0, T("2027-01-25"), T("2027-02-05")),             # received Jan, invoiced Feb -> Jan accrual
        er("C", 80.0, T("2027-02-20"), None, status="Received"),      # received Feb, no invoice -> Feb accrual
        er("D", 40.0, None, None, status="PO issued"),               # open commitment only
        er("E", 1000.0, None, None, approved=None, submitted=T("2027-02-10"), status="Submitted"),
    ])
    actuals = pd.DataFrame([
        ("D1", T("2027-01-20"), "2027-01", "CC1", "622800", "V", "inv A", "AP invoice", "A", 100.0),
        ("D2", T("2027-02-05"), "2027-02", "CC1", "622800", "V", "inv B", "AP invoice", "B", 50.0),
        ("D3", T("2027-02-12"), "2027-02", "CC9", "622800", "W", "no PO", "AP invoice", None, 30.0),
    ], columns=["document_id", "posting_date", "period", "cost_center", "gl_account", "vendor",
                "description", "source", "request_id", "amount"])
    return Dataset(
        cost_centers=pd.DataFrame({"cost_center": ["CC1"], "name": ["Test"], "function": ["F"]}),
        gl_accounts=pd.DataFrame({"gl_account": ["622800"], "description": ["Consulting"],
                                  "cost_nature": ["External"], "accrual_eligible": [True]}),
        budget=budget, forecast=budget.copy(), actuals=actuals, expense_requests=requests)


def test_accrual_is_received_minus_invoiced(ds):
    jan = compute_accruals(ds, "2027-01")
    assert jan.set_index("request_id")["accrual_amount"].to_dict() == {"B": 50.0}
    feb = compute_accruals(ds, "2027-02")
    assert feb.set_index("request_id")["accrual_amount"].to_dict() == {"C": 80.0}


def test_journal_entries_balance_and_reverse(ds):
    je = journal_entries(compute_accruals(ds, "2027-02"), "2027-02")
    assert je.debit.sum() == pytest.approx(je.credit.sum())
    assert set(je.type) == {"Accrual", "Reversal"}
    assert (je[je.type == "Reversal"].posting_date == T("2027-03-01")).all()


def test_accrual_basis_month_and_ytd(ds):
    t = variance_table(ds, "2027-02").set_index("cost_center").loc["CC1"]
    # Feb: invoice B 50 + accrual C 80 - reversal of Jan accrual B 50 = 80
    assert t.actual_month == pytest.approx(80.0)
    # YTD: invoices 150 + closing accrual 80 = 230
    assert t.actual_ytd == pytest.approx(230.0)
    assert t.var_ytd == pytest.approx(30.0)


def test_materiality_flag(ds):
    # YTD variance is 30 on a budget of 200 (+15 %): below the default EUR 25k threshold
    assert not variance_table(ds, "2027-02").flag.any()
    strict = Materiality(abs_threshold=10, pct_threshold=0.10, hard_threshold=1_000)
    row = variance_table(ds, "2027-02", strict).iloc[0]
    assert row.flag and row.direction == "Unfavourable"


def test_commitments_and_pipeline(ds):
    com = open_commitments(ds, "2027-02")
    assert com.set_index("request_id")["open_commitment"].to_dict() == {"D": 40.0}
    t = variance_table(ds, "2027-02")
    pipe = request_pipeline(ds, "2027-02", t)
    assert pipe.request_id.tolist() == ["E"]
    # available on the line = FY budget 1200 - YTD actual 230 - open commitment 40 = 930 < 1000
    assert pipe.available_line.iloc[0] == pytest.approx(930.0)
    assert pipe.budget_check.iloc[0] == "Exceeds remaining budget"


def test_checks_find_unknown_cost_centre_and_missing_po(ds):
    checks = run_checks(ds, "2027-02")
    assert "Unknown cost centre" in set(checks.check)
    assert "Invoice without purchase order" in set(checks.check)


def test_sample_data_scenarios():
    sample = load_dataset(Path(__file__).resolve().parents[1] / "data" / "sample")
    t = variance_table(sample, "2027-03", Materiality()).set_index(["cost_center", "gl_account"])
    assert t.loc[("CC200", "622600"), "nature"] == "Permanent"     # litigation overspend
    assert t.loc[("CC500", "623400"), "nature"] == "Timing"        # event postponed to September
    checks = set(run_checks(sample, "2027-03").check)
    assert {"Possible duplicate invoice", "Stale accrual (> 90 days)", "Invoice above PO amount"} <= checks
