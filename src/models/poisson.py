"""Dixon-Coles / zaman ağırlıklı Poisson gol modeli.

log λ_ev  = μ + ev_avantajı + hücum[ev]  + savunma[dep]
log λ_dep = μ +               hücum[dep] + savunma[ev]
Ağırlık w = exp(-ξ·gün_farkı), ξ = ln2 / yarı_ömür. Küçük L2 cezası (ridge) az maçı olan
takımları ortalamaya çeker. ρ (düşük skor düzeltmesi) ayrı 1-boyutlu optimizasyonla bulunur.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import poisson

MAX_GOALS = 10


def tau(x, y, lh, la, rho):
    """Dixon-Coles düşük skor düzeltme çarpanı (vektörel)."""
    t = np.ones_like(lh, dtype=float)
    t = np.where((x == 0) & (y == 0), 1 - lh * la * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + lh * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + la * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t


_G = np.arange(MAX_GOALS + 1)
_LOGFACT = np.array([np.sum(np.log(np.arange(1, k + 1))) for k in _G])


def _pmf(lam: float) -> np.ndarray:
    return np.exp(_G * np.log(lam) - lam - _LOGFACT)


def score_matrix(lh: float, la: float, rho: float = 0.0, max_goals: int = MAX_GOALS) -> np.ndarray:
    if max_goals == MAX_GOALS:
        m = np.outer(_pmf(lh), _pmf(la))
    else:
        g = np.arange(max_goals + 1)
        m = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    if rho:
        m[0, 0] *= 1 - lh * la * rho
        m[0, 1] *= 1 + lh * rho
        m[1, 0] *= 1 + la * rho
        m[1, 1] *= 1 - rho
    m = np.clip(m, 0, None)
    return m / m.sum()


class DixonColes:
    def __init__(self, half_life_days: float = 180, ridge: float = 1.0, use_rho: bool = True):
        self.xi = np.log(2) / half_life_days
        self.ridge = ridge
        self.use_rho = use_rho
        self.teams: dict[str, int] = {}
        self.params = None
        self.rho = 0.0
        self.n_weighted: dict[str, float] = {}

    def fit(self, df: pd.DataFrame, ref_date) -> "DixonColes":
        ref = pd.Timestamp(ref_date)
        d = pd.to_datetime(df["date"])
        age = (ref - d).dt.days.clip(lower=0).to_numpy()
        w = np.exp(-self.xi * age)
        teams = sorted(set(df["home"]) | set(df["away"]))
        self.teams = {t: i for i, t in enumerate(teams)}
        n = len(teams)
        hi = df["home"].map(self.teams).to_numpy()
        ai = df["away"].map(self.teams).to_numpy()
        yh = df["fthg"].to_numpy(float)
        ya = df["ftag"].to_numpy(float)
        sw = w.sum()

        def nll(p):
            att, de, mu, ha = p[:n], p[n:2 * n], p[2 * n], p[2 * n + 1]
            llh = mu + ha + att[hi] + de[ai]
            lla = mu + att[ai] + de[hi]
            lh, la = np.exp(llh), np.exp(lla)
            f = (w * (lh - yh * llh + la - ya * lla)).sum() / sw
            f += self.ridge * ((att ** 2).sum() + (de ** 2).sum()) / sw
            rh = w * (lh - yh) / sw
            ra = w * (la - ya) / sw
            g = np.zeros_like(p)
            np.add.at(g[:n], hi, rh)
            np.add.at(g[:n], ai, ra)
            np.add.at(g[n:2 * n], ai, rh)
            np.add.at(g[n:2 * n], hi, ra)
            g[:2 * n] += 2 * self.ridge * p[:2 * n] / sw
            g[2 * n] = rh.sum() + ra.sum()
            g[2 * n + 1] = rh.sum()
            return f, g

        p0 = np.zeros(2 * n + 2)
        p0[2 * n] = np.log(max(np.average(np.r_[yh, ya], weights=np.r_[w, w]), 0.1))
        p0[2 * n + 1] = 0.25
        res = minimize(nll, p0, jac=True, method="L-BFGS-B")
        self.params = res.x
        self.n_weighted = {t: float(w[(hi == i) | (ai == i)].sum()) for t, i in self.teams.items()}

        if self.use_rho:
            lh, la = self._lambdas_idx(hi, ai)
            low = (yh <= 1) & (ya <= 1)

            def rho_nll(r):
                t = tau(yh[low], ya[low], lh[low], la[low], r)
                if np.any(t <= 0):
                    return 1e9
                return -(w[low] * np.log(t)).sum()

            self.rho = float(minimize_scalar(rho_nll, bounds=(-0.25, 0.25), method="bounded").x)
        return self

    def _lambdas_idx(self, hi, ai):
        n = len(self.teams)
        p = self.params
        att, de, mu, ha = p[:n], p[n:2 * n], p[2 * n], p[2 * n + 1]
        return np.exp(mu + ha + att[hi] + de[ai]), np.exp(mu + att[ai] + de[hi])

    def team_strength(self, team: str) -> tuple[float, float]:
        n = len(self.teams)
        if team not in self.teams:
            # Bilinmeyen takım (ör. yeni yükselen): ortalamanın biraz altı varsayılır
            return -0.15, 0.15
        i = self.teams[team]
        return float(self.params[i]), float(self.params[n + i])

    def expected_goals(self, home: str, away: str) -> tuple[float, float]:
        n = len(self.teams)
        mu, ha = self.params[2 * n], self.params[2 * n + 1]
        ah, dh = self.team_strength(home)
        aa, da = self.team_strength(away)
        return float(np.exp(mu + ha + ah + da)), float(np.exp(mu + aa + dh))

    def predict_matrix(self, home: str, away: str) -> np.ndarray:
        lh, la = self.expected_goals(home, away)
        return score_matrix(lh, la, self.rho if self.use_rho else 0.0)

    def knows(self, team: str) -> bool:
        return team in self.teams
