"""Monthly controlling pack in Excel, built the way a controller would share it:
values for inputs, live formulas for variances, flagged lines highlighted and a
blank column for the budget owner's commentary."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .accruals import compute_accruals, journal_entries
from .checks import run_checks
from .commitments import budget_consumption, open_commitments, request_pipeline
from .data import Dataset
from .variance import Materiality, summary_by, variance_table

NAVY = "1F3A5F"
HEAD = PatternFill("solid", fgColor=NAVY)
FLAG = PatternFill("solid", fgColor="FFF2CC")
RED = PatternFill("solid", fgColor="F8D7DA")
GREEN = PatternFill("solid", fgColor="D4EDDA")
EUR = '#,##0;[Red]-#,##0'
PCT = '0.0%;[Red]-0.0%'
THIN = Border(bottom=Side(style="thin", color="D0D7DE"))


@dataclass
class Pack:
    period: str
    variance: pd.DataFrame
    by_function: pd.DataFrame
    by_nature: pd.DataFrame
    accruals: pd.DataFrame
    journal: pd.DataFrame
    commitments: pd.DataFrame
    consumption: pd.DataFrame
    pipeline: pd.DataFrame
    checks: pd.DataFrame


def build_pack(ds: Dataset, period: str, mat: Materiality | None = None) -> Pack:
    var = variance_table(ds, period, mat)
    acc = compute_accruals(ds, period)
    com = open_commitments(ds, period)
    return Pack(period, var, summary_by(var, "function"), summary_by(var, "cost_nature"), acc,
                journal_entries(acc, period), com, budget_consumption(var, com),
                request_pipeline(ds, period, var), run_checks(ds, period))


# ---------------------------------------------------------------- helpers
def _title(ws, text, sub):
    ws["A1"] = text
    ws["A1"].font = Font(size=16, bold=True, color=NAVY)
    ws["A2"] = sub
    ws["A2"].font = Font(italic=True, color="555555")


def _table(ws, df: pd.DataFrame, start_row: int, formats: dict[str, str] | None = None,
           formulas: dict[str, str] | None = None, widths: dict[str, int] | None = None,
           order: list[str] | None = None) -> tuple[int, int]:
    """Write df at start_row. `formulas` maps a column name to a template using
    {col_name} placeholders that are replaced by the cell reference on the row."""
    formats, formulas, widths = formats or {}, formulas or {}, widths or {}
    cols = order or (list(df.columns) + [c for c in formulas if c not in df.columns])
    letter = {c: get_column_letter(i + 1) for i, c in enumerate(cols)}
    for j, c in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=j, value=c.replace("_", " ").capitalize())
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i, rec in enumerate(df.itertuples(index=False), start=start_row + 1):
        values = dict(zip(df.columns, rec))
        for j, c in enumerate(cols, start=1):
            if c in formulas:
                f = formulas[c]
                for name, l in letter.items():
                    f = f.replace("{" + name + "}", f"{l}{i}")
                v = f
            else:
                v = values[c]
                if isinstance(v, pd.Timestamp):
                    v = v.to_pydatetime().date()
                elif pd.isna(v) if not isinstance(v, (list, dict)) else False:
                    v = None
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = THIN
            if c in formats:
                cell.number_format = formats[c]
    for j, c in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(j)].width = widths.get(c, max(11, min(42, len(c) + 4)))
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    end_row = start_row + len(df)
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(cols))}{max(end_row, start_row)}"
    return end_row, len(cols)


def _cf(ws, rng_first_row, last_col, end, rule):
    """Add a conditional format only when the table has rows."""
    if end >= rng_first_row:
        ws.conditional_formatting.add(f"A{rng_first_row}:{last_col}{end}", rule)


def _money(cols):
    return {c: EUR for c in cols}


# ---------------------------------------------------------------- sheets
def _summary(wb, p: Pack, mat: Materiality):
    ws = wb.active
    ws.title = "Summary"
    _title(ws, f"Corporate Functions - Controlling pack {p.period}",
           "Accrual basis. Costs: a positive variance is an overspend (unfavourable). Sample data, fictional company.")
    v = p.variance
    kpis = [
        ("YTD actual (EUR)", v["actual_ytd"].sum(), EUR),
        ("YTD budget (EUR)", v["budget_ytd"].sum(), EUR),
        ("YTD variance (EUR)", "=B5-B6", EUR),
        ("Full-year budget (EUR)", v["budget_fy"].sum(), EUR),
        ("Full-year landing (EUR)", v["landing_fy"].sum(), EUR),
        ("Landing vs budget (EUR)", "=B9-B8", EUR),
        ("Open commitments (EUR)", p.commitments["open_commitment"].sum(), EUR),
        ("Accruals booked at month-end (EUR)", p.accruals["accrual_amount"].sum(), EUR),
        ("Lines above materiality", int(v["flag"].sum()), "0"),
        ("Data-quality issues", len(p.checks), "0"),
    ]
    for i, (label, val, fmt) in enumerate(kpis, start=5):
        ws.cell(row=i, column=1, value=label).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=val)
        c.number_format = fmt
    ws.cell(row=16, column=1, value=(f"Materiality: |YTD variance| >= EUR {mat.abs_threshold:,.0f} and >= "
                                     f"{mat.pct_threshold:.0%}, or >= EUR {mat.hard_threshold:,.0f}")).font = Font(italic=True)

    f = p.by_function[["function", "actual_ytd", "budget_ytd", "budget_fy", "landing_fy"]]
    end, ncol = _table(ws, f, 18, _money(["actual_ytd", "budget_ytd", "budget_fy", "landing_fy"]) |
                       {"var_ytd": EUR, "var_ytd_pct": PCT, "landing_vs_budget": EUR},
                       formulas={"var_ytd": "={actual_ytd}-{budget_ytd}",
                                 "var_ytd_pct": "=IF({budget_ytd}=0,\"\",{var_ytd}/{budget_ytd})",
                                 "landing_vs_budget": "={landing_fy}-{budget_fy}"},
                       widths={"function": 28})
    ws.freeze_panes = None
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 16
    for rng in (f"F19:F{end}", f"H19:H{end}"):
        ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], fill=RED))
        ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], fill=GREEN))

    ch = BarChart()
    ch.type, ch.title, ch.y_axis.title = "bar", "YTD actual vs budget by function", "EUR"
    ch.add_data(Reference(ws, min_col=2, max_col=3, min_row=18, max_row=end), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=19, max_row=end))
    ch.height, ch.width = 9, 18
    ws.add_chart(ch, "K4")


def _variance(wb, p: Pack):
    ws = wb.create_sheet("Variance detail")
    _title(ws, "Variance analysis by cost centre and account",
           "Highlighted rows are above materiality and need a comment from the budget owner.")
    v = p.variance.drop(columns=["var_month", "var_ytd", "var_ytd_pct", "var_vs_forecast_ytd", "landing_vs_budget"]).copy()
    v["flag"] = v["flag"].map({True: "Explain", False: ""})
    v["owner_comment"] = ""
    money = ["actual_month", "budget_month", "actual_ytd", "budget_ytd", "forecast_ytd", "budget_fy", "forecast_fy", "landing_fy"]
    end, ncol = _table(ws, v, 4, _money(money) | {"var_month": EUR, "var_ytd": EUR, "var_ytd_pct": PCT,
                                                  "var_vs_forecast": EUR, "landing_vs_budget": EUR},
                       formulas={"var_month": "={actual_month}-{budget_month}",
                                 "var_ytd": "={actual_ytd}-{budget_ytd}",
                                 "var_ytd_pct": "=IF({budget_ytd}=0,\"\",{var_ytd}/{budget_ytd})",
                                 "var_vs_forecast": "={actual_ytd}-{forecast_ytd}",
                                 "landing_vs_budget": "={landing_fy}-{budget_fy}"},
                       widths={"name": 30, "description": 30, "driver": 60, "owner_comment": 40, "function": 24},
                       order=["function", "cost_center", "name", "gl_account", "description", "cost_nature",
                              "actual_month", "budget_month", "var_month", "actual_ytd", "budget_ytd", "var_ytd",
                              "var_ytd_pct", "forecast_ytd", "var_vs_forecast", "budget_fy", "forecast_fy",
                              "landing_fy", "landing_vs_budget", "flag", "direction", "nature", "driver",
                              "owner_comment"])
    flag_col = get_column_letter(20)  # "flag" column in the order above
    _cf(ws, 5, get_column_letter(ncol), end, FormulaRule(formula=[f'${flag_col}5="Explain"'], fill=FLAG))


def _accruals(wb, p: Pack):
    ws = wb.create_sheet("Accruals")
    _title(ws, f"Goods / services received not invoiced at {p.period} close",
           "Accrual = received amount - invoiced by cut-off. Stale lines (> 90 days) must be chased or released.")
    a = p.accruals.copy()
    a["stale"] = a["stale"].map({True: "Yes", False: ""})
    end, _ = _table(ws, a, 4, _money(["received_amount", "invoiced_to_date", "accrual_amount"]),
                    widths={"description": 38, "vendor": 24})
    ws.cell(row=end + 2, column=1, value="Total accruals").font = Font(bold=True)
    col = get_column_letter(list(a.columns).index("accrual_amount") + 1)
    c = ws.cell(row=end + 2, column=list(a.columns).index("accrual_amount") + 1, value=f"=SUM({col}5:{col}{end})")
    c.number_format, c.font = EUR, Font(bold=True)


def _journal(wb, p: Pack):
    ws = wb.create_sheet("Journal entries")
    _title(ws, "Proposed accrual entries and automatic reversals",
           "Dr expense / Cr 408100 (invoices not yet received) at month-end; reversed on day 1 of next month.")
    end, _ = _table(ws, p.journal, 4, _money(["debit", "credit"]), widths={"text": 52, "journal_id": 18})
    ws.cell(row=end + 2, column=5, value="Totals").font = Font(bold=True)
    for col in ("F", "G"):
        c = ws[f"{col}{end + 2}"]
        c.value, c.number_format, c.font = f"=SUM({col}5:{col}{end})", EUR, Font(bold=True)
    ws.cell(row=end + 3, column=5, value="Balanced?").font = Font(bold=True)
    ws[f"F{end + 3}"] = f'=IF(ROUND(F{end + 2}-G{end + 2},2)=0,"Yes","NO - check")'


def _commitments(wb, p: Pack):
    ws = wb.create_sheet("Budget consumption")
    _title(ws, "Full-year budget consumption by cost centre",
           "Consumed = YTD actual + open commitments (approved POs not yet received).")
    c = p.consumption.drop(columns=["consumed", "available", "consumption_pct"])
    end, _ = _table(ws, c, 4, _money(["budget_fy", "actual_ytd", "open_commitment"]) |
                    {"consumed": EUR, "available": EUR, "consumption_pct": PCT},
                    formulas={"consumed": "={actual_ytd}+{open_commitment}",
                              "available": "={budget_fy}-{consumed}",
                              "consumption_pct": "=IF({budget_fy}=0,\"\",{consumed}/{budget_fy})"},
                    widths={"name": 32, "function": 26})
    ws2 = wb.create_sheet("Pending requests")
    _title(ws2, "Expense requests awaiting approval",
           "Approval SLA 10 days. Budget check compares each request to what is left on its cost centre / account.")
    pl = p.pipeline.copy()
    pl["overdue_approval"] = pl["overdue_approval"].map({True: "Yes", False: ""})
    end2, ncol = _table(ws2, pl, 4, _money(["amount_requested", "available_line"]),
                        widths={"description": 36, "vendor": 26, "budget_check": 24})
    bc = get_column_letter(list(pl.columns).index("budget_check") + 1)
    _cf(ws2, 5, get_column_letter(ncol), end2, FormulaRule(formula=[f'${bc}5="Exceeds remaining budget"'], fill=RED))


def _checks(wb, p: Pack):
    ws = wb.create_sheet("Data checks")
    _title(ws, "Data-quality and internal-control checks", "Resolve High items before the pack is sent.")
    _table(ws, p.checks, 4, _money(["amount"]), widths={"detail": 60, "reference": 26, "check": 30})


def write_pack(pack: Pack, path: str | Path | None = None, mat: Materiality | None = None) -> bytes:
    mat = mat or Materiality()
    wb = Workbook()
    _summary(wb, pack, mat)
    _variance(wb, pack)
    _accruals(wb, pack)
    _journal(wb, pack)
    _commitments(wb, pack)
    _checks(wb, pack)
    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)
    return data
