# Yubi Challenge, Problem 1: High-Precision Bond Pricing Engine

A deterministic fixed-rate bond pricing engine. It takes a term sheet and a market quote (yield or clean price) and returns clean and dirty price, accrued interest, yield to maturity, Macaulay and modified duration, convexity, DV01 and the price elasticity with respect to yield. It runs as a scalar engine for single quotes and as a vectorised NumPy batch engine for whole books.

## Run it (one command)

```bash
make run          # docker build + run: test suite -> price sample book -> benchmark
```

Without Make: `docker build -t yubi-bond-pricing . && docker run --rm yubi-bond-pricing`

Without Docker (Python 3.11+): `pip install -r requirements.txt && make local`

The whole pipeline takes about 30 seconds on a 2 vCPU machine. To price your own file, mount it and point `INPUT` at it:

```bash
docker run --rm -v $PWD/my.csv:/app/data/my.csv -e INPUT=data/my.csv yubi-bond-pricing
```

## Execution flow

```
CSV term sheet + quote
   -> Bond (frozen dataclass, validated once: dates, frequency, coupon in decimal, conventions)
   -> generate_schedule: backward from maturity, short front stub, EOM rule, business-day roll
   -> coupons(bond): amounts per accrual period via the bond's day count   [LRU cached per term sheet]
   -> prepare(bond, settlement): future amounts + stepwise discount times + accrued interest
   -> analytics(view, y)                     price + full risk in one pass (closed-form derivatives)
      solve_yield(view, dirty)               safeguarded Newton (bracketed, falls back to bisection)
   -> BondBatch: the same maths on padded (n_bonds x n_flows) matrices for throughput
```

## Layout

```
src/bondpricer/
  dates.py       month arithmetic, end-of-month, calendars, business-day conventions
  daycount.py    ACT/360, ACT/365F, 30/360 US, 30E/360, ACT/ACT ICMA (with stubs), ACT/ACT ISDA
  schedule.py    coupon schedule generation (mirrors QuantLib Backward rule)
  bond.py        validated, immutable term sheet
  pricing.py     cash flows, accrued, price <-> yield, risk measures
  batch.py       vectorised pricing and vectorised yield solver
  cli.py         CSV in, CSV out, bad rows reported with a reason
tests/
  test_engine.py           hand-computed values, edge cases, input validation
  test_invariants.py       property-based invariants over generated term sheets (Hypothesis)
  test_quantlib_parity.py  exact parity with QuantLib 1.40 as an independent oracle
benchmarks/bench.py        latency percentiles and throughput on random out-of-sample bonds
data/sample_bonds.csv      sample book incl. deliberately invalid rows
```

## Input format

`bond_id, issue_date, maturity_date, coupon_rate, frequency, day_count, bdc, end_of_month, calendar, settlement_date, quote_type, quote`

`coupon_rate` and yields are decimals (0.0718 means 7.18%). `quote_type` is `YIELD` or `CLEAN`. `day_count` is one of `ACT/360`, `ACT/365F`, `30/360`, `30E/360`, `ACT/ACT-ICMA`, `ACT/ACT-ISDA`. `bdc` is `UNADJUSTED`, `FOLLOWING`, `MODIFIED_FOLLOWING` or `PRECEDING`. `calendar` is `WEEKENDS` or `NULL`. Prices are per 100 face.

## Conventions

The yield is compounded at the coupon frequency. Discount times use the bond's own day count, measured stepwise from coupon to coupon (the ICMA convention, same as QuantLib). For 30/360 and ACT/ACT ICMA this reduces to the textbook street formula `P = sum CF_i / (1 + y/f)^(DSC/E + i - 1)`. A coupon paid on the settlement date belongs to the seller.

See `SUBMISSION.md` for the design write-up.
