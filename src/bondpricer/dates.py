"""Date arithmetic for schedule generation: month shifting, end-of-month rules, business-day rolling."""
from __future__ import annotations

import calendar as _cal
from datetime import date, timedelta
from enum import Enum

_ONE_DAY = timedelta(days=1)


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"

    @classmethod
    def parse(cls, value) -> "BusinessDayConvention":
        if isinstance(value, cls):
            return value
        key = str(value).strip().upper().replace(" ", "_").replace("-", "_")
        aliases = {"NONE": "UNADJUSTED", "F": "FOLLOWING", "MF": "MODIFIED_FOLLOWING",
                   "MODFOLLOWING": "MODIFIED_FOLLOWING", "P": "PRECEDING"}
        return cls(aliases.get(key, key))


def days_in_month(year: int, month: int) -> int:
    return _cal.monthrange(year, month)[1]


def is_end_of_month(d: date) -> bool:
    return d.day == days_in_month(d.year, d.month)


def end_of_month(d: date) -> date:
    return d.replace(day=days_in_month(d.year, d.month))


def add_months(d: date, months: int) -> date:
    """Shift by whole months, clamping to the target month length (31 Aug - 6M = 28/29 Feb)."""
    idx = d.year * 12 + (d.month - 1) + months
    year, month0 = divmod(idx, 12)
    month = month0 + 1
    return date(year, month, min(d.day, days_in_month(year, month)))


class Calendar:
    """Business-day calendar: optional Sat/Sun weekends plus an explicit holiday set."""

    __slots__ = ("weekends", "holidays")

    def __init__(self, weekends: bool = True, holidays=()):
        self.weekends = bool(weekends)
        self.holidays = frozenset(holidays)

    def is_business_day(self, d: date) -> bool:
        if self.weekends and d.weekday() >= 5:
            return False
        return d not in self.holidays

    def _roll(self, d: date, step: timedelta) -> date:
        x = d
        for _ in range(370):
            if self.is_business_day(x):
                return x
            x += step
        raise ValueError(f"no business day within a year of {d}")

    def adjust(self, d: date, bdc: BusinessDayConvention) -> date:
        if bdc is BusinessDayConvention.UNADJUSTED:
            return d
        if bdc is BusinessDayConvention.PRECEDING:
            return self._roll(d, -_ONE_DAY)
        x = self._roll(d, _ONE_DAY)
        if bdc is BusinessDayConvention.MODIFIED_FOLLOWING and x.month != d.month:
            return self._roll(d, -_ONE_DAY)
        return x

    def is_end_of_month(self, d: date) -> bool:
        """True when d is on/after the last business day of its month."""
        return d.month != self.adjust(d + _ONE_DAY, BusinessDayConvention.FOLLOWING).month

    def end_of_month(self, d: date) -> date:
        """Last business day of d's month."""
        return self._roll(end_of_month(d), -_ONE_DAY)
