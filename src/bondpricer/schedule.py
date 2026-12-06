"""Coupon schedule generation: backward from maturity (market standard), short front stub, EOM rule,
business-day adjustment. Mirrors QuantLib's Schedule(DateGeneration.Backward) so results can be
checked for exact parity."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Tuple

from .dates import BusinessDayConvention as BDC, Calendar, add_months, end_of_month, is_end_of_month

FREQ_TO_MONTHS = {1: 12, 2: 6, 4: 3, 12: 1}


@dataclass(frozen=True)
class AccrualPeriod:
    start: date
    end: date
    ref_start: date   # notional regular period, used by ACT/ACT ICMA for stubs
    ref_end: date
    regular: bool


def _advance_months(calendar: Calendar, d: date, months: int, bdc: BDC, eom: bool) -> date:
    """Shift by whole months; with the EOM rule a month-end date stays on month end."""
    shifted = add_months(d, months)
    if eom:
        if bdc is BDC.UNADJUSTED and is_end_of_month(d):
            return end_of_month(shifted)
        if calendar.is_end_of_month(d):
            return calendar.end_of_month(shifted)
    return calendar.adjust(shifted, bdc)


def generate_schedule(issue: date, maturity: date, frequency: int, calendar: Calendar,
                      bdc: BDC, eom: bool) -> Tuple[AccrualPeriod, ...]:
    if maturity <= issue:
        raise ValueError("maturity must be after issue date")
    if frequency not in FREQ_TO_MONTHS:
        raise ValueError(f"frequency must be one of {sorted(FREQ_TO_MONTHS)}")
    step = FREQ_TO_MONTHS[frequency]

    # 1. unadjusted dates, generated backward; each date is computed from maturity directly
    #    (maturity - k*step) so month-end clamping never drifts.
    eom_seed = eom and is_end_of_month(maturity)
    dates = [maturity]
    regular = []
    k = 1
    while True:
        cand = add_months(maturity, -k * step)
        if eom_seed:
            cand = end_of_month(cand)
        if cand < issue:
            break
        if calendar.adjust(dates[-1], bdc) != calendar.adjust(cand, bdc):
            dates.append(cand)
            regular.append(True)
        k += 1
    if calendar.adjust(dates[-1], bdc) != calendar.adjust(issue, bdc):
        dates.append(issue)          # short front stub
        regular.append(False)
    if len(dates) < 2:
        raise ValueError("degenerate schedule: issue and maturity adjust to the same date")
    dates.reverse()
    regular.reverse()

    # 2. business-day adjustment
    n = len(dates)
    adj = list(dates)
    if bdc is not BDC.UNADJUSTED:
        adj[0] = calendar.adjust(adj[0], bdc)
    adj[-1] = calendar.adjust(adj[-1], bdc)
    if eom and calendar.is_end_of_month(maturity):
        for i in range(1, n - 1):
            adj[i] = end_of_month(adj[i]) if bdc is BDC.UNADJUSTED else calendar.end_of_month(adj[i])
    else:
        for i in range(1, n - 1):
            adj[i] = calendar.adjust(adj[i], bdc)

    # 3. safety: adjustment must not create zero-length or inverted periods
    if len(adj) >= 2 and adj[-2] >= adj[-1]:
        if len(regular) >= 2:
            regular[-2] = adj[-2] == adj[-1]
        adj[-2] = adj[-1]
        adj.pop()
        regular.pop()
    if len(adj) >= 2 and adj[1] <= adj[0]:
        if len(regular) >= 2:
            regular[1] = adj[1] == adj[0]
        adj[1] = adj[0]
        adj.pop(0)
        regular.pop(0)
    if len(adj) < 2:
        raise ValueError("degenerate schedule after business-day adjustment")

    # 4. accrual periods with ICMA reference periods
    periods = []
    last = len(adj) - 2
    for i in range(len(adj) - 1):
        s, e = adj[i], adj[i + 1]
        if i == 0 and not regular[0]:
            rs, re = _advance_months(calendar, e, -step, bdc, eom), e
        elif i == last and i != 0 and not regular[i]:
            rs, re = s, calendar.adjust(add_months(s, step), bdc)
        else:
            rs, re = s, e
        periods.append(AccrualPeriod(s, e, rs, re, regular[i]))
    return tuple(periods)
