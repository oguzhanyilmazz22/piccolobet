"""Bir maç için üç temel modelin olasılıklarını üretir (backtest ve canlı akış aynı kodu kullanır)."""
from __future__ import annotations

from src.models.markets.base import Market
from src.models.odds_implied import implied_probs, market_matrix
from src.models.poisson import DixonColes
from src.models.similar_odds import SimilarOddsIndex


def historical_odds(r) -> dict:
    """matches tablosundaki açılış oranlarını market sözlüğüne çevirir."""
    o = {}
    if r.o_h and r.o_d and r.o_a and min(r.o_h, r.o_d, r.o_a) > 1:
        o["MS"] = {"1": r.o_h, "X": r.o_d, "2": r.o_a}
        o["CS"] = {"1X": 1 / (1 / r.o_h + 1 / r.o_d), "12": 1 / (1 / r.o_h + 1 / r.o_a),
                   "X2": 1 / (1 / r.o_d + 1 / r.o_a)}  # bahisçi çifte şans oranına yaklaşık
    if r.o_over25 and r.o_under25 and min(r.o_over25, r.o_under25) > 1:
        o["O25"] = {"Alt": r.o_under25, "Üst": r.o_over25}
    return o


def base_rows(league: str, home: str, away: str, odds: dict, markets: list[Market],
              dc: DixonColes | None, sim: SimilarOddsIndex | None) -> list[dict]:
    """Her market x seçenek için: p_dc, p_odds, p_sim, sim_n, fair_odds, offered_odds."""
    if "MS" not in odds:
        return []
    mm = market_matrix(odds)
    p_odds = implied_probs({k: v for k, v in odds.items() if k != "CS"}, markets, mm)
    dc_m = dc.predict_matrix(home, away) if dc is not None else None
    rows = []
    for m in markets:
        po = p_odds.get(m.code)
        if not po:
            continue
        pdc = m.prob_from_score_matrix(dc_m) if dc_m is not None else {}
        for oc in m.outcomes():
            p = po.get(oc)
            if p is None or p <= 0:
                continue
            fair = 1.0 / p
            ps, n, raw = sim.query(league, m.code, oc, fair) if sim is not None else (None, 0, None)
            rows.append({"market": m.code, "outcome": oc, "p_dc": pdc.get(oc), "p_odds": p,
                         "p_sim": ps, "sim_n": n, "sim_raw": raw, "fair_odds": fair,
                         "offered_odds": odds.get(m.code, {}).get(oc)})
    return rows
