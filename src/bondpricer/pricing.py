"""Scalar pricing engine: cash flows, accrued interest, price <-> yield, and risk measures.

Yield convention: compounded at the coupon frequency f, with discount times measured in the bond's own
day count, stepwise from coupon to coupon (ICMA / QuantLib convention). For ACT/ACT ICMA and 30/360 this is
the textbook street formula  P = sum CF_i / (1 + y/f)^(DSC/E + i - 1).
All prices are per 100 face.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache
from typing import Tuple

import numpy as np

from .bond import Bond
from .daycount import year_fraction


class ConvergenceError(RuntimeError):
    pass


@dataclass(frozen=True)
class Coupon:
    pay_date: date
    accrual_start: date
    accrual_end: date
    ref_start: date
    ref_end: date
    amount: float  # per 100 face


@lru_cache(maxsize=200_000)
def coupons(bond: Bond) -> Tuple[Coupon, ...]:
    """Coupon cash flows for the life of the bond (cached: a term sheet never changes)."""
    out = []
    for p in bond.schedule():
        yf = year_fraction(bond.day_count, p.start, p.end, p.ref_start, p.ref_end)
        out.append(Coupon(p.end, p.start, p.end, p.ref_start, p.ref_end, 100.0 * bond.coupon_rate * yf))
    return tuple(out)


@dataclass(frozen=True)
class CashFlowView:
    """Everything needed to price one bond on one settlement date: future amounts and their times."""
    amounts: np.ndarray   # per 100 face, includes redemption
    times: np.ndarray     # years from settlement, non-decreasing, all > 0
    frequency: int
    accrued: float


def prepare(bond: Bond, settlement: date) -> CashFlowView:
    cps = coupons(bond)
    if settlement < bond.issue_date:
        raise ValueError(f"{bond.bond_id}: settlement {settlement} is before issue {bond.issue_date}")
    if settlement >= cps[-1].pay_date:
        raise ValueError(f"{bond.bond_id}: settlement {settlement} is on/after final payment {cps[-1].pay_date}")
    dc = bond.day_count
    amounts, times = [], []
    t = 0.0
    last = settlement
    accrued = 0.0
    first = True
    for c in cps:
        if c.pay_date <= settlement:       # flows on the settlement date belong to the seller
            continue
        if first:
            if settlement > c.accrual_start:
                accrued = 100.0 * bond.coupon_rate * year_fraction(
                    dc, c.accrual_start, min(settlement, c.accrual_end), c.ref_start, c.ref_end)
            first = False
        if last != c.accrual_start:
            dt = (year_fraction(dc, c.accrual_start, c.pay_date, c.ref_start, c.ref_end)
                  - year_fraction(dc, c.accrual_start, last, c.ref_start, c.ref_end))
        else:
            dt = year_fraction(dc, last, c.pay_date, c.ref_start, c.ref_end)
        t += dt
        amounts.append(c.amount)
        times.append(t)
        last = c.pay_date
    amounts.append(bond.redemption)
    times.append(t)
    return CashFlowView(np.asarray(amounts, dtype=np.float64), np.asarray(times, dtype=np.float64),
                        bond.frequency, accrued)


def _check_yield(y: float, f: int) -> None:
    if not math.isfinite(y) or y <= -f:
        raise ValueError(f"yield {y} outside the valid domain (> {-f})")


def _price_d1(v: CashFlowView, y: float):
    f = v.frequency
    base = 1.0 + y / f
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        df = base ** (-f * v.times)
        p = float(np.dot(v.amounts, df))
        d1 = -float(np.dot(v.amounts * v.times, df)) / base
    return p, d1


def dirty_price_from_yield(v: CashFlowView, y: float) -> float:
    _check_yield(y, v.frequency)
    return _price_d1(v, y)[0]


def solve_yield(v: CashFlowView, dirty_target: float, tol: float = 1e-12, max_iter: int = 200) -> float:
    """Safeguarded Newton: Newton steps while they stay inside a bracket that always contains the root,
    bisection otherwise. Price is strictly decreasing in yield (all cash flows positive), so the root is unique."""
    if not math.isfinite(dirty_target) or dirty_target <= 0.0:
        raise ValueError(f"dirty price must be positive and finite, got {dirty_target}")
    if v.times[-1] <= 0.0:
        # e.g. 30/360 from the 30th to the 31st counts zero days: price does not depend on yield
        raise ValueError("yield is undefined: zero discounting time to every remaining cash flow")
    f = v.frequency
    lo, hi = -0.9, 1.0
    for _ in range(200):
        if _price_d1(v, lo)[0] >= dirty_target:
            break
        lo = (lo - f) / 2.0                 # walk towards the -f singularity
    else:
        raise ConvergenceError("could not bracket yield from below")
    for _ in range(200):
        if _price_d1(v, hi)[0] <= dirty_target:
            break
        hi = hi * 2.0 + 1.0
    else:
        raise ConvergenceError("could not bracket yield from above")
    y = min(max(0.05, lo), hi)
    for _ in range(max_iter):
        p, d1 = _price_d1(v, y)
        r = p - dirty_target
        if abs(r) <= tol * dirty_target:
            return y
        if r > 0.0:
            lo = y
        else:
            hi = y
        if hi - lo <= 1e-15 * max(1.0, abs(y)):
            return y
        y_new = y - r / d1 if d1 != 0.0 else math.nan
        y = y_new if (math.isfinite(y_new) and lo < y_new < hi) else 0.5 * (lo + hi)
    raise ConvergenceError(f"yield solver did not converge in {max_iter} iterations")


@dataclass(frozen=True)
class PricingResult:
    ytm: float
    clean_price: float
    dirty_price: float
    accrued: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float                 # price change per 100 face for a 1bp fall in yield
    yield_elasticity: float     # (dP/P) / (dy/y): % price change per 1% relative change in yield

    def as_dict(self):
        return asdict(self)


def analytics(v: CashFlowView, y: float) -> PricingResult:
    _check_yield(y, v.frequency)
    f = v.frequency
    base = 1.0 + y / f
    df = base ** (-f * v.times)
    at = v.amounts * v.times
    p = float(np.dot(v.amounts, df))
    d1 = -float(np.dot(at, df)) / base
    d2 = float(np.dot(at * (f * v.times + 1.0), df)) / (f * base * base)
    mod = -d1 / p
    return PricingResult(
        ytm=y, clean_price=p - v.accrued, dirty_price=p, accrued=v.accrued,
        macaulay_duration=mod * base, modified_duration=mod, convexity=d2 / p,
        dv01=-d1 * 1e-4, yield_elasticity=d1 * y / p,
    )


# ---------- public convenience API ----------

def price_from_yield(bond: Bond, settlement: date, ytm: float) -> PricingResult:
    return analytics(prepare(bond, settlement), float(ytm))


def _check_clean(clean_price: float) -> float:
    c = float(clean_price)
    if not math.isfinite(c) or c <= 0.0:
        raise ValueError(f"clean price must be positive and finite, got {clean_price}")
    return c


def yield_from_clean_price(bond: Bond, settlement: date, clean_price: float) -> float:
    v = prepare(bond, settlement)
    return solve_yield(v, _check_clean(clean_price) + v.accrued)


def price_from_clean(bond: Bond, settlement: date, clean_price: float) -> PricingResult:
    v = prepare(bond, settlement)
    return analytics(v, solve_yield(v, _check_clean(clean_price) + v.accrued))


def accrued_interest(bond: Bond, settlement: date) -> float:
    return prepare(bond, settlement).accrued
