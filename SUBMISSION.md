Submission Header: Problem 1 – High-Precision Bond Pricing Engine
Candidate Name: Lakshan Chandrasekar
Institution & Roll Identifier: Vellore Institute of Technology, Chennai | 23BAI1393
GitHub Repository Link: https://github.com/Lakshan-Chandrasekar/yubi-bond-pricing
Target Commit Hash: HEAD of main as submitted

## 1. Problem Definition

Price fixed rate bonds exactly and the same way every time. The real work is the conventions: day counts, short first coupons, end of month dates, weekend rolls, and who gets a coupon paid on the settlement day. I read "price elasticity" as sensitivity to yield, so the engine gives DV01, duration, convexity and the actual elasticity (dP/P)/(dy/y).

## 2. Solution Approach with usecase

1. You give a term sheet plus a yield or clean price, by CSV or Python.
2. The bond is checked once. Bad input (coupon 7.5 instead of 0.075, frequency 3, negative price, settlement after maturity) is rejected with a reason, never priced.
3. You get clean and dirty price, accrued, yield and risk.
4. Whole books go through a NumPy batch version.

I used floats, not Decimal. They already match QuantLib to about 1e-11 and are much faster. I followed QuantLib's conventions on purpose so every number can be checked against a library the market trusts.

## 3. User Interface Design

No GUI. The CLI prints a priced table, writes a CSV and lists rejected rows with the reason.

## 4. System Architecture & Technical Approach

P(y) = sum of CF_i × (1 + y/f)^(−f × t_i), with each t_i built coupon by coupon in the bond's own day count (ICMA style). Derivatives are closed form, so price and risk come out of one pass.

Price always falls as yield rises, so there is exactly one yield for a price. I use Newton's method, but each step must stay inside a range known to contain the answer, otherwise it bisects.

Term sheets are frozen dataclasses, so cash flows are cached. The batch version pads all bonds into one matrix. Padding has amount 0 and time 0 so it adds nothing, and the solver only works on rows not yet converged.

## 5. Invariants, Concurrency & Edge Conditions

Hypothesis generates 300 random bonds per test (fixed seed). For each one:

1. dirty = clean + accrued
2. yield to price to yield round trips within 1e-9
3. price strictly falls as yield rises
4. duration, convexity, DV01 positive, duration within maturity
5. duration matches a finite difference
6. accrued is between 0 and the current coupon
7. coupon periods have no gaps and land on business days
8. same input, exact same output
9. batch equals single bond

Dates, amounts, accrued, price, duration, convexity and yield also match QuantLib 1.40 across six day counts, four business day rules, short coupons and the end of month rule. Edge cases include zero coupons, settling on a coupon date, one day to maturity, a 100 year bond, negative and 200% yields, and leap years.

## 6. Empirical Benchmarks & Performance Metrics

Python 3.13, NumPy 2.2.6, 2 vCPU x86_64, 20,000 random bonds (seed 7).

| Metric | Result |
|---|---|
| Single bond price and risk | p50 7.7 µs, p99 23.7 µs |
| Single bond yield | p50 34 µs, p99 89 µs |
| Batch price and risk | about 190,000 bonds/s |
| Batch yield | about 27,600 bonds/s |
| Worst round trip error | 4e-12 |

Full run (47 tests, sample book, benchmark): about 26 seconds.

## 7. Trade-Off Analysis & Scalability Limits

The slow part is building schedules in plain Python, about 1,800 bonds a second. I cache them because term sheets rarely change while quotes change constantly. At 10x, padding also wastes memory when a 30 year monthly bond shares a matrix with a 2 year one. Fixes: group bonds by cash flow count, prepare cash flows once per settlement date and stream only quotes, split books across processes, and move schedules to Numba or Rust.

## 8. AI Assistance Audit Log

I used Claude (Anthropic) to write most of the code. I chose the design, reviewed it and ran the tests. Mistakes the tests caught:

1. For a short first coupon, the AI built the ICMA reference period as end minus 6 months and ignored the end of month rule. For a bond issued 1 April, maturing 30 April with that rule on, the reference start became 30 Oct, not 31 Oct, and accrued was 0.019809 against QuantLib's 0.019918. The QuantLib test caught it and I fixed the month shift.
2. Under 30/360, the 30th to the 31st is zero days. A bond settling 30 Oct and maturing 31 Oct has no time to discount, so its price ignores yield, and the solver quietly returned its 5% starting guess. The round trip test caught it; now it raises an error.
3. A clean price of 0 was accepted because dirty = accrued > 0. The bad input tests caught it.
