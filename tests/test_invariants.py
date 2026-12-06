"""Property-based invariant suite: each property must hold for every generated term sheet and yield."""
import math

import numpy as np
import pytest
from hypothesis import assume, given, strategies as st

from bondpricer import BondBatch, coupons, prepare, price_from_yield, yield_from_clean_price
from conftest import bond_and_settlement, yields


@given(bond_and_settlement(), yields)
def test_dirty_equals_clean_plus_accrued(case, y):
    bond, settle = case
    r = price_from_yield(bond, settle, y)
    assert r.dirty_price == pytest.approx(r.clean_price + r.accrued, abs=1e-12)


@given(bond_and_settlement(), yields)
def test_yield_price_round_trip(case, y):
    bond, settle = case
    assume(prepare(bond, settle).times[-1] > 0)
    r = price_from_yield(bond, settle, y)
    assert yield_from_clean_price(bond, settle, r.clean_price) == pytest.approx(y, abs=1e-9)


@given(bond_and_settlement(), yields, st.floats(min_value=1e-4, max_value=0.05))
def test_price_strictly_decreasing_in_yield(case, y, dy):
    bond, settle = case
    assume(prepare(bond, settle).times[-1] > 0)
    assert price_from_yield(bond, settle, y).dirty_price > price_from_yield(bond, settle, y + dy).dirty_price


@given(bond_and_settlement(), yields)
def test_risk_measures_positive_and_consistent(case, y):
    bond, settle = case
    assume(prepare(bond, settle).times[-1] > 0)
    r = price_from_yield(bond, settle, y)
    assert r.modified_duration > 0 and r.convexity > 0 and r.dv01 > 0
    assert r.macaulay_duration == pytest.approx(r.modified_duration * (1 + y / bond.frequency), rel=1e-12)
    v = prepare(bond, settle)
    assert r.macaulay_duration <= v.times[-1] + 1e-12          # duration never exceeds time to maturity


@given(bond_and_settlement(), yields)
def test_duration_matches_finite_difference(case, y):
    bond, settle = case
    h = 1e-6
    p0 = price_from_yield(bond, settle, y)
    up, dn = price_from_yield(bond, settle, y + h).dirty_price, price_from_yield(bond, settle, y - h).dirty_price
    fd_dur = -(up - dn) / (2 * h * p0.dirty_price)
    assert fd_dur == pytest.approx(p0.modified_duration, rel=1e-5, abs=1e-8)


@given(bond_and_settlement())
def test_accrued_bounded_by_current_coupon(case):
    bond, settle = case
    v = prepare(bond, settle)
    current = next(c for c in coupons(bond) if c.pay_date > settle)
    assert 0.0 <= v.accrued <= current.amount + 1e-12


@given(bond_and_settlement(), yields)
def test_price_vs_undiscounted_cashflows(case, y):
    bond, settle = case
    v = prepare(bond, settle)
    p = price_from_yield(bond, settle, y).dirty_price
    total = float(v.amounts.sum())
    if v.times[-1] == 0:
        assert p == pytest.approx(total, rel=1e-12)
    elif y > 1e-9:
        assert p < total
    elif y < -1e-9:
        assert p > total
    else:
        assert p == pytest.approx(total, rel=1e-12)


@given(bond_and_settlement())
def test_schedule_is_contiguous_and_on_business_days(case):
    bond, _ = case
    periods = bond.schedule()
    cal = bond.calendar_impl()
    for a, b in zip(periods, periods[1:]):
        assert a.end == b.start                                  # no gaps, no overlaps
    for p in periods:
        assert p.start < p.end
        assert p.ref_start < p.ref_end
        if bond.bdc.value != "UNADJUSTED":
            assert cal.is_business_day(p.end)


@given(bond_and_settlement(), yields)
def test_determinism_bit_identical(case, y):
    bond, settle = case
    assert price_from_yield(bond, settle, y) == price_from_yield(bond, settle, y)


@given(st.lists(st.tuples(bond_and_settlement(), yields), min_size=1, max_size=25))
def test_batch_matches_scalar(rows):
    bonds = [b for (b, _), _ in rows]
    settles = [s for (_, s), _ in rows]
    ys = np.array([y for _, y in rows])
    batch = BondBatch(bonds, settles)
    assume(all(prepare(b, s).times[-1] > 0 for b, s in zip(bonds, settles)))
    out = batch.analytics(ys)
    for i, ((b, s), y) in enumerate(rows):
        r = price_from_yield(b, s, y)
        assert out["dirty_price"][i] == pytest.approx(r.dirty_price, rel=1e-12, abs=1e-12)
        assert out["modified_duration"][i] == pytest.approx(r.modified_duration, rel=1e-10, abs=1e-12)
    solved = batch.yields_from_clean(out["clean_price"])
    assert np.allclose(solved, ys, atol=1e-9, rtol=0)
    assert all(math.isfinite(x) for x in solved)
