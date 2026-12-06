"""Vectorised pricing for many bonds at once (the high-throughput path).

Cash flows are packed into padded (n_bonds x max_flows) matrices; padding has amount 0 and time 0, so it
contributes exactly 0 to every sum. The yield solver is the same safeguarded Newton as the scalar engine,
run on all unconverged rows simultaneously.
"""
from __future__ import annotations

from datetime import date
from typing import Dict, Sequence

import numpy as np

from .bond import Bond
from .pricing import ConvergenceError, prepare


class BondBatch:
    def __init__(self, bonds: Sequence[Bond], settlements: Sequence[date]):
        if len(bonds) != len(settlements):
            raise ValueError("bonds and settlements must have the same length")
        views = [prepare(b, s) for b, s in zip(bonds, settlements)]
        n = len(views)
        k = max((len(v.amounts) for v in views), default=0)
        self.amounts = np.zeros((n, k))
        self.times = np.zeros((n, k))
        for i, v in enumerate(views):
            m = len(v.amounts)
            self.amounts[i, :m] = v.amounts
            self.times[i, :m] = v.times
        self.freq = np.array([v.frequency for v in views], dtype=np.float64)
        self.accrued = np.array([v.accrued for v in views], dtype=np.float64)

    def __len__(self):
        return len(self.freq)

    def _price_d1(self, y: np.ndarray, rows=slice(None)):
        f = self.freq[rows][:, None]
        T = self.times[rows]
        A = self.amounts[rows]
        base = 1.0 + y[:, None] / f
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            df = base ** (-f * T)
            p = np.einsum("ij,ij->i", A, df)
            d1 = -np.einsum("ij,ij->i", A * T, df) / base[:, 0]
        return p, d1

    def dirty_prices(self, y) -> np.ndarray:
        y = np.asarray(y, dtype=np.float64)
        if np.any(~np.isfinite(y)) or np.any(y <= -self.freq):
            raise ValueError("yield outside valid domain")
        return self._price_d1(y)[0]

    def analytics(self, y) -> Dict[str, np.ndarray]:
        y = np.asarray(y, dtype=np.float64)
        if np.any(~np.isfinite(y)) or np.any(y <= -self.freq):
            raise ValueError("yield outside valid domain")
        f = self.freq[:, None]
        base = 1.0 + y[:, None] / f
        df = base ** (-f * self.times)
        at = self.amounts * self.times
        p = np.einsum("ij,ij->i", self.amounts, df)
        d1 = -np.einsum("ij,ij->i", at, df) / base[:, 0]
        d2 = np.einsum("ij,ij->i", at * (f * self.times + 1.0), df) / (self.freq * base[:, 0] ** 2)
        mod = -d1 / p
        return {
            "ytm": y, "dirty_price": p, "clean_price": p - self.accrued, "accrued": self.accrued.copy(),
            "modified_duration": mod, "macaulay_duration": mod * base[:, 0], "convexity": d2 / p,
            "dv01": -d1 * 1e-4, "yield_elasticity": d1 * y / p,
        }

    def yields_from_clean(self, clean, tol: float = 1e-12, max_iter: int = 200) -> np.ndarray:
        clean = np.asarray(clean, dtype=np.float64)
        if np.any(~np.isfinite(clean)) or np.any(clean <= 0):
            raise ValueError("clean prices must be positive and finite")
        if np.any(self.times.max(axis=1) <= 0):
            raise ValueError("yield is undefined for rows with zero discounting time")
        target = clean + self.accrued
        n = len(target)
        f = self.freq
        lo = np.full(n, -0.9)
        hi = np.full(n, 1.0)
        for _ in range(200):
            bad = self._price_d1(lo)[0] < target
            if not bad.any():
                break
            lo = np.where(bad, (lo - f) / 2.0, lo)
        else:
            raise ConvergenceError("could not bracket some yields from below")
        for _ in range(200):
            bad = self._price_d1(hi)[0] > target
            if not bad.any():
                break
            hi = np.where(bad, hi * 2.0 + 1.0, hi)
        else:
            raise ConvergenceError("could not bracket some yields from above")
        y = np.clip(np.full(n, 0.05), lo, hi)
        active = np.ones(n, dtype=bool)
        for _ in range(max_iter):
            idx = np.nonzero(active)[0]
            if idx.size == 0:
                return y
            yi, ti = y[idx], target[idx]
            p, d1 = self._price_d1(yi, idx)
            r = p - ti
            done = np.abs(r) <= tol * ti
            lo_i = np.where(r > 0, yi, lo[idx])
            hi_i = np.where(r < 0, yi, hi[idx])
            done |= (hi_i - lo_i) <= 1e-15 * np.maximum(1.0, np.abs(yi))
            with np.errstate(divide="ignore", invalid="ignore"):
                yn = yi - r / d1
            ok = np.isfinite(yn) & (yn > lo_i) & (yn < hi_i)
            y_next = np.where(ok, yn, 0.5 * (lo_i + hi_i))
            lo[idx], hi[idx] = lo_i, hi_i
            y[idx] = np.where(done, yi, y_next)
            active[idx[done]] = False
        if active.any():
            raise ConvergenceError(f"{int(active.sum())} yields did not converge")
        return y
