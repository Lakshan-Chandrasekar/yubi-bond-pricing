"""Numerical parity against QuantLib (independent, industry-standard C++ implementation).

QuantLib is used only as a test oracle: the engine itself has no QuantLib dependency.
"""
from datetime import date

import pytest
from hypothesis import given

from bondpricer import coupons, prepare, price_from_yield, yield_from_clean_price
from conftest import bond_and_settlement, yields

ql = pytest.importorskip("QuantLib")

QL_DC = {
    "ACT/360": lambda: ql.Actual360(),
    "ACT/365F": lambda: ql.Actual365Fixed(),
    "30/360": lambda: ql.Thirty360(ql.Thirty360.BondBasis),
    "30E/360": lambda: ql.Thirty360(ql.Thirty360.European),
    "ACT/ACT-ICMA": lambda: ql.ActualActual(ql.ActualActual.ISMA),
    "ACT/ACT-ISDA": lambda: ql.ActualActual(ql.ActualActual.ISDA),
}
QL_FREQ = {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}
QL_BDC = {"UNADJUSTED": ql.Unadjusted, "FOLLOWING": ql.Following,
          "MODIFIED_FOLLOWING": ql.ModifiedFollowing, "PRECEDING": ql.Preceding}


def qd(d: date):
    return ql.Date(d.day, d.month, d.year)


def ql_bond(bond):
    cal = ql.NullCalendar() if bond.calendar == "NULL" else ql.WeekendsOnly()
    bdc = QL_BDC[bond.bdc.value]
    sched = ql.Schedule(qd(bond.issue_date), qd(bond.maturity_date), ql.Period(QL_FREQ[bond.frequency]),
                        cal, bdc, bdc, ql.DateGeneration.Backward, bond.end_of_month)
    dc = QL_DC[bond.day_count.value]()
    qb = ql.FixedRateBond(0, 100.0, sched, [bond.coupon_rate], dc, bdc, 100.0, qd(bond.issue_date))
    return qb, dc


@given(bond_and_settlement(calendars=("NULL",), bdcs=("UNADJUSTED",)), yields)
def test_parity_unadjusted(case, y):
    _check(case, y)


@given(bond_and_settlement(calendars=("WEEKENDS",), allow_eom=False), yields)
def test_parity_business_day_adjusted(case, y):
    _check(case, y)


def _check(case, y):
    bond, settle = case
    qb, dc = ql_bond(bond)
    ql.Settings.instance().evaluationDate = qd(settle)
    s = qd(settle)
    freq = QL_FREQ[bond.frequency]

    # schedule / cash-flow dates and amounts
    ours = [(c.pay_date, c.amount) for c in coupons(bond)]
    theirs = [(date(cf.date().year(), cf.date().month(), cf.date().dayOfMonth()), cf.amount())
              for cf in qb.cashflows()][:-1]                         # last QL flow is the redemption
    assert [d for d, _ in ours] == [d for d, _ in theirs]
    for (_, a), (_, b) in zip(ours, theirs):
        assert a == pytest.approx(b, abs=1e-11)

    r = price_from_yield(bond, settle, y)
    assert r.accrued == pytest.approx(ql.BondFunctions.accruedAmount(qb, s), abs=1e-11)
    ql_clean = ql.BondFunctions.cleanPrice(qb, y, dc, ql.Compounded, freq, s)
    assert r.clean_price == pytest.approx(ql_clean, rel=1e-11, abs=1e-10)
    assert r.dirty_price == pytest.approx(ql_clean + ql.BondFunctions.accruedAmount(qb, s), rel=1e-11, abs=1e-10)
    assert r.modified_duration == pytest.approx(
        ql.BondFunctions.duration(qb, y, dc, ql.Compounded, freq, ql.Duration.Modified, s), rel=1e-9, abs=1e-12)
    assert r.convexity == pytest.approx(
        ql.BondFunctions.convexity(qb, y, dc, ql.Compounded, freq, s), rel=1e-9, abs=1e-12)

    # inverse problem: our yield vs QuantLib's yield for the same clean price
    clean = r.clean_price
    if clean > 1e-6 and prepare(bond, settle).times[-1] > 0:
        ql_y = qb.bondYield(ql.BondPrice(clean, ql.BondPrice.Clean), dc, ql.Compounded, freq, s, 1e-12, 500)
        assert yield_from_clean_price(bond, settle, clean) == pytest.approx(ql_y, abs=1e-8)
