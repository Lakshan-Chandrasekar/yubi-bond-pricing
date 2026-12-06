"""Unit and edge-case tests with hand-computed expected values."""
from datetime import date

import pytest

from bondpricer import (Bond, BondBatch, Calendar, ConvergenceError, DayCount, accrued_interest, coupons,
                        price_from_clean, price_from_yield, year_fraction, yield_from_clean_price)
from bondpricer.dates import BusinessDayConvention as BDC, add_months


# ---------- day counts ----------

def test_act_360_and_365f():
    assert year_fraction(DayCount.ACT_360, date(2024, 1, 1), date(2024, 7, 1)) == 182 / 360
    assert year_fraction(DayCount.ACT_365F, date(2024, 1, 1), date(2024, 7, 1)) == 182 / 365


def test_thirty_360_month_end_rules():
    us, eu = DayCount.THIRTY_360, DayCount.THIRTY_E_360
    assert year_fraction(us, date(2024, 1, 31), date(2024, 3, 31)) == 60 / 360     # both 31sts -> 30
    assert year_fraction(us, date(2024, 1, 15), date(2024, 3, 31)) == 76 / 360     # D2=31 kept when D1<30
    assert year_fraction(eu, date(2024, 1, 15), date(2024, 3, 31)) == 75 / 360     # Eurobond: D2=31 -> 30


def test_act_act_isda_splits_leap_year():
    yf = year_fraction(DayCount.ACT_ACT_ISDA, date(2023, 7, 1), date(2024, 7, 1))
    assert yf == pytest.approx(184 / 365 + 182 / 366, abs=1e-15)


def test_act_act_icma_full_and_half_period():
    dc = DayCount.ACT_ACT_ICMA
    s, e = date(2024, 2, 15), date(2024, 8, 15)
    assert year_fraction(dc, s, e, s, e) == 0.5
    mid = date(2024, 5, 16)
    assert year_fraction(dc, s, mid, s, e) == pytest.approx(0.5 * (mid - s).days / (e - s).days, abs=1e-16)


def test_day_count_aliases_and_rejection():
    assert DayCount.parse("act/act") is DayCount.ACT_ACT_ICMA
    assert DayCount.parse("30/360 US") is DayCount.THIRTY_360
    with pytest.raises(ValueError):
        DayCount.parse("BUS/252")


# ---------- dates / calendar ----------

def test_add_months_clamps_month_end():
    assert add_months(date(2024, 8, 31), -6) == date(2024, 2, 29)
    assert add_months(date(2023, 8, 31), -6) == date(2023, 2, 28)


def test_business_day_conventions():
    cal = Calendar()
    sat_month_end = date(2025, 5, 31)
    assert cal.adjust(sat_month_end, BDC.FOLLOWING) == date(2025, 6, 2)
    assert cal.adjust(sat_month_end, BDC.MODIFIED_FOLLOWING) == date(2025, 5, 30)   # would cross month
    assert cal.adjust(date(2025, 3, 15), BDC.MODIFIED_FOLLOWING) == date(2025, 3, 17)
    assert cal.adjust(date(2025, 3, 15), BDC.PRECEDING) == date(2025, 3, 14)
    hol = Calendar(holidays=[date(2025, 3, 17)])
    assert hol.adjust(date(2025, 3, 15), BDC.FOLLOWING) == date(2025, 3, 18)


# ---------- schedule ----------

def test_regular_semiannual_schedule():
    b = Bond("B", date(2024, 6, 15), date(2029, 6, 15), 0.05, 2, "30/360", calendar="NULL")
    periods = b.schedule()
    assert len(periods) == 10 and all(p.regular for p in periods)
    assert periods[0].start == date(2024, 6, 15) and periods[0].end == date(2024, 12, 15)


def test_short_front_stub_and_reference_period():
    b = Bond("B", date(2024, 3, 10), date(2029, 6, 15), 0.05, 2, "ACT/ACT-ICMA", calendar="NULL")
    first = b.schedule()[0]
    assert (first.start, first.end, first.regular) == (date(2024, 3, 10), date(2024, 6, 15), False)
    assert first.ref_start == date(2023, 12, 15)
    stub_coupon = coupons(b)[0].amount
    assert stub_coupon == pytest.approx(100 * 0.05 * 0.5 * 97 / 183, abs=1e-12)     # pro-rata ICMA stub


def test_end_of_month_rule():
    eom = Bond("B", date(2024, 4, 30), date(2029, 4, 30), 0.05, 2, "30/360", end_of_month=True, calendar="NULL")
    no = Bond("B", date(2024, 4, 30), date(2029, 4, 30), 0.05, 2, "30/360", end_of_month=False, calendar="NULL")
    assert eom.schedule()[0].end == date(2024, 10, 31)
    assert no.schedule()[0].end == date(2024, 10, 30)


# ---------- pricing ----------

def test_textbook_price_on_coupon_date():
    # 10y 5% semiannual at 6%: 2.5 * annuity(3%, 20) + 100 * 1.03^-20
    b = Bond("B", date(2020, 1, 15), date(2030, 1, 15), 0.05, 2, "30/360", calendar="NULL")
    expected = 2.5 * (1 - 1.03 ** -20) / 0.03 + 100 * 1.03 ** -20
    r = price_from_yield(b, date(2020, 1, 15), 0.06)
    assert r.dirty_price == pytest.approx(expected, abs=1e-10)
    assert r.accrued == 0.0
    assert r.clean_price == pytest.approx(92.56126, abs=1e-5)


