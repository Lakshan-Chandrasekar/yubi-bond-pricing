"""Throughput / latency benchmark on randomly generated (out-of-sample) term sheets.

Usage: python benchmarks/bench.py [--n 50000] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bondpricer import Bond, BondBatch, coupons, prepare  # noqa: E402
from bondpricer.pricing import analytics, solve_yield  # noqa: E402

DCS = ["ACT/360", "ACT/365F", "30/360", "30E/360", "ACT/ACT-ICMA", "ACT/ACT-ISDA"]
BDCS = ["UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING"]


def random_book(n: int, seed: int):
    rng = np.random.default_rng(seed)
    settle = date(2026, 12, 8)
    bonds, settles = [], []
    while len(bonds) < n:
        issue = settle - timedelta(days=int(rng.integers(0, 3650)))
        maturity = settle + timedelta(days=int(rng.integers(30, 365 * 30)))
        b = Bond(f"R{len(bonds)}", issue, maturity, float(rng.choice([0.0, 0.03, 0.055, 0.0718, 0.09, 0.12])),
                 int(rng.choice([1, 2, 4, 12])), str(rng.choice(DCS)), str(rng.choice(BDCS)),
                 bool(rng.integers(0, 2)), "WEEKENDS")
        if coupons(b)[-1].pay_date > settle and prepare(b, settle).times[-1] > 0:
            bonds.append(b)
            settles.append(settle)
    ylds = rng.uniform(0.0, 0.15, n)
    return bonds, settles, ylds


def pct(xs, q):
    return float(np.percentile(np.asarray(xs) * 1e6, q))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20_000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--latency-samples", type=int, default=5_000)
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    bonds, settles, ylds = random_book(a.n, a.seed)
    t_build = time.perf_counter() - t0

    # scalar latency: price-from-yield and yield-from-price on pre-built cash-flow views
    views = [prepare(b, s) for b, s in zip(bonds[:a.latency_samples], settles[:a.latency_samples])]
    lat_px, lat_y = [], []
    for v, y in zip(views, ylds):
        t = time.perf_counter(); r = analytics(v, float(y)); lat_px.append(time.perf_counter() - t)
        t = time.perf_counter(); solve_yield(v, r.dirty_price); lat_y.append(time.perf_counter() - t)

    t0 = time.perf_counter()
    batch = BondBatch(bonds, settles)
    t_pack = time.perf_counter() - t0
    batch.analytics(ylds)                                   # warm-up
    t0 = time.perf_counter()
    out = batch.analytics(ylds)
    t_px = time.perf_counter() - t0
    t0 = time.perf_counter()
    solved = batch.yields_from_clean(out["clean_price"])
    t_y = time.perf_counter() - t0
    max_err = float(np.max(np.abs(solved - ylds)))

    res = {
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "machine": platform.machine(), "cpu_count": os.cpu_count()},
        "n_bonds": a.n, "seed": a.seed,
        "schedule_and_cashflow_build_per_sec": round(a.n / t_build),
        "scalar_price_and_risk_latency_us": {"p50": round(pct(lat_px, 50), 2), "p99": round(pct(lat_px, 99), 2)},
        "scalar_yield_solve_latency_us": {"p50": round(pct(lat_y, 50), 2), "p99": round(pct(lat_y, 99), 2)},
        "batch_pack_seconds": round(t_pack, 3),
        "batch_price_and_risk_bonds_per_sec": round(a.n / t_px),
        "batch_yield_solve_bonds_per_sec": round(a.n / t_y),
        "batch_round_trip_max_abs_yield_error": max_err,
    }
    print(json.dumps(res, indent=2))
    os.makedirs("output", exist_ok=True)
    with open("output/benchmark.json", "w") as fh:
        json.dump(res, fh, indent=2)
    assert max_err < 1e-9, "round-trip yield error above tolerance"
    return 0


if __name__ == "__main__":
    sys.exit(main())
