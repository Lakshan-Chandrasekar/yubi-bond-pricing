"""Immutable term sheet. Validation happens once, at construction, so the pricing hot path never re-checks."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Tuple

from .dates import BusinessDayConvention, Calendar
from .daycount import DayCount
from .schedule import FREQ_TO_MONTHS, AccrualPeriod, generate_schedule


@dataclass(frozen=True)
class Bond:
    bond_id: str
    issue_date: date
    maturity_date: date
    coupon_rate: float                      # annual, decimal: 0.0718 = 7.18%
    frequency: int = 2                      # coupons per year: 1, 2, 4, 12
    day_count: DayCount = DayCount.THIRTY_360
    bdc: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    end_of_month: bool = False
    calendar: str = "WEEKENDS"              # WEEKENDS (Sat/Sun + holidays) or NULL (every day is a business day)
    holidays: Tuple[date, ...] = ()
    redemption: float = 100.0               # per 100 face

    def __post_init__(self):
        set_ = object.__setattr__
        set_(self, "day_count", DayCount.parse(self.day_count))
        set_(self, "bdc", BusinessDayConvention.parse(self.bdc))
        cal = str(self.calendar).strip().upper()
        if cal not in ("WEEKENDS", "NULL"):
            raise ValueError("calendar must be WEEKENDS or NULL")
        set_(self, "calendar", cal)
        set_(self, "holidays", tuple(sorted(set(self.holidays))))
        if not isinstance(self.issue_date, date) or not isinstance(self.maturity_date, date):
            raise TypeError("issue_date and maturity_date must be datetime.date")
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity_date must be after issue_date")
        freq = int(self.frequency)
        if freq != self.frequency or freq not in FREQ_TO_MONTHS:
            raise ValueError(f"frequency must be one of {sorted(FREQ_TO_MONTHS)}")
        set_(self, "frequency", freq)
        rate = float(self.coupon_rate)
        if not math.isfinite(rate) or rate < 0.0 or rate > 1.0:
            raise ValueError("coupon_rate must be a decimal in [0, 1], e.g. 0.0718 for 7.18%")
        set_(self, "coupon_rate", rate)
        red = float(self.redemption)
        if not math.isfinite(red) or red <= 0.0:
            raise ValueError("redemption must be positive")
        set_(self, "redemption", red)

    def calendar_impl(self) -> Calendar:
        return Calendar(weekends=self.calendar == "WEEKENDS", holidays=self.holidays)

    def schedule(self) -> Tuple[AccrualPeriod, ...]:
        return generate_schedule(self.issue_date, self.maturity_date, self.frequency,
                                 self.calendar_impl(), self.bdc, self.end_of_month)