@pytest.mark.parametrize("dc", ["30/360", "ACT/ACT-ICMA"])
def test_par_bond_prices_at_100_on_coupon_date(dc):
    b = Bond("B", date(2021, 3, 1), date(2031, 3, 1), 0.0718, 2, dc, calendar="NULL")
    assert price_from_yield(b, date(2023, 9, 1), 0.0718).clean_price == pytest.approx(100.0, abs=1e-10)


def test_accrued_30_360():
    b = Bond("B", date(2024, 1, 15), date(2034, 1, 15), 0.06, 2, "30/360", calendar="NULL")
    assert accrued_interest(b, date(2024, 3, 1)) == pytest.approx(100 * 0.06 * 46 / 360, abs=1e-12)


def test_settlement_on_coupon_date_excludes_that_coupon():
    b = Bond("B", date(2024, 1, 15), date(2026, 1, 15), 0.06, 2, "30/360", calendar="NULL")
    r = price_from_yield(b, date(2024, 7, 15), 0.0)
    assert r.accrued == 0.0
    assert r.dirty_price == pytest.approx(100 + 3 * 3.0, abs=1e-12)    # 3 coupons left + principal


def test_zero_coupon_bond():
    b = Bond("Z", date(2024, 1, 1), date(2029, 1, 1), 0.0, 1, "ACT/ACT-ICMA", calendar="NULL")
    r = price_from_yield(b, date(2024, 1, 1), 0.07)
    assert r.dirty_price == pytest.approx(100 / 1.07 ** 5, abs=1e-10)
    assert r.macaulay_duration == pytest.approx(5.0, abs=1e-12)


def test_one_day_before_maturity():
    b = Bond("B", date(2024, 1, 15), date(2025, 1, 15), 0.08, 2, "ACT/ACT-ICMA", calendar="NULL")
    r = price_from_yield(b, date(2025, 1, 14), 0.10)
    assert r.dirty_price == pytest.approx(104 / 1.05 ** (2 * 0.5 / 184), abs=1e-10)
    assert yield_from_clean_price(b, date(2025, 1, 14), r.clean_price) == pytest.approx(0.10, abs=1e-9)


@pytest.mark.parametrize("y", [-0.01, 0.0, 1e-9, 0.5, 2.0])
def test_extreme_yields_round_trip(y):
    b = Bond("L", date(2000, 6, 30), date(2100, 6, 30), 0.045, 12, "ACT/365F", calendar="NULL")
    r = price_from_yield(b, date(2025, 2, 11), y)
    assert price_from_clean(b, date(2025, 2, 11), r.clean_price).ytm == pytest.approx(y, abs=1e-9)


def test_dv01_and_elasticity_definitions():
    b = Bond("B", date(2024, 1, 15), date(2034, 1, 15), 0.07, 2, "30/360", calendar="NULL")
    r = price_from_yield(b, date(2024, 5, 20), 0.072)
    assert r.dv01 == pytest.approx(r.modified_duration * r.dirty_price * 1e-4, rel=1e-12)
    assert r.yield_elasticity == pytest.approx(-r.modified_duration * 0.072, rel=1e-12)


# ---------- input validation / adversarial ----------

@pytest.mark.parametrize("kwargs", [
    dict(maturity_date=date(2020, 1, 1)),
    dict(frequency=3),
    dict(coupon_rate=-0.01),
    dict(coupon_rate=float("nan")),
    dict(coupon_rate=7.18),             # percent passed instead of decimal
    dict(redemption=0.0),
    dict(day_count="BUS/252"),
    dict(bdc="SIDEWAYS"),
    dict(calendar="MARS"),
])
def test_rejects_invalid_term_sheets(kwargs):
    base = dict(bond_id="X", issue_date=date(2024, 1, 1), maturity_date=date(2030, 1, 1), coupon_rate=0.05)
    base.update(kwargs)
    with pytest.raises((ValueError, TypeError)):
        Bond(**base)


def test_rejects_bad_settlement_and_prices():
    b = Bond("B", date(2024, 1, 15), date(2026, 1, 15), 0.06, 2, "30/360", calendar="NULL")
    with pytest.raises(ValueError):
        price_from_yield(b, date(2023, 12, 31), 0.05)          # before issue
    with pytest.raises(ValueError):
        price_from_yield(b, date(2026, 1, 15), 0.05)           # at maturity: nothing left to price
    with pytest.raises(ValueError):
        price_from_yield(b, date(2024, 6, 1), -2.0)            # 1 + y/f <= 0
    for bad in (0.0, -5.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            yield_from_clean_price(b, date(2024, 6, 1), bad)


def test_zero_discount_time_under_30_360_is_rejected_not_guessed():
    # 30/360 counts 30th -> 31st as zero days, so the last flow is "now": price is yield-insensitive.
    b = Bond("Z", date(2000, 1, 1), date(2006, 10, 31), 0.0, 1, "30/360", calendar="NULL")
    r = price_from_yield(b, date(2006, 10, 30), 0.05)
    assert r.dirty_price == 100.0 and r.modified_duration == 0.0
    with pytest.raises(ValueError):
        yield_from_clean_price(b, date(2006, 10, 30), 100.0)


def test_batch_rejects_mismatched_inputs():
    b = Bond("B", date(2024, 1, 15), date(2026, 1, 15), 0.06, 2, "30/360")
    with pytest.raises(ValueError):
        BondBatch([b, b], [date(2024, 6, 1)])
