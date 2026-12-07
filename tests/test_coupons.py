import pandas as pd

from src.coupons import build_guvenli, build_karisik, build_korner, build_surpriz

C = {"g_min": 1.50, "g_max": 1.65, "k_min": 8.0, "k_max": 10.0, "k_min_prob": 0.30, "k_max_legs": 12}


def _pool():
    rows = []
    for i in range(10):
        f = f"m{i}"
        base = {"fixture_id": f, "time": f"{13 + i % 8}:00", "kickoff_utc": "2099-01-01T00:00:00", "home": f"H{i}",
                "away": f"A{i}", "league": "L"}
        rows += [{**base, "market": "CS", "outcome": "1X", "prob": 0.88 - i * 0.01, "odds": 1.15 + i * 0.01, "src": "P"},
                 {**base, "market": "O25", "outcome": "Üst", "prob": 0.55, "odds": 1.70, "src": "P"},
                 {**base, "market": "MS", "outcome": "1", "prob": 0.45, "odds": 2.05, "src": "P"},
                 {**base, "market": "KORNER", "outcome": "Üst 8.5", "prob": 0.78 - i * 0.01, "odds": 1.30, "src": "S"},
                 {**base, "market": "GOL6", "outcome": "Üst 5.5", "prob": 0.05 + i * 0.005, "odds": 15.0, "src": "S"}]
    return pd.DataFrame(rows)


def test_guvenli_range_and_legs():
    legs = build_guvenli(_pool(), C)
    import numpy as np
    o = np.prod([l["odds"] for l in legs])
    assert 2 <= len(legs) <= 3 and 1.50 <= o <= 1.65
    assert len({l["fixture_id"] for l in legs}) == len(legs)


def test_karisik_range():
    import numpy as np
    legs = build_karisik(_pool(), C)
    o = np.prod([l["odds"] for l in legs])
    assert 8 <= o <= 10 and len({l["fixture_id"] for l in legs}) == len(legs)


def test_korner_and_surpriz():
    assert len(build_korner(_pool())) == 4
    s = build_surpriz(_pool())
    assert len(s) == 6 and all(l["market"] == "GOL6" for l in s)
    assert s[0]["prob"] >= 0.05


def test_p_at_least():
    from src.coupons import p_at_least
    assert abs(p_at_least([0.5, 0.5], 1) - 0.75) < 1e-12
    assert abs(p_at_least([0.1] * 6, 3) - 0.01585) < 1e-4
