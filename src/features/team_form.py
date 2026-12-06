"""Takım formu: son N maç (ev/deplasman ayrımıyla) — rapordaki kısa gerekçeler için."""
from __future__ import annotations

import pandas as pd


def last_n(matches: pd.DataFrame, team: str, n: int = 10, venue: str | None = None, before: str | None = None):
    m = matches
    if before:
        m = m[m["date"] < before]
    if venue == "home":
        m = m[m["home"] == team]
    elif venue == "away":
        m = m[m["away"] == team]
    else:
        m = m[(m["home"] == team) | (m["away"] == team)]
    return m.sort_values("date").tail(n)


def form_summary(matches: pd.DataFrame, team: str, venue: str, n: int = 10, before: str | None = None) -> dict:
    m = last_n(matches, team, n, venue, before)
    if m.empty:
        return {}
    gf = m["fthg"].where(m["home"] == team, m["ftag"])
    ga = m["ftag"].where(m["home"] == team, m["fthg"])
    tot = m["fthg"] + m["ftag"]
    return {
        "n": len(m),
        "wins": int((gf > ga).sum()),
        "draws": int((gf == ga).sum()),
        "over15": int((tot >= 2).sum()),
        "over25": int((tot >= 3).sum()),
        "over35": int((tot >= 4).sum()),
        "btts": int(((m["fthg"] > 0) & (m["ftag"] > 0)).sum()),
        "gf": float(gf.mean()),
        "ga": float(ga.mean()),
    }
