"""Generate a realistic, fully synthetic dataset for the Corporate Functions
of a fictional biopharma group ("Aurelia Biopharma").

The data mimics the exports a controller receives from an ERP at month-end:
cost centres, GL accounts, budget, latest estimate (forecast), GL postings and
expense requests / purchase orders. Every company, vendor and figure is made up.

Run:  python scripts/generate_sample_data.py
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)
FY = 2027
CUTOFF = date(2027, 3, 31)          # data extracted at the March close
OUT = Path(__file__).resolve().parents[1] / "data" / "sample"

# --------------------------------------------------------------------------
# Master data
# --------------------------------------------------------------------------
COST_CENTERS = [
    ("CC100", "Presidency Office", "Presidency"),
    ("CC110", "General Management Office", "General Management"),
    ("CC200", "Group Legal", "Legal & Compliance"),
    ("CC210", "Compliance & Ethics", "Legal & Compliance"),
    ("CC300", "Group Finance", "Finance"),
    ("CC400", "Human Resources", "Human Resources"),
    ("CC500", "Corporate Communications", "Communications & Affairs"),
    ("CC600", "Corporate Affairs & Public Policy", "Communications & Affairs"),
    ("CC700", "Corporate Digital & IT", "Digital"),
]

# French chart of accounts (PCG) flavour, as in a French legal entity.
GL_ACCOUNTS = [
    ("641000", "Salaries and wages", "Personnel", False),
    ("645000", "Social security charges", "Personnel", False),
    ("613200", "Office rent", "Facilities", False),
    ("622600", "Legal, audit and professional fees", "External services", True),
    ("622800", "Consulting and advisory fees", "External services", True),
    ("623400", "Events and sponsorship", "Communication & events", True),
    ("625100", "Travel and accommodation", "Travel", False),
    ("618500", "Training and conferences", "Training", True),
    ("651100", "Software licences and subscriptions", "IT & licences", True),
    ("628100", "Memberships and contributions", "Other", False),
]
ACCRUABLE = {gl for gl, _, _, acc in GL_ACCOUNTS if acc}

# Annual budget (EUR) per cost centre and account. Social charges are derived.
ANNUAL = {
    "CC100": {"641000": 1_800_000, "622800": 600_000, "625100": 400_000, "623400": 200_000, "628100": 150_000},
    "CC110": {"641000": 2_400_000, "622800": 1_200_000, "625100": 500_000, "613200": 2_400_000},
    "CC200": {"641000": 3_600_000, "622600": 720_000, "628100": 80_000, "618500": 60_000},
    "CC210": {"641000": 1_500_000, "622800": 300_000, "618500": 120_000, "651100": 180_000},
    "CC300": {"641000": 4_200_000, "622800": 1_500_000, "622600": 1_100_000, "651100": 600_000},
    "CC400": {"641000": 2_800_000, "622800": 500_000, "618500": 900_000, "651100": 350_000},
    "CC500": {"641000": 1_900_000, "623400": 1_400_000, "622800": 800_000, "625100": 200_000},
    "CC600": {"641000": 1_200_000, "622800": 400_000, "628100": 350_000, "625100": 250_000},
    "CC700": {"641000": 2_600_000, "651100": 2_400_000, "622800": 1_800_000},
}
SOCIAL_RATE = 0.45

VENDORS = {
    "622600": ["Lexington & Ward LLP", "Northgate Audit & Associes", "Valmont Avocats"],
    "622800": ["Meridian Consulting", "Clearview Advisory", "Corvus Partners", "Halden Strategy"],
    "623400": ["Atlas Events", "Lumen Live Agency"],
    "618500": ["Campus Pro Formation", "Skillbridge Academy"],
    "651100": ["Brightline Software", "Quantis Cloud", "Datavane Systems"],
}

# --------------------------------------------------------------------------
# Phasing helpers
# --------------------------------------------------------------------------
MONTHS = list(range(1, 13))


def flat(total):
    return np.full(12, total / 12)


def weights(total, w):
    w = np.asarray(w, dtype=float)
    return total * w / w.sum()


def salaries(total):
    # flat, with a 2.5% merit increase from April
    base = total / (3 + 9 * 1.025)
    return np.array([base] * 3 + [base * 1.025] * 9)


TRAVEL_W = [0.9, 1, 1.1, 1.05, 1.05, 1.0, 0.8, 0.4, 1.1, 1.1, 1.05, 0.75]


def phase(cc: str, gl: str, total: float) -> np.ndarray:
    if gl == "641000":
        return salaries(total)
    if gl == "625100":
        return weights(total, TRAVEL_W)
    if gl == "613200":                       # quarterly rent, payable in advance
        return weights(total, [1, 0, 0] * 4)
    if gl == "628100":                       # annual memberships billed in January
        return weights(total, [7.7] + [0.3] * 11)
    if cc == "CC700" and gl == "651100":     # annual licence renewal in January
        return np.array([1_000_000 + 1_400_000 / 12] + [1_400_000 / 12] * 11)
    if cc == "CC500" and gl == "623400":     # partners event (Mar), AGM (May) ...
        v = np.array([0, 0, 350, 0, 250, 300, 0, 0, 200, 0, 200, 0], float) * 1000
        rest = total - v.sum()
        v[v == 0] = rest / (v == 0).sum()
        return v
    if cc == "CC100" and gl == "623400":
        return weights(total, [0.1] * 5 + [6] + [0.1] * 5 + [4])
    if cc == "CC300" and gl == "622800":     # ERP transformation project
        return np.array([80, 120, 150, 180, 180, 150, 100, 40, 150, 150, 120, 80], float) * 1000
    if cc == "CC300" and gl == "622600":     # statutory audit cycle
        return np.array([0, 300, 250, 0, 0, 0, 200, 0, 100, 0, 0, 250], float) * 1000
    return flat(total)


def period(m: int, year: int = FY) -> str:
    return f"{year}-{m:02d}"


def month_end(y: int, m: int) -> date:
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


# --------------------------------------------------------------------------
# Budget and latest estimate
# --------------------------------------------------------------------------
def build_budget() -> pd.DataFrame:
    rows = []
    for cc, lines in ANNUAL.items():
        lines = dict(lines)
        lines["645000"] = lines["641000"] * SOCIAL_RATE
        for gl, total in lines.items():
            for m, amt in zip(MONTHS, phase(cc, gl, total)):
                rows.append((FY, period(m), cc, gl, round(float(amt), 2)))
    return pd.DataFrame(rows, columns=["fiscal_year", "period", "cost_center", "gl_account", "amount"])


def build_forecast(budget: pd.DataFrame) -> pd.DataFrame:
    """Latest Estimate prepared after the February close (LE 2+10)."""
    fc = budget.copy()
    key = lambda cc, gl, m: (fc.cost_center == cc) & (fc.gl_account == gl) & (fc.period == period(m))
    # Litigation: external counsel expected +90k per month Feb-Jun
    for m in range(2, 7):
        fc.loc[key("CC200", "622600", m), "amount"] += 90_000
    # Partners event postponed from March to September (timing only)
    fc.loc[key("CC500", "623400", 3), "amount"] -= 350_000
    fc.loc[key("CC500", "623400", 9), "amount"] += 350_000
    # Licence renewal known at +20% after January invoice
    fc.loc[key("CC700", "651100", 1), "amount"] += 200_000
    fc["amount"] = fc["amount"].round(2)
    return fc


# --------------------------------------------------------------------------
# Expense requests (purchase requisitions / POs) and GL postings
# --------------------------------------------------------------------------
_er_seq = iter(range(1, 10_000))
_inv_seq = iter(range(1, 100_000))


def er_id():
    return f"ER-{FY}-{next(_er_seq):04d}"


def rand_day(y, m, lo=3, hi=28):
    return date(y, m, int(RNG.integers(lo, hi + 1)))


def make_er(cc, gl, amount, received, description, vendor=None, invoice_lag=None,
            invoiced_amount=None, status_override=None, submitted=None):
    vendor = vendor or RNG.choice(VENDORS[gl])
    submitted = submitted or received - timedelta(days=int(RNG.integers(12, 35)))
    approved = submitted + timedelta(days=int(RNG.integers(1, 6)))
    if invoice_lag is None:
        u = RNG.random()
        if u < 0.55:
            invoice_lag = int(RNG.integers(1, 10))
        elif u < 0.95:
            invoice_lag = int(RNG.integers(12, 35))
        else:
            invoice_lag = int(RNG.integers(40, 60))
    invoice_date = received + timedelta(days=invoice_lag) if invoice_lag >= 0 else None
    return {
        "request_id": er_id(), "cost_center": cc, "gl_account": gl, "vendor": vendor,
        "description": description, "requester": f"{cc} budget owner",
        "amount_requested": round(amount, 2), "submitted_date": submitted,
        "approved_date": approved, "po_number": None, "po_amount": round(amount, 2),
        "received_date": received, "received_amount": round(amount, 2),
        "invoice_date": invoice_date,
        "invoiced_amount": round(invoiced_amount if invoiced_amount is not None else amount, 2),
        "_status_override": status_override,
    }


DESCR = {
    "622600": "Professional fees", "622800": "Advisory services", "623400": "Event services",
    "618500": "Training session", "651100": "Software subscription",
}


def build_requests(budget: pd.DataFrame) -> list[dict]:
    ers: list[dict] = []
    b = budget.set_index(["cost_center", "gl_account", "period"])["amount"]

    # Routine spend on accruable accounts, Jan-Mar delivered, Apr-Jun committed
    for (cc, gl, per), amt in b.items():
        if gl not in ACCRUABLE or amt <= 0:
            continue
        m = int(per[-2:])
        if m > 6:
            continue
        if (cc, gl, m) in {("CC200", "622600", 2), ("CC200", "622600", 3),
                           ("CC500", "623400", 3), ("CC700", "651100", 1)}:
            continue  # handled by the scenarios below
        if m >= 4 and RNG.random() < 0.45:
            continue  # not every future month is already ordered
        total = amt * (1 + RNG.normal(0, 0.07))
        n = 1 if total < 40_000 else int(RNG.integers(2, 4))
        for share in RNG.dirichlet(np.ones(n)):
            received = rand_day(FY, m)
            ers.append(make_er(cc, gl, total * share, received, f"{DESCR[gl]} - {per}"))

    # Scenario 1: litigation, external counsel well above budget (permanent)
    for m, amt in [(2, 175_000), (3, 260_000)]:
        ers.append(make_er("CC200", "622600", amt, rand_day(FY, m, 5, 20),
                           f"Litigation counsel - {period(m)}", vendor="Lexington & Ward LLP", invoice_lag=5))
    # Scenario 2: partners event postponed to September (timing)
    ers.append(make_er("CC500", "623400", 18_400, date(FY, 3, 12), "Event venue deposit refund adj. / small events",
                       vendor="Atlas Events", invoice_lag=4))
    ev = make_er("CC500", "623400", 350_000, date(FY, 9, 15), "Annual partners event (postponed to Sep)",
                 vendor="Lumen Live Agency", submitted=date(FY, 1, 20))
    ers.append(ev)
    # Scenario 3: licence renewal +20% (permanent)
    ers.append(make_er("CC700", "651100", 1_200_000, date(FY, 1, 5), "Annual ERP & collaboration licence renewal",
                       vendor="Brightline Software", invoice_lag=10))
    ers.append(make_er("CC700", "651100", 1_400_000 / 12 * 0.98, date(FY, 1, 15), "Cloud subscriptions - 2027-01",
                       vendor="Quantis Cloud", invoice_lag=3))
    # Scenario 4: unbudgeted executive search fee
    ers.append(make_er("CC400", "622800", 95_000, date(FY, 3, 10), "Executive search - CFO Europe",
                       vendor="Corvus Partners", invoice_lag=18))
    # Scenario 5: ERP consultants delivered in March, invoice not yet received
    ers.append(make_er("CC300", "622800", 140_000, date(FY, 3, 27), "ERP rollout - consultants March",
                       vendor="Meridian Consulting", invoice_lag=25))
    # Scenario 6: stale receipt from December 2026, still not invoiced
    ers.append(make_er("CC600", "622800", 38_000, date(2026, 12, 10), "Public affairs advisory - Q4 2026",
                       vendor="Halden Strategy", invoice_lag=-1, submitted=date(2026, 10, 20)))
    # Scenario 7: invoice above PO amount
    ers.append(make_er("CC500", "622800", 50_000, date(FY, 2, 8), "Brand agency - campaign refresh",
                       vendor="Clearview Advisory", invoice_lag=12, invoiced_amount=58_000))
    # Scenario 8: requests pending approval at month-end
    for cc, gl, amt, d, txt in [
        ("CC200", "622600", 320_000, date(FY, 3, 16), "Litigation - expert witness fees"),
        ("CC400", "618500", 45_000, date(FY, 3, 24), "Leadership programme - cohort 2"),
        ("CC700", "622800", 120_000, date(FY, 3, 9), "Cybersecurity assessment"),
        ("CC100", "622800", 28_000, date(FY, 3, 27), "Board evaluation support"),
    ]:
        er = make_er(cc, gl, amt, date(FY, 5, 15), txt, submitted=d)
        er["_status_override"] = "Submitted"
        ers.append(er)
    return ers


def finalize_requests(ers: list[dict]) -> pd.DataFrame:
    """Apply the extraction cut-off: only what is known on 31 March 2027."""
    rows = []
    for i, er in enumerate(ers, start=1):
        er = dict(er)
        override = er.pop("_status_override")
        if er["submitted_date"] > CUTOFF:
            continue  # not yet requested at the extraction date
        er["po_number"] = f"PO{4500000 + i}"
        if override == "Submitted":
            er.update(approved_date=None, po_number=None, received_date=None, received_amount=None,
                      invoice_date=None, invoiced_amount=None, status="Submitted")
        elif er["received_date"] > CUTOFF:
            er.update(received_date=None, received_amount=None, invoice_date=None,
                      invoiced_amount=None, status="PO issued")
        elif er["invoice_date"] is None or er["invoice_date"] > CUTOFF:
            er.update(invoice_date=None, invoiced_amount=None, status="Received")
        else:
            er["status"] = "Invoiced"
        if er["approved_date"] and er["approved_date"] > CUTOFF:
            er.update(approved_date=None, po_number=None, status="Submitted")
        rows.append(er)
    cols = ["request_id", "cost_center", "gl_account", "vendor", "description", "requester",
            "amount_requested", "status", "submitted_date", "approved_date", "po_number", "po_amount",
            "received_date", "received_amount", "invoice_date", "invoiced_amount"]
    return pd.DataFrame(rows)[cols]


def build_actuals(budget: pd.DataFrame, er: pd.DataFrame) -> pd.DataFrame:
    rows = []

    def post(d, cc, gl, amt, vendor, descr, source, req=None, per=None):
        rows.append({"document_id": f"DOC{next(_inv_seq):06d}", "posting_date": d,
                     "period": per or d.strftime("%Y-%m"), "cost_center": cc, "gl_account": gl,
                     "vendor": vendor, "description": descr, "source": source,
                     "request_id": req, "amount": round(float(amt), 2)})

    b = budget.set_index(["cost_center", "gl_account", "period"])["amount"]
    for m in (1, 2, 3):
        per, end = period(m), month_end(FY, m)
        for (cc, gl, p), amt in b.items():
            if p != per:
                continue
            if gl == "641000":
                post(end, cc, gl, amt * (1 + RNG.normal(0, 0.01)), "Payroll", f"Payroll {per}", "Payroll")
            elif gl == "645000":
                post(end, cc, gl, amt * (1 + RNG.normal(0, 0.015)), "Payroll", f"Social charges {per}", "Payroll")
            elif gl == "613200" and amt > 0:
                post(date(FY, m, 1), cc, gl, amt, "Immobiliere du Parc", f"Rent Q{(m - 1) // 3 + 1} in advance", "AP invoice")
            elif gl == "625100":
                post(end, cc, gl, amt * (1 + RNG.normal(0, 0.08)), "Employee expense claims", f"Travel {per}", "Expense report")
            elif gl == "628100" and m == 1:
                post(date(FY, 1, 18), cc, gl, amt * 1.02, "Professional associations", "Annual memberships 2027", "AP invoice")
            elif gl == "628100":
                post(end, cc, gl, amt, "Professional associations", f"Contributions {per}", "AP invoice")

    # Supplier invoices matched to expense requests
    for r in er[er.invoice_date.notna()].itertuples():
        post(r.invoice_date, r.cost_center, r.gl_account, r.invoiced_amount, r.vendor,
             f"Invoice - {r.description}", "AP invoice", r.request_id)

    # Planted data-quality issues (what the controls should catch)
    post(date(FY, 2, 11), "CC210", "622800", 24_500, "Ethica Advisory", "Compliance training design", "AP invoice")
    post(date(FY, 2, 25), "CC210", "622800", 24_500, "Ethica Advisory", "Compliance training design", "AP invoice")
    post(date(FY, 3, 19), "CC110", "622800", 32_000, "Halden Strategy", "Strategy workshop facilitation", "AP invoice")
    post(date(FY, 2, 14), "CC999", "625100", 4_200, "Employee expense claims", "Travel - unmapped cost centre", "Expense report")
    post(date(FY, 2, 27), "CC600", "625100", 6_800, "Employee expense claims", "Travel - February claims", "Expense report", per="2027-03")
    return pd.DataFrame(rows).sort_values(["posting_date", "document_id"]).reset_index(drop=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(COST_CENTERS, columns=["cost_center", "name", "function"]).to_csv(OUT / "cost_centers.csv", index=False)
    pd.DataFrame(GL_ACCOUNTS, columns=["gl_account", "description", "cost_nature", "accrual_eligible"]).to_csv(
        OUT / "gl_accounts.csv", index=False)
    budget = build_budget()
    forecast = build_forecast(budget)
    er = finalize_requests(build_requests(budget))
    actuals = build_actuals(budget, er)
    budget.to_csv(OUT / "budget.csv", index=False)
    forecast.to_csv(OUT / "forecast.csv", index=False)
    er.to_csv(OUT / "expense_requests.csv", index=False)
    actuals.to_csv(OUT / "actuals.csv", index=False)
    print(f"Budget FY{FY}: EUR {budget.amount.sum():,.0f}")
    print(f"Actual postings: {len(actuals)} | Expense requests: {len(er)}")
    print(er.status.value_counts().to_string())


if __name__ == "__main__":
    main()
