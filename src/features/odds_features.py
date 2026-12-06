"""Oran özellikleri: marj (overround) temizleme ve oran hareketi."""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq


def overround(odds: list[float]) -> float:
    return float(sum(1.0 / o for o in odds) - 1.0)


def devig_power(odds: list[float]) -> list[float]:
    """Power yöntemi: p_i = (1/o_i)^k, Σp_i = 1 olacak k bulunur."""
    inv = np.array([1.0 / o for o in odds], dtype=float)
    if inv.sum() <= 1.0 + 1e-9:          # marj yoksa/negatifse basit normalize
        return list(inv / inv.sum())
    f = lambda k: (inv ** k).sum() - 1.0
    k = brentq(f, 1.0, 10.0)
    p = inv ** k
    return list(p / p.sum())


def devig_dict(odds: dict[str, float]) -> dict[str, float]:
    keys = [k for k, v in odds.items() if v and v > 1.0]
    if len(keys) != len(odds) or len(keys) < 2:
        return {}
    p = devig_power([odds[k] for k in keys])
    return dict(zip(keys, p))


def movement(open_odds: float | None, cur_odds: float | None) -> float | None:
    """Açılış -> güncel oran değişimi (log oranı). Negatif = oran düştü (piyasa o tarafa güveniyor)."""
    if not open_odds or not cur_odds:
        return None
    return float(np.log(cur_odds / open_odds))
