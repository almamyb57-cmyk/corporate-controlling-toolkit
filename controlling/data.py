"""Loading and validating the month-end input files."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DATE_COLS = {
    "actuals": ["posting_date"],
    "expense_requests": ["submitted_date", "approved_date", "received_date", "invoice_date"],
}
STR_COLS = {"cost_center": str, "gl_account": str, "period": str}


@dataclass
class Dataset:
    cost_centers: pd.DataFrame
    gl_accounts: pd.DataFrame
    budget: pd.DataFrame
    forecast: pd.DataFrame
    actuals: pd.DataFrame
    expense_requests: pd.DataFrame

    @property
    def periods(self) -> list[str]:
        """Closed periods available in the actuals, oldest first."""
        return sorted(self.actuals["period"].unique())


def _read(path: Path, name: str) -> pd.DataFrame:
    df = pd.read_csv(path / f"{name}.csv", dtype=STR_COLS)
    for col in DATE_COLS.get(name, []):
        df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def load_dataset(folder: str | Path) -> Dataset:
    folder = Path(folder)
    gl = _read(folder, "gl_accounts")
    gl["accrual_eligible"] = gl["accrual_eligible"].astype(str).str.lower().isin(["true", "1", "yes"])
    return Dataset(
        cost_centers=_read(folder, "cost_centers"),
        gl_accounts=gl,
        budget=_read(folder, "budget"),
        forecast=_read(folder, "forecast"),
        actuals=_read(folder, "actuals"),
        expense_requests=_read(folder, "expense_requests"),
    )


def period_end(period: str) -> pd.Timestamp:
    return pd.Period(period, "M").end_time.normalize()


def previous_period(period: str) -> str:
    return str(pd.Period(period, "M") - 1)


def fy_periods(period: str) -> list[str]:
    """Periods from January of the fiscal year up to `period` (calendar fiscal year)."""
    p = pd.Period(period, "M")
    return [str(pd.Period(f"{p.year}-{m:02d}", "M")) for m in range(1, p.month + 1)]
