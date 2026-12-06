"""Orandan olasılık (marjı temizlenmiş).

- Oranı olan bahis türleri doğrudan power yöntemiyle marjdan arındırılır.
- Oranı olmayan türler (ör. geçmiş veride KG, 1.5/3.5) için 1X2 + 2.5 Alt/Üst olasılıklarına
  uyan (λ_ev, λ_dep) bulunur ve skor matrisinden türetilir ("piyasa skor matrisi").
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from src.features.odds_features import devig_dict
from src.models.markets.base import Market, home_draw_away
from src.models.poisson import score_matrix

MARKET_RHO = -0.05
_N = 11
_TOT = np.add.outer(np.arange(_N), np.arange(_N))
_OVER25 = _TOT > 2.5
_LOWER = np.tril(np.ones((_N, _N), bool), -1)
_UPPER = np.triu(np.ones((_N, _N), bool), 1)


def implied_lambdas(p1: float, px: float, p2: float, p_over25: float | None = None,
                    prior_total: float = 2.65) -> tuple[float, float]:
    def loss(v):
        lh, la = np.exp(v)
        m = score_matrix(lh, la, MARKET_RHO)
        h, d, a = m[_LOWER].sum(), np.trace(m), m[_UPPER].sum()
        over = m[_OVER25].sum()
        err = (h - p1) ** 2 + (d - px) ** 2 + (a - p2) ** 2
        if p_over25 is not None:
            err += 2 * (over - p_over25) ** 2
        else:
            err += 0.002 * (lh + la - prior_total) ** 2
        return err

    r = minimize(loss, np.log([1.4, 1.1]), method="Nelder-Mead",
                 options={"xatol": 1e-4, "fatol": 1e-9, "maxiter": 400})
    lh, la = np.exp(r.x)
    return float(lh), float(la)


def market_matrix(odds: dict[str, dict[str, float]]) -> np.ndarray | None:
    ms = devig_dict(odds.get("MS", {}))
    if not ms:
        return None
    ou = devig_dict(odds.get("O25", {}))
    lh, la = implied_lambdas(ms["1"], ms["X"], ms["2"], ou.get("Üst") if ou else None)
    return score_matrix(lh, la, MARKET_RHO)


def implied_probs(odds: dict[str, dict[str, float]], markets: list[Market],
                  matrix: np.ndarray | None = None) -> dict[str, dict[str, float]]:
    """Her market için marjsız olasılık. Doğrudan oran varsa onu, yoksa piyasa matrisini kullanır."""
    if matrix is None:
        matrix = market_matrix(odds)
    out = {}
    ms = devig_dict(odds.get("MS", {}))
    for m in markets:
        direct = devig_dict(odds.get(m.code, {}))
        if m.code == "CS" and ms:      # çifte şans: 1X2'den tutarlı türet (marjsız)
            direct = {"1X": ms["1"] + ms["X"], "12": ms["1"] + ms["2"], "X2": ms["X"] + ms["2"]}
        if direct:
            out[m.code] = direct
        elif matrix is not None:
            out[m.code] = m.prob_from_score_matrix(matrix)
    return out
