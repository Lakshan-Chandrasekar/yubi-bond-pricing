"""Day-count conventions.

Day counts are computed with integers first; the only floating-point step is the final division.
ACT/ACT ICMA needs the coupon reference period and follows the ICMA Rule 251 algorithm
(same as QuantLib's ActualActual ISMA), including short and long stub periods.
"""
from __future__ import annotations

import calendar as _cal
import math
from datetime import date
from enum import Enum
from typing import Optional

from .dates import add_months


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360 = "30/360"          # 30/360 US bond basis
    THIRTY_E_360 = "30E/360"       # Eurobond basis
    ACT_ACT_ICMA = "ACT/ACT-ICMA"
    ACT_ACT_ISDA = "ACT/ACT-ISDA"

    @classmethod
    def parse(cls, value) -> "DayCount":
        if isinstance(value, cls):
            return value
        key = str(value).strip().upper().replace(" ", "").replace("_", "")
        aliases = {
            "ACT/360": "ACT/360", "ACT360": "ACT/360", "A360": "ACT/360",
            "ACT/365F": "ACT/365F", "ACT/365": "ACT/365F", "ACT365F": "ACT/365F", "A365F": "ACT/365F",
            "30/360": "30/360", "30/360US": "30/360", "30U/360": "30/360", "BONDBASIS": "30/360",
            "30E/360": "30E/360", "EUROBOND": "30E/360",
            "ACT/ACT": "ACT/ACT-ICMA", "ACT/ACT-ICMA": "ACT/ACT-ICMA", "ACT/ACTICMA": "ACT/ACT-ICMA",
            "ICMA": "ACT/ACT-ICMA", "ISMA": "ACT/ACT-ICMA",
            "ACT/ACT-ISDA": "ACT/ACT-ISDA", "ACT/ACTISDA": "ACT/ACT-ISDA", "ISDA": "ACT/ACT-ISDA",
        }
        if key not in aliases:
            raise ValueError(f"unsupported day count: {value!r}")
        return cls(aliases[key])


def thirty_360_days(d1: date, d2: date) -> int:
    dd1, dd2 = d1.day, d2.day
    if dd1 == 31:
        dd1 = 30
    if dd2 == 31 and dd1 >= 30:
        dd2 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def thirty_e_360_days(d1: date, d2: date) -> int:
    dd1, dd2 = min(d1.day, 30), min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def _act_act_isda(d1: date, d2: date) -> float:
    if d1 == d2:
        return 0.0
    if d1 > d2:
        return -_act_act_isda(d2, d1)
    y1, y2 = d1.year, d2.year
    dib1 = 366.0 if _cal.isleap(y1) else 365.0
    dib2 = 366.0 if _cal.isleap(y2) else 365.0
    total = float(y2 - y1 - 1)
    total += (date(y1 + 1, 1, 1) - d1).days / dib1
    total += (d2 - date(y2, 1, 1)).days / dib2
    return total


def _act_act_icma(d1: date, d2: date, ref_start: Optional[date], ref_end: Optional[date]) -> float:
    if d1 == d2:
        return 0.0
    if d1 > d2:
        return -_act_act_icma(d2, d1, ref_start, ref_end)
    rs = ref_start if ref_start is not None else d1
    re = ref_end if ref_end is not None else d2
    if not (re > rs and re > d1):
        raise ValueError(f"invalid ICMA reference period {rs}..{re} for {d1}..{d2}")
    # Nominal period length in months. Round half away from zero (Python's round() is banker's rounding).
    months = int(math.floor(12.0 * (re - rs).days / 365.0 + 0.5))
    if months == 0:
        rs, re, months = d1, add_months(d1, 12), 12
    period = months / 12.0
    if d2 <= re:
        if d1 >= rs:
            return period * (d2 - d1).days / (re - rs).days
        prev_ref = add_months(rs, -months)
        if d2 > rs:
            return _act_act_icma(d1, rs, prev_ref, rs) + _act_act_icma(rs, d2, rs, re)
        return _act_act_icma(d1, d2, prev_ref, rs)
    # long final period: d1 inside the reference period, d2 beyond it
    if rs > d1:
        raise ValueError("invalid dates: d1 < refStart < refEnd < d2")
    total = _act_act_icma(d1, re, rs, re)
    i = 0
    while True:
        new_rs = add_months(re, months * i)
        new_re = add_months(re, months * (i + 1))
        if d2 < new_re:
            break
        total += period
        i += 1
    return total + _act_act_icma(new_rs, d2, new_rs, new_re)


def year_fraction(dc: DayCount, d1: date, d2: date,
                  ref_start: Optional[date] = None, ref_end: Optional[date] = None) -> float:
    if dc is DayCount.ACT_360:
        return (d2 - d1).days / 360.0
    if dc is DayCount.ACT_365F:
        return (d2 - d1).days / 365.0
    if dc is DayCount.THIRTY_360:
        return thirty_360_days(d1, d2) / 360.0
    if dc is DayCount.THIRTY_E_360:
        return thirty_e_360_days(d1, d2) / 360.0
    if dc is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(d1, d2)
    if dc is DayCount.ACT_ACT_ICMA:
        return _act_act_icma(d1, d2, ref_start, ref_end)
    raise ValueError(f"unsupported day count {dc}")
