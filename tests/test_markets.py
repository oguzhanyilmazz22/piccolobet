import numpy as np
import pandas as pd
import pytest

from src.models.markets.base import get_markets
from src.models.poisson import DixonColes, score_matrix

ALL = ["MS", "CS", "KG", "O15", "O25", "O35"]


@pytest.fixture
def mx():
    return score_matrix(1.6, 1.1, rho=-0.05)


def test_matrix_normalized(mx):
    assert mx.shape == (11, 11)
    assert abs(mx.sum() - 1) < 1e-9
    assert (mx >= 0).all()


def test_markets_sum_to_one(mx):
    for m in get_markets(ALL):
        p = m.prob_from_score_matrix(mx)
        assert set(p) == set(m.outcomes())
        if m.code == "CS":
            assert abs(sum(p.values()) - 2) < 1e-9   # çifte şansta her sonuç iki seçenekte
        else:
            assert abs(sum(p.values()) - 1) < 1e-9


def test_consistency(mx):
    ms = get_markets(["MS"])[0].prob_from_score_matrix(mx)
    cs = get_markets(["CS"])[0].prob_from_score_matrix(mx)
    assert abs(cs["1X"] - (ms["1"] + ms["X"])) < 1e-12
    o15, o25, o35 = (get_markets([c])[0].prob_from_score_matrix(mx)["Üst"] for c in ("O15", "O25", "O35"))
    assert o15 > o25 > o35
    assert ms["1"] > ms["2"]  # ev sahibi daha güçlü


def test_independent_poisson_known_values():
    # Bağımsız Poisson için P(toplam < 2.5) = Poisson(λ1+λ2) cdf(2)
    from scipy.stats import poisson
    m = score_matrix(1.2, 0.8, rho=0.0)
    alt = get_markets(["O25"])[0].prob_from_score_matrix(m)["Alt"]
    assert abs(alt - poisson.cdf(2, 2.0)) < 1e-6
    kg_yok = get_markets(["KG"])[0].prob_from_score_matrix(m)["Yok"]
    p0h, p0a = np.exp(-1.2), np.exp(-0.8)
    assert abs(kg_yok - (p0h + p0a - p0h * p0a)) < 1e-6


@pytest.mark.parametrize("res,exp", [
    ((2, 1), {"MS": "1", "CS": {"1X", "12"}, "KG": "Var", "O15": "Üst", "O25": "Üst", "O35": "Alt"}),
    ((0, 0), {"MS": "X", "CS": {"1X", "X2"}, "KG": "Yok", "O15": "Alt", "O25": "Alt", "O35": "Alt"}),
    ((1, 3), {"MS": "2", "CS": {"12", "X2"}, "KG": "Var", "O15": "Üst", "O25": "Üst", "O35": "Üst"}),
])
def test_settle(res, exp):
    for m in get_markets(ALL):
        s = m.settle(res)
        winners = {k for k, v in s.items() if v}
        e = exp[m.code]
        assert winners == (e if isinstance(e, set) else {e})


def test_dixon_coles_recovers_strengths():
    rng = np.random.default_rng(0)
    teams = [f"T{i}" for i in range(10)]
    att = {t: a for t, a in zip(teams, np.linspace(-0.4, 0.4, 10))}
    rows = []
    dates = pd.date_range("2024-01-01", periods=60, freq="7D")
    for d in dates:
        perm = rng.permutation(teams)
        for h, a in zip(perm[:5], perm[5:]):
            lh = np.exp(0.1 + 0.25 + att[h] - att[a] * 0.5)
            la = np.exp(0.1 + att[a] - att[h] * 0.5)
            rows.append({"date": d, "home": h, "away": a, "fthg": rng.poisson(lh), "ftag": rng.poisson(la)})
    df = pd.DataFrame(rows)
    dc = DixonColes(half_life_days=10_000, ridge=0.1).fit(df, dates[-1])
    est = np.array([dc.team_strength(t)[0] for t in teams])
    assert np.corrcoef(est, list(att.values()))[0, 1] > 0.85
    p = get_markets(["MS"])[0].prob_from_score_matrix(dc.predict_matrix("T9", "T0"))
    assert p["1"] > 0.6
    assert -0.25 <= dc.rho <= 0.25
