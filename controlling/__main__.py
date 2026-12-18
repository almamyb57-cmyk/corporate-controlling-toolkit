"""Command line: python -m controlling --period 2027-03"""
from __future__ import annotations

import argparse

from .data import load_dataset
from .report import build_pack, write_pack
from .variance import Materiality


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the month-end controlling pack.")
    ap.add_argument("--data", default="data/sample", help="folder with the input CSV files")
    ap.add_argument("--period", help="closing period YYYY-MM (default: last period in actuals)")
    ap.add_argument("--out", default="reports", help="output folder")
    ap.add_argument("--abs", type=float, default=25_000, help="materiality threshold in EUR")
    ap.add_argument("--pct", type=float, default=0.10, help="materiality threshold in %% (0.10 = 10%%)")
    args = ap.parse_args()

    ds = load_dataset(args.data)
    period = args.period or ds.periods[-1]
    mat = Materiality(abs_threshold=args.abs, pct_threshold=args.pct)
    pack = build_pack(ds, period, mat)
    path = f"{args.out}/controlling_pack_{period}.xlsx"
    write_pack(pack, path, mat)

    v = pack.variance
    print(f"Controlling pack {period} -> {path}")
    print(f"  YTD actual      EUR {v.actual_ytd.sum():>14,.0f}")
    print(f"  YTD budget      EUR {v.budget_ytd.sum():>14,.0f}")
    print(f"  FY landing      EUR {v.landing_fy.sum():>14,.0f}  (budget {v.budget_fy.sum():,.0f})")
    print(f"  Accruals        EUR {pack.accruals.accrual_amount.sum():>14,.0f}  ({len(pack.accruals)} lines)")
    print(f"  Lines to explain    {int(v.flag.sum()):>14}")
    print(f"  Data issues         {len(pack.checks):>14}")


if __name__ == "__main__":
    main()
