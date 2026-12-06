**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Lakshan Chandrasekar
**Institution & Roll Identifier:** Vellore Institute of Technology, Chennai | 23BAI1393
**GitHub Repository Link:** https://github.com/Lakshan-Chandrasekar/yubi-bond-pricing
**Target Commit Hash:** HEAD of `main` as submitted (engine code frozen at `b642054`)

## 1. Problem Definition
Given a fixed-rate term sheet and a quote, produce exact, reproducible prices and risk. The hard part is conventions: day counts, stubs, end-of-month rules, business-day rolls, and who owns a coupon paid on settlement. I read "price elasticity" as price sensitivity to yield. The engine reports DV01, modified and Macaulay duration, convexity, and the true elasticity (dP/P)/(dy/y).

## 2. Solution Approach
1. The user gives a term sheet plus a yield or clean price (CSV or Python API).
2. Validation happens once. Bad input (coupon 7.5 meaning 7.5%, frequency 3, a negative price, settlement after maturity) is rejected with a reason, never priced.
3. The engine builds the schedule and cash flows and returns clean and dirty price, accrued, yield and risk.
4. Books go through a vectorised batch path.

**Trade-offs:** I chose float64 over Decimal. It gives QuantLib parity to 1e-11 at roughly 100x the speed. I mirror QuantLib's conventions so an independent market-standard library can audit every number.

## 3. User Interface
A CLI prints a priced table and writes CSV, listing rejected rows with reasons. The API is `price_from_yield`, `price_from_clean` and `BondBatch`.

## 4. System Architecture & Technical Approach
P(y) = Σ CFᵢ(1+y/f)^(−f·tᵢ), where tᵢ accumulates period by period in the bond's day count (ICMA convention). dP/dy and d²P/dy² are closed-form and come out in the same pass. P is strictly decreasing, so the yield is unique. I solve it with Newton steps kept inside a bracket that always holds the root, falling back to bisection, so convergence is guaranteed. Term sheets are frozen, hashable dataclasses, so cash flows are LRU-cached. The batch path packs flows into padded matrices, where padding (amount 0, time 0) adds exactly zero. The batch solver iterates only on unconverged rows.

## 5. Invariants, Concurrency & Edge Conditions
Property-based tests (Hypothesis, derandomised, 300 generated term sheets each) check that:
- dirty = clean + accrued
- yield round-trips within 1e-9
- price strictly decreases in yield
- duration, convexity and DV01 are positive, and duration ≤ maturity
- duration matches a finite difference
- 0 ≤ accrued ≤ the current coupon
- schedules are contiguous and land on business days
- runs are bit-identical
- batch equals scalar

Dates, amounts, accrued, clean price, duration, convexity and yield all match QuantLib 1.40 across six day counts, four business-day conventions, stubs and the EOM rule. Edge cases covered: zero coupons, settlement on a coupon date, one day to maturity, a 100-year monthly bond, negative and 200% yields, and leap years. The functions are pure and the state is immutable, so the engine is safe to parallelise.

## 6. Empirical Benchmarks
Python 3.13, NumPy 2.2.6, 2 vCPU x86_64, 20,000 random bonds (seed 7, all conventions, maturities to 30 years).

| Metric | Result |
|---|---|
| Scalar price + risk | p50 7.7 µs, p99 23.7 µs |
| Scalar yield solve | p50 34 µs, p99 89 µs |
| Batch price + risk | ~190k bonds/s |
| Batch yield solve | ~27.6k bonds/s |
| Max round-trip error | 4e-12 |

The full pipeline (47 tests, sample book, benchmark) takes about 26 s.

## 7. Trade-Off Analysis & Scalability Limits
At 10x scale the bottleneck is pure-Python schedule generation (~1,800 bonds/s). It is cached, since term sheets rarely change while quotes tick. Padding also wastes memory when a 360-flow bond shares a matrix with a 2-year bond. Fixes: bucket bonds by flow count, precompute views once per settlement date and stream only quotes, shard across processes, and move schedules to Numba or Rust. Ex-coupon periods and floaters are out of scope.

## 8. AI Assistance Audit Log
**Tool:** Claude (Anthropic) generated most of the code. I directed the design and reviewed and tested it.

**Flaw 1:** For an irregular first coupon, the AI built the ICMA reference period as "end − 6M" and ignored the EOM rule. For a bond issued 1 April maturing 30 April (EOM), the reference start became 30 Oct instead of 31 Oct, and accrued was 0.019809 against QuantLib's 0.019918. The parity test caught it, and an EOM-aware month shift fixed it.

**Flaw 2:** Under 30/360, the 30th to the 31st counts as zero days. A bond settling 30 Oct and maturing 31 Oct has zero discounting time, so its price doesn't depend on yield. The solver silently returned its 5% starting guess. The round-trip invariant exposed it, and the engine now raises an explicit error.

**Flaw 3:** A clean price of 0 was accepted, since dirty = accrued > 0. The adversarial tests caught it.
