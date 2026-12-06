"""Price a CSV of bond term sheets + quotes. Bad rows are reported, never silently priced.

Input columns: bond_id, issue_date, maturity_date, coupon_rate, frequency, day_count, bdc, end_of_month,
               calendar, settlement_date, quote_type (YIELD | CLEAN), quote
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import date

from .bond import Bond
from .pricing import price_from_clean, price_from_yield

OUT_FIELDS = ["bond_id", "settlement_date", "ytm", "clean_price", "dirty_price", "accrued",
              "macaulay_duration", "modified_duration", "convexity", "dv01", "yield_elasticity", "error"]


def _bool(s: str) -> bool:
    return str(s).strip().lower() in ("1", "true", "yes", "y")


def price_row(row: dict) -> dict:
    bond = Bond(
        bond_id=row["bond_id"],
        issue_date=date.fromisoformat(row["issue_date"]),
        maturity_date=date.fromisoformat(row["maturity_date"]),
        coupon_rate=float(row["coupon_rate"]),
        frequency=int(row["frequency"]),
        day_count=row["day_count"],
        bdc=row.get("bdc") or "UNADJUSTED",
        end_of_month=_bool(row.get("end_of_month", "false")),
        calendar=row.get("calendar") or "WEEKENDS",
    )
    settle = date.fromisoformat(row["settlement_date"])
    kind = row["quote_type"].strip().upper()
    quote = float(row["quote"])
    if kind == "YIELD":
        res = price_from_yield(bond, settle, quote)
    elif kind == "CLEAN":
        res = price_from_clean(bond, settle, quote)
    else:
        raise ValueError(f"quote_type must be YIELD or CLEAN, got {kind!r}")
    return {"bond_id": bond.bond_id, "settlement_date": settle.isoformat(), **res.as_dict(), "error": ""}


def run(input_path: str, output_path: str) -> int:
    t0 = time.perf_counter()
    rows_out, n_err = [], 0
    with open(input_path, newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                rows_out.append(price_row(row))
            except (ValueError, TypeError, KeyError) as exc:
                n_err += 1
                rows_out.append({"bond_id": row.get("bond_id", "?"),
                                 "settlement_date": row.get("settlement_date", ""), "error": str(exc)})
    with open(output_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        w.writeheader()
        for r in rows_out:
            w.writerow({k: (f"{v:.10f}" if isinstance(v, float) else v) for k, v in r.items()})
    elapsed = time.perf_counter() - t0

    print(f"{'bond_id':<22}{'ytm %':>9}{'clean':>11}{'dirty':>11}{'accrued':>9}{'modDur':>8}{'conv':>9}{'dv01':>8}")
    for r in rows_out:
        if r.get("error"):
            print(f"{r['bond_id']:<22}  REJECTED: {r['error']}")
        else:
            print(f"{r['bond_id']:<22}{100 * r['ytm']:>9.4f}{r['clean_price']:>11.5f}{r['dirty_price']:>11.5f}"
                  f"{r['accrued']:>9.5f}{r['modified_duration']:>8.3f}{r['convexity']:>9.2f}{r['dv01']:>8.4f}")
    print(f"\npriced {len(rows_out) - n_err} bonds, rejected {n_err}, in {elapsed * 1e3:.1f} ms -> {output_path}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Price fixed-rate bonds from a CSV")
    ap.add_argument("--input", default="data/sample_bonds.csv")
    ap.add_argument("--output", default="output/priced_bonds.csv")
    a = ap.parse_args(argv)
    import os
    os.makedirs(os.path.dirname(a.output) or ".", exist_ok=True)
    return run(a.input, a.output)


if __name__ == "__main__":
    sys.exit(main())
