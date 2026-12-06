import numpy as np

from src.features.odds_features import devig_dict, devig_power, overround
from src.models.markets.base import get_markets
from src.models.odds_implied import implied_lambdas, implied_probs
from src.models.similar_odds import SimilarOddsIndex


def test_devig_sums_to_one():
    p = devig_power([3.5, 3.1, 1.68])
    assert abs(sum(p) - 1) < 1e-9
    assert p[2] > p[0]
    assert overround([3.5, 3.1, 1.68]) > 0


def test_devig_favourite_longshot():
    # power yöntemi marjı daha çok uzun oranlardan düşer
    raw = np.array([1 / 1.3, 1 / 6.0, 1 / 10.0])
    p = np.array(devig_power([1.3, 6.0, 10.0]))
    assert p[0] > raw[0] / raw.sum()


def test_implied_lambdas_roundtrip():
    from src.models.poisson import score_matrix
    from src.models.markets.base import home_draw_away
    m = score_matrix(1.7, 0.9, -0.05)
    h, d, a = home_draw_away(m)
    tot = np.add.outer(np.arange(11), np.arange(11))
    lh, la = implied_lambdas(h, d, a, m[tot > 2.5].sum())
    assert abs(lh - 1.7) < 0.03 and abs(la - 0.9) < 0.03


def test_implied_probs_all_markets():
    odds = {"MS": {"1": 3.5, "X": 3.1, "2": 1.68}, "O25": {"Alt": 1.68, "Üst": 1.65}}
    p = implied_probs(odds, get_markets(["MS", "CS", "KG", "O15", "O25", "O35"]))
    assert set(p) == {"MS", "CS", "KG", "O15", "O25", "O35"}
    assert abs(sum(p["MS"].values()) - 1) < 1e-9
    assert p["O15"]["Üst"] > p["O25"]["Üst"] > p["O35"]["Üst"]


def test_similar_odds_index():
    idx = SimilarOddsIndex(window=0.03, min_sample=5)
    for i in range(10):
        idx.add("L", "O25", "Üst", 1.50 + i * 0.001, won=i < 7)
    p, n, raw = idx.query("L", "O25", "Üst", 1.505)
    assert n == 10 and abs(raw - 0.7) < 1e-9
    assert min(raw, 1 / 1.505) <= p <= max(raw, 1 / 1.505)   # büzme piyasa ile ham oran arasında
    p2, n2, _ = idx.query("L", "O25", "Üst", 3.0)              # uzak oran: pencere genişler ama boş
    assert n2 == 0 and abs(p2 - 1 / 3.0) < 1e-9


def test_specials_math():
    from scipy.stats import poisson
    from src.models.specials import corner_over_probs, p_btts_both_halves, p_six_plus
    from src.models.poisson import score_matrix
    c = corner_over_probs(10.0, 1.0)
    assert abs(c[9.5] - (1 - poisson.cdf(9, 10))) < 1e-9
    wide = corner_over_probs(10.0, 1.5)
    assert wide[11.5] > c[11.5] and wide[7.5] < c[7.5]   # aşırı yayılım kuyrukları kalınlaştırır
    assert c[7.5] > c[9.5] > c[11.5]
    assert 0 < p_btts_both_halves(1.5, 1.2, 0.44) < 0.2
    assert abs(p_six_plus(score_matrix(1.5, 1.2)) - (1 - poisson.cdf(5, 2.7))) < 1e-4


def test_banko_mask():
    import pandas as pd
    from src.models.banko import mask
    df = pd.DataFrame([
        {"market": "CS", "prob": 0.92, "p_dc": 0.90, "p_odds": 0.91, "p_sim": 0.93},   # banko
        {"market": "MS", "prob": 0.92, "p_dc": 0.90, "p_odds": 0.91, "p_sim": 0.93},   # MS hariç
        {"market": "O15", "prob": 0.85, "p_dc": 0.85, "p_odds": 0.85, "p_sim": 0.85},  # eşik altı
        {"market": "O15", "prob": 0.90, "p_dc": 0.75, "p_odds": 0.91, "p_sim": 0.90},  # modeller ayrışıyor
    ])
    assert mask(df).tolist() == [True, False, False, False]


def test_htft_probs():
    from src.models.specials import htft_probs
    p = htft_probs(1.6, 1.1, 0.44)
    assert abs(sum(p.values()) - 1) < 1e-6 and len(p) == 9
    assert p["1/1"] > p["2/2"] and p["2/1"] > p["1/2"]   # ev sahibi güçlü: 2/1 dönüşü 1/2'den olası
    assert p["X/X"] > p["1/X"] > p["1/2"]
