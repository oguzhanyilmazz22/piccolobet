"""Biten maçların skorlarını tahminlere işler (tuttu / tutmadı).

Skorlar geçmiş veri güncellemesinden (Wikipedia sonuç matrisi + TFF + football-data) gelir.
Tarih kaymalarına karşı aynı lig + takımlar için ±2 gün aranır.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.config import get_logger, load_config
from src.db import engine, execute
from src.models.markets.base import get_markets

log = get_logger("results")


def settle_predictions() -> int:
    cfg = load_config()
    markets = {m.code: m for m in get_markets(cfg["markets"])}
    pend = pd.read_sql("SELECT DISTINCT p.fixture_id, f.league, f.date, f.home_fd, f.away_fd FROM predictions p "
                       "JOIN fixtures f ON f.fixture_id=p.fixture_id WHERE p.hit IS NULL", engine())
    if pend.empty:
        return 0
    res = pd.read_sql("SELECT league, date, home, away, fthg, ftag FROM matches WHERE fthg IS NOT NULL "
                      "AND date >= :d", engine(), params={"d": (pd.Timestamp(pend["date"].min()) - pd.Timedelta(days=3)).strftime("%Y-%m-%d")})
    n = 0
    now = datetime.now().isoformat(timespec="seconds")
    for r in pend.itertuples():
        c = res[(res.league == r.league) & (res.home == r.home_fd) & (res.away == r.away_fd)]
        if c.empty:
            continue
        c = c.assign(dd=(pd.to_datetime(c.date) - pd.Timestamp(r.date)).dt.days.abs())
        c = c[c.dd <= 2].sort_values("dd")
        if c.empty:
            continue
        g1, g2 = int(c.iloc[0].fthg), int(c.iloc[0].ftag)
        execute("UPDATE fixtures SET status='FT', fthg=:a, ftag=:b WHERE fixture_id=:f", {"a": g1, "b": g2, "f": r.fixture_id})
        rows = pd.read_sql("SELECT market, outcome FROM predictions WHERE fixture_id=:f", engine(), params={"f": r.fixture_id})
        for p in rows.itertuples():
            m = markets.get(p.market)
            if m is None:
                continue
            hit = int(m.settle((g1, g2))[p.outcome])
            execute("UPDATE predictions SET hit=:h, settled_at=:t WHERE fixture_id=:f AND market=:m AND outcome=:o",
                    {"h": hit, "t": now, "f": r.fixture_id, "m": p.market, "o": p.outcome})
        n += 1
    log.info("Sonuçlandırılan maç: %d", n)
    mark_postponed()
    settle_specials()
    return n


def mark_postponed() -> int:
    """Tarihi geçmiş ve Wikipedia'da ertelendi görünen maçları 'ERT' olarak işaretle."""
    from src.fetch.history import season_start_year
    from src.fetch.results_wiki import postponed
    from src.teams import TeamMatcher
    today = datetime.now().strftime("%Y-%m-%d")
    pend = pd.read_sql("SELECT fixture_id, league, home_fd, away_fd FROM fixtures WHERE status='NS' AND date < :t",
                       engine(), params={"t": today})
    if pend.empty:
        return 0
    known = pd.read_sql("SELECT league, home FROM matches", engine()).groupby("league")["home"].apply(lambda s: sorted(set(s))).to_dict()
    m = TeamMatcher(known)
    n = 0
    for lg, g in pend.groupby("league"):
        try:
            pp = {(m.match(lg, h, add_new=True), m.match(lg, a, add_new=True)) for h, a in postponed(lg, season_start_year())}
        except Exception as e:
            log.warning("Erteleme bilgisi alınamadı %s: %s", lg, e)
            continue
        for r in g.itertuples():
            if (r.home_fd, r.away_fd) in pp:
                execute("UPDATE fixtures SET status='ERT' WHERE fixture_id=:f", {"f": r.fixture_id})
                n += 1
    if n:
        log.info("Ertelenen maç: %d", n)
    return n


def settle_specials() -> int:
    from src.models.specials_live import settle
    pend = pd.read_sql("SELECT s.fixture_id, s.kind, s.selection, f.league, f.date, f.home_fd, f.away_fd "
                       "FROM special_predictions s JOIN fixtures f ON f.fixture_id=s.fixture_id WHERE s.hit IS NULL",
                       engine())
    if pend.empty:
        return 0
    res = pd.read_sql("SELECT * FROM matches WHERE fthg IS NOT NULL AND date >= :d", engine(),
                      params={"d": (pd.Timestamp(pend["date"].min()) - pd.Timedelta(days=3)).strftime("%Y-%m-%d")})
    n = 0
    now = datetime.now().isoformat(timespec="seconds")
    for r in pend.itertuples():
        c = res[(res.league == r.league) & (res.home == r.home_fd) & (res.away == r.away_fd)]
        c = c[(pd.to_datetime(c.date) - pd.Timestamp(r.date)).dt.days.abs() <= 2]
        if c.empty:
            continue
        hit = settle(r.selection, r.kind, c.iloc[0])
        if hit is None:
            continue
        execute("UPDATE special_predictions SET hit=:h, settled_at=:t WHERE fixture_id=:f AND kind=:k AND selection=:s",
                {"h": hit, "t": now, "f": r.fixture_id, "k": r.kind, "s": r.selection})
        n += 1
    return n
