import json
from datetime import datetime

import pandas as pd
import pytest
from sqlalchemy import create_engine

import src.db as db


@pytest.fixture
def tmpdb(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    yield db


def test_system_payout():
    from src.virtual.kasa import system_payout
    legs = [{"odds": o} for o in (10, 10, 10, 10, 10, 10)]
    assert system_payout(legs, [0, 0, 1, 1, 0, 0], 2) == 0           # 2 tutan: sistem 3+ ödemez
    assert system_payout(legs, [1, 1, 1, 0, 0, 0], 2) == 2 * 1000     # tek 3'lü kombinasyon
    p4 = system_payout(legs, [1, 1, 1, 1, 0, 0], 2)
    assert p4 == 4 * 2 * 1000 + 2 * 10000                              # 4 adet 3'lü + 1 adet 4'lü


def _insert_pred(fid, hit, odds=1.25, prob=0.85, market="CS", outcome="1X", day="2026-12-06", time="13:00"):
    db.execute("INSERT INTO fixtures (fixture_id, league, date, time, home, away, home_fd, away_fd) "
               "VALUES (:f,'L',:d,:t,'A','B','A','B')", {"f": fid, "d": day, "t": time})
    db.execute("INSERT INTO predictions (run_date, fixture_id, league, home, away, market, outcome, is_pick, prob, cur_odds, hit) "
               "VALUES (:d,:f,'L','A','B',:m,:o,1,:p,:c,:h)", {"d": day, "f": fid, "m": market, "o": outcome, "p": prob,
                                                                "c": odds, "h": hit})


def test_seans_chain_and_reset(tmpdb):
    from src.virtual import kasa
    # 13:00'te iki maç (1.25 x 1.25 = 1.5625), 17:00'de iki maç
    _insert_pred("f1", None, time="13:00"); _insert_pred("f2", None, time="13:30")
    _insert_pred("f3", None, time="17:00"); _insert_pred("f4", None, time="17:15")
    kasa.create_daily("2026-12-06", datetime(2026, 12, 6, 12, 0))
    cps = pd.read_sql("SELECT * FROM v_coupons ORDER BY seq", db.engine())
    assert list(cps["kasa"]) == ["seans", "seans"]
    assert cps["start_time"].tolist() == ["13:00", "17:00"]
    assert all(cps["total_odds"] >= 1.5)
    # 1. kupon kazanır, 2. kupon kaybeder
    for f, h in (("f1", 1), ("f2", 1), ("f3", 1), ("f4", 0)):
        db.execute("UPDATE predictions SET hit=:h WHERE fixture_id=:f", {"h": h, "f": f})
    kasa.settle()
    cps = pd.read_sql("SELECT * FROM v_coupons ORDER BY seq", db.engine())
    assert cps["status"].tolist() == ["kazandı", "kaybetti"]
    assert abs(cps["bank_after"].iloc[0] - 1000 * 1.5625) < 1e-6
    assert cps["stake"].iloc[1] == pytest.approx(1562.5)            # tüm kasa devretti
    assert cps["bank_after"].iloc[1] == 0
    s = kasa.summary()["seans"]
    assert s["n"] == 2 and s["won"] == 1
