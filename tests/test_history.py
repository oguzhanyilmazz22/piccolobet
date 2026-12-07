import pandas as pd

from src.fetch.history import _drop_shifted_duplicates
from src.teams import TeamMatcher


def test_shifted_duplicate_dropped_and_score_filled():
    df = pd.DataFrame([
        # football-data: skor henüz yok, doğru tarih
        {"league": "PL", "date": "2026-12-06", "home": "Tottenham", "away": "Arsenal", "fthg": None, "ftag": None, "_prio": 0},
        # wikipedia/fikstür: tarih 1 gün kaymış, skor var
        {"league": "PL", "date": "2026-12-05", "home": "Tottenham", "away": "Arsenal", "fthg": 1, "ftag": 1, "_prio": 2},
        # aynı eşleşme aylar sonra (ör. İskoçya'da tekrar maç) — atılmamalı
        {"league": "PL", "date": "2027-03-01", "home": "Tottenham", "away": "Arsenal", "fthg": 2, "ftag": 0, "_prio": 2},
    ])
    out = _drop_shifted_duplicates(df)
    assert len(out) == 2
    fd = out[out["_prio"] == 0].iloc[0]
    assert fd["fthg"] == 1 and fd["ftag"] == 1 and fd["date"] == "2026-12-06"
    assert (out["date"] == "2027-03-01").any()


def test_strict_match_no_fuzzy_cross_league():
    m = TeamMatcher({"Championship": ["Bristol City"], "League One": ["Bristol Rvs"]})
    assert m.match("Championship", "Bristol City", strict=True) == "Bristol City"
    assert m.match("League One", "Bristol City", strict=True) is None   # benzer ad başka lige kaymasın
