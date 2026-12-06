"""Basit Elo puanları (gerekçe metni ve takım gücü özeti için)."""
from __future__ import annotations

import pandas as pd


def compute_elo(matches: pd.DataFrame, k: float = 20, home_adv: float = 60, start: float = 1500) -> dict[str, float]:
    elo: dict[str, float] = {}
    for r in matches.sort_values("date").itertuples():
        eh, ea = elo.get(r.home, start), elo.get(r.away, start)
        exp_h = 1 / (1 + 10 ** ((ea - eh - home_adv) / 400))
        s = 1.0 if r.fthg > r.ftag else 0.5 if r.fthg == r.ftag else 0.0
        gd = abs(r.fthg - r.ftag)
        mult = 1 if gd <= 1 else (1.5 if gd == 2 else (11 + gd) / 8)
        elo[r.home] = eh + k * mult * (s - exp_h)
        elo[r.away] = ea - k * mult * (s - exp_h)
    return elo
