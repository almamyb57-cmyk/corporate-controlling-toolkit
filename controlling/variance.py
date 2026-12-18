"""Budget vs actual vs forecast, with materiality thresholds and drivers.

Actual cost on an accrual basis:
    month cost = invoices posted in the month + accrual(end of month) - accrual(end of previous month)
    YTD cost   = invoices posted year-to-date + accrual(end of month) - accrual(end of prior year)

Sign convention: these are costs, so variance = actual - budget and a positive
variance is UNFAVOURABLE (overspend).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .accruals import accrual_balance
from .data import Dataset, fy_periods, previous_period

KEYS = ["cost_center", "gl_account"]


@dataclass
class Materiality:
    abs_threshold: float = 25_000      # EUR, YTD
    pct_threshold: float = 0.10        # 10 %
    hard_threshold: float = 100_000    # always explained above this amount


def _sum(df: pd.DataFrame, periods: list[str], name: str) -> pd.DataFrame:
    sel = df[df["period"].isin(periods)]
    return sel.groupby(KEYS, as_index=False)["amount"].sum().rename(columns={"amount": name})


def _acc(ds: Dataset, period: str, name: str) -> pd.DataFrame:
    return accrual_balance(ds, period).rename(columns={"amount": name})


def accrual_basis_actuals(ds: Dataset, period: str) -> pd.DataFrame:
    ytd = fy_periods(period)
    prior_year_end = str(pd.Period(ytd[0], "M") - 1)
    parts = [
        _sum(ds.actuals, [period], "inv_month"),
        _sum(ds.actuals, ytd, "inv_ytd"),
        _acc(ds, period, "acc_end"),
        _acc(ds, previous_period(period), "acc_prev"),
        _acc(ds, prior_year_end, "acc_open"),
    ]
    out = parts[0]
    for p in parts[1:]:
        out = out.merge(p, on=KEYS, how="outer")
    out = out.fillna(0.0)
    out["actual_month"] = out["inv_month"] + out["acc_end"] - out["acc_prev"]
    out["actual_ytd"] = out["inv_ytd"] + out["acc_end"] - out["acc_open"]
    return out[KEYS + ["actual_month", "actual_ytd", "acc_end"]]


def _pct(var: pd.Series, base: pd.Series) -> pd.Series:
    return pd.Series(np.where(base.abs() > 0.5, var / base.abs(), np.nan), index=var.index)


def variance_table(ds: Dataset, period: str, mat: Materiality | None = None) -> pd.DataFrame:
    mat = mat or Materiality()
    ytd = fy_periods(period)
    fy = [str(pd.Period(f"{ytd[0][:4]}-{m:02d}", "M")) for m in range(1, 13)]
    t = accrual_basis_actuals(ds, period)
    for frame in [_sum(ds.budget, [period], "budget_month"), _sum(ds.budget, ytd, "budget_ytd"),
                  _sum(ds.forecast, ytd, "forecast_ytd"), _sum(ds.budget, fy, "budget_fy"),
                  _sum(ds.forecast, fy, "forecast_fy")]:
        t = t.merge(frame, on=KEYS, how="outer")
    t = t.fillna(0.0)

    t["var_month"] = t["actual_month"] - t["budget_month"]
    t["var_ytd"] = t["actual_ytd"] - t["budget_ytd"]
    t["var_ytd_pct"] = _pct(t["var_ytd"], t["budget_ytd"])
    t["var_vs_forecast_ytd"] = t["actual_ytd"] - t["forecast_ytd"]

    # Full-year landing: YTD actual + forecast for the remaining months
    rest = [p for p in fy if p not in ytd]
    t = t.merge(_sum(ds.forecast, rest, "forecast_rest"), on=KEYS, how="left").fillna({"forecast_rest": 0.0})
    t["landing_fy"] = t["actual_ytd"] + t["forecast_rest"]
    t["landing_vs_budget"] = t["landing_fy"] - t["budget_fy"]

    big = t["var_ytd"].abs() >= mat.hard_threshold
    material = (t["var_ytd"].abs() >= mat.abs_threshold) & (t["var_ytd_pct"].abs().fillna(np.inf) >= mat.pct_threshold)
    t["flag"] = big | material
    t["direction"] = np.where(t["var_ytd"] > 0, "Unfavourable", "Favourable")

    # Timing vs permanent: if the full-year landing is back in line with budget,
    # the YTD gap is a phasing (timing) difference.
    in_line = t["landing_vs_budget"].abs() < np.maximum(mat.abs_threshold, 0.25 * t["var_ytd"].abs())
    t["nature"] = np.where(~t["flag"], "", np.where(in_line, "Timing", "Permanent"))

    t = (t.merge(ds.cost_centers, on="cost_center", how="left")
          .merge(ds.gl_accounts[["gl_account", "description", "cost_nature"]], on="gl_account", how="left"))
    t[["name", "function"]] = t[["name", "function"]].fillna("Unmapped")
    t[["description", "cost_nature"]] = t[["description", "cost_nature"]].fillna("Unmapped")
    t["driver"] = [_driver(ds, r.cost_center, r.gl_account, ytd, r.acc_end) if r.flag else ""
                   for r in t.itertuples()]
    cols = ["function", "cost_center", "name", "gl_account", "description", "cost_nature",
            "actual_month", "budget_month", "var_month", "actual_ytd", "budget_ytd", "var_ytd",
            "var_ytd_pct", "forecast_ytd", "var_vs_forecast_ytd", "budget_fy", "forecast_fy",
            "landing_fy", "landing_vs_budget", "flag", "direction", "nature", "driver"]
    return t[cols].sort_values(["function", "cost_center", "gl_account"]).reset_index(drop=True)


def _driver(ds: Dataset, cc: str, gl: str, ytd: list[str], accrual: float) -> str:
    """Short driver hint: largest postings behind the line, plus open accrual."""
    a = ds.actuals
    sel = a[(a.cost_center == cc) & (a.gl_account == gl) & a.period.isin(ytd)]
    top = sel.reindex(sel["amount"].abs().sort_values(ascending=False).index).head(2)
    parts = [f"{r.vendor} {r.amount / 1000:,.0f}k ({r.period})" for r in top.itertuples()]
    if accrual > 0:
        parts.append(f"open accrual {accrual / 1000:,.0f}k")
    return "; ".join(parts) if parts else "No postings YTD"


def summary_by(t: pd.DataFrame, by: str) -> pd.DataFrame:
    cols = ["actual_month", "budget_month", "actual_ytd", "budget_ytd", "forecast_ytd",
            "budget_fy", "landing_fy"]
    s = t.groupby(by, as_index=False)[cols].sum()
    s["var_ytd"] = s["actual_ytd"] - s["budget_ytd"]
    s["var_ytd_pct"] = _pct(s["var_ytd"], s["budget_ytd"])
    s["landing_vs_budget"] = s["landing_fy"] - s["budget_fy"]
    return s
