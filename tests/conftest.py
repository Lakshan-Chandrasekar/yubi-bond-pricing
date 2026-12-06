import os
import sys
from datetime import date, timedelta

from hypothesis import HealthCheck, settings, strategies as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bondpricer import Bond  # noqa: E402

# derandomize=True: the property-based suite explores the same cases on every run (reproducible CI),
# while still covering hundreds of generated term sheets the code was never tuned on.
settings.register_profile("ci", derandomize=True, deadline=None, max_examples=300,
                          suppress_health_check=[HealthCheck.too_slow])
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

DAY_COUNTS = ["ACT/360", "ACT/365F", "30/360", "30E/360", "ACT/ACT-ICMA", "ACT/ACT-ISDA"]
BDCS = ["UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING", "PRECEDING"]


@st.composite
def bond_and_settlement(draw, calendars=("WEEKENDS", "NULL"), bdcs=tuple(BDCS), allow_eom=True):
    issue = draw(st.dates(min_value=date(1995, 1, 1), max_value=date(2040, 12, 31)))
    tenor_days = draw(st.integers(min_value=20, max_value=365 * 40))
    maturity = issue + timedelta(days=tenor_days)
    if allow_eom and draw(st.booleans()):
        maturity = maturity.replace(day=1) + timedelta(days=40)
        maturity = maturity.replace(day=1) - timedelta(days=1)      # force a month-end maturity
        if maturity <= issue + timedelta(days=10):
            maturity = issue + timedelta(days=tenor_days)
    bond = Bond(
        bond_id="H",
        issue_date=issue,
        maturity_date=maturity,
        coupon_rate=draw(st.sampled_from([0.0, 0.0025, 0.03, 0.0525, 0.0718, 0.1, 0.15])),
        frequency=draw(st.sampled_from([1, 2, 4, 12])),
        day_count=draw(st.sampled_from(DAY_COUNTS)),
        bdc=draw(st.sampled_from(list(bdcs))),
        end_of_month=draw(st.booleans()) if allow_eom else False,
        calendar=draw(st.sampled_from(list(calendars))),
    )
    from bondpricer import coupons
    last_pay = coupons(bond)[-1].pay_date
    life = (last_pay - issue).days
    settle = issue + timedelta(days=draw(st.integers(min_value=0, max_value=max(0, life - 1))))
    return bond, settle


yields = st.floats(min_value=-0.02, max_value=0.40, allow_nan=False, allow_infinity=False)
