# Corporate Functions Controlling Toolkit

A Python tool that runs the month-end controlling cycle of a group's **corporate functions** (Presidency, General Management, Legal, Finance, HR, Communications, Digital). It covers the whole close:

- budget vs actual vs forecast;
- accruals for services received but not invoiced, with their journal entries;
- budget consumption including open commitments;
- expense requests waiting for approval;
- data-quality checks.

It produces an Excel controlling pack and an interactive dashboard.

![Dashboard](docs/dashboard_overview.png)

## Why this project

A corporate functions controller spends the close answering the same questions every month:

1. **Where are we against budget?** You need the month, the year to date and the full-year landing, and you need them on an *accrual basis*. Cash-basis invoices alone give a wrong picture.
2. **What is not invoiced yet?** Services were delivered but the supplier invoice has not arrived. Those costs must be accrued, and the accrual reversed the next month.
3. **Which variances need an explanation?** Small noise can be ignored. Material gaps go to the budget owner, together with the transactions behind them.
4. **Is the gap a timing or a permanent issue?** If the full-year landing is back on budget, the gap is a phasing (timing) difference. If not, it is permanent and the forecast must change.
5. **How much budget is really left?** Remaining budget is the full-year budget minus actuals *and* approved purchase orders. Requests that would exceed it must be flagged before they are approved.
6. **Can we trust the data?** Duplicate invoices, unmapped cost centres, invoices with no PO, invoices above their PO, stale accruals.

Most open-source "variance analysis" projects only cover point 1. This toolkit links the whole chain: **expense request → PO → receipt → accrual → invoice → variance → full-year landing**.

## What it does

| Area | Output |
|---|---|
| Budget vs actual | Month, YTD and full year by cost centre × account, rolled up by function and by cost nature |
| Accrual basis | `month cost = invoices + closing accrual - opening accrual` |
| Materiality | Lines flagged when the variance is ≥ EUR 25k **and** ≥ 10 %, or ≥ EUR 100k (configurable) |
| Driver hints | For each flagged line, the largest postings behind it and any open accrual |
| Timing vs permanent | Based on the full-year landing (YTD actual + remaining forecast) vs budget |
| Accruals (GRNI) | Received amount minus invoiced amount at cut-off, with ageing; lines over 90 days flagged as stale |
| Journal entries | Dr expense / Cr 408100 at month-end, auto-reversal on day 1 of the next month, with a balance check |
| Budget consumption | Actual + open commitments vs full-year budget, per cost centre |
| Approval pipeline | Pending requests, days waiting (10-day SLA), and a check against remaining budget |
| Data checks | Unknown cost centre or account, possible duplicate invoice, invoice without PO, invoice above PO, posting outside its period, stale accrual |
| Excel pack | 7 sheets: values for inputs, **live formulas** for variances, flagged rows highlighted, a blank column for the owner's comment |
| Dashboard | Streamlit app: period selector, materiality sliders, charts, a download button for the pack, and upload of your own CSVs |

## Quick start

```bash
git clone https://github.com/<your-username>/corporate-controlling-toolkit.git
cd corporate-controlling-toolkit
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m controlling --period 2027-03                   # writes reports/controlling_pack_2027-03.xlsx
streamlit run app/streamlit_app.py                       # opens the dashboard
pytest                                                   # runs the tests
```

Command-line options: `--data <folder>`, `--period YYYY-MM`, `--abs 25000`, `--pct 0.10`, `--out reports`.

## Sample data and what the tool finds

`data/sample/` holds a synthetic FY2027 dataset for a **fictional** biopharma group: 9 cost centres, 10 accounts, a EUR 51.4m budget and three closed months. `scripts/generate_sample_data.py` rebuilds it from scratch. Every company and vendor name is invented.

The dataset contains realistic situations. At the March 2027 close, the tool finds:

| Situation in the data | What the tool reports |
|---|---|
| Litigation: external counsel far above budget | Legal fees +177 % YTD, **Permanent**, landing +EUR 0.59m |
| Partners event moved from March to September | Events −88 % YTD, **Timing** (full year back in line) |
| Licence renewal priced +20 % | Software licences +13 %, **Permanent** |
| Unbudgeted executive search fee | HR consulting flagged, with the vendor in the driver hint |
| ERP consultants delivered on 27 March, invoice not received | EUR 140k accrual and its journal entries |
| December advisory work still not invoiced | Stale accrual (> 90 days): chase or release |
| Same invoice booked twice | Possible duplicate invoice |
| Invoice of 58k on a 50k PO | Invoice above PO amount |
| EUR 320k request on an already overspent line | "Exceeds remaining budget" in the approval pipeline |

## Input files

Six CSV files, in the format of an ERP export (see `data/sample/` for examples):

| File | Key columns |
|---|---|
| `cost_centers.csv` | cost_center, name, function |
| `gl_accounts.csv` | gl_account, description, cost_nature, accrual_eligible |
| `budget.csv` / `forecast.csv` | fiscal_year, period (YYYY-MM), cost_center, gl_account, amount |
| `actuals.csv` | document_id, posting_date, period, cost_center, gl_account, vendor, description, source, request_id, amount |
| `expense_requests.csv` | request_id, status, submitted / approved / received / invoice dates, po_amount, received_amount, invoiced_amount |

## Project structure

```
controlling/
  data.py          load and type the input files
  accruals.py      GRNI accruals, ageing, journal entries and reversals
  variance.py      accrual-basis actuals, variances, materiality, timing vs permanent, landing
  commitments.py   open commitments, budget consumption, approval pipeline
  checks.py        data-quality and internal-control checks
  report.py        Excel controlling pack (openpyxl)
  __main__.py      command line
app/streamlit_app.py   dashboard
scripts/generate_sample_data.py
tests/             unit tests on a hand-checked mini dataset + sample scenarios
docs/methodology.md
```

## Methodology

See [docs/methodology.md](docs/methodology.md): sign conventions, the accrual formula with a worked example, materiality rules and how "timing" is separated from "permanent".

## Limitations and next steps

- Single currency (EUR), calendar fiscal year.
- No cost allocations or recharges between cost centres yet.
- Personnel costs are compared in amounts only. A headcount (FTE) bridge would explain salary variances better.
- Next: read SAP / Workday exports directly, add a commentary workflow per budget owner, and add a rolling forecast based on run-rates.

## About

Built by Almamy BARRY (M1 Finance & Quants, SKEMA Business School) as a learning project on management control, with the help of AI coding tools. The data are synthetic.
