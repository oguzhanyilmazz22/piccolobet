"""Geçmiş verisi olmayan ligler için veri toplama (TFF 1. Lig, TFF 2. Lig, Suudi Pro Lig).

Bu liglerde TAHMİN YAPILMAZ. Bülten + oran snapshot'ları zaten fixtures / odds_snapshots tablolarına
yazılır; burada biten maçların skorları Wikipedia sonuç matrisinden işlenir. Yeterli sayıda sonuçlu
maç birikince (config: veri_toplama.min_mac) lig modele alınabilir.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.config import get_logger, load_config
from src.db import engine, execute
from src.leagues import COLLECT_LEAGUES

log = get_logger("collect")


def settle_collect() -> int:
    from src.fetch.history import season_start_year
    from src.fetch.results_wiki import fetch_league
    from src.teams import TeamMatcher
    today = datetime.now().strftime("%Y-%m-%d")
    pend = pd.read_sql("SELECT fixture_id, league, date, home, away FROM fixtures WHERE status='NS' AND date < :t "
                       "AND league IN (%s)" % ",".join(f"'{k}'" for k in COLLECT_LEAGUES), engine(), params={"t": today})
    if pend.empty:
        return 0
    n = 0
    for lg, g in pend.groupby("league"):
        try:
            res, _ = fetch_league(lg, season_start_year())
        except Exception as e:
            log.warning("Veri toplama sonuçları alınamadı %s: %s", lg, e)
            continue
        if not res:
            continue
        # Wikipedia adlarını bilinen (kanonik) kabul edip Nesine adlarını onlara eşle
        m = TeamMatcher({lg: sorted({x for r in res for x in r[:2]})})
        score = {(h, a): (g1, g2) for h, a, g1, g2 in res}
        for r in g.itertuples():
            h, a = m.match(lg, r.home, cutoff=0.8), m.match(lg, r.away, cutoff=0.8)
            if (h, a) in score:
                g1, g2 = score[(h, a)]
                execute("UPDATE fixtures SET status='FT', fthg=:a, ftag=:b WHERE fixture_id=:f",
                        {"a": g1, "b": g2, "f": r.fixture_id})
                n += 1
    if n:
        log.info("Veri toplanan liglerde sonuçlanan maç: %d", n)
    return n


def progress() -> dict[str, dict]:
    """Her veri toplanan lig için: toplanan maç, sonuçlu + oranlı maç, hedef."""
    target = (load_config().get("veri_toplama", {}) or {}).get("min_mac", 300)
    df = pd.read_sql("""SELECT f.league, f.fixture_id, f.status,
                        EXISTS(SELECT 1 FROM odds_snapshots o WHERE o.fixture_id=f.fixture_id AND o.market='MS') AS has_odds
                        FROM fixtures f WHERE f.league IN (%s)""" % ",".join(f"'{k}'" for k in COLLECT_LEAGUES), engine())
    out = {}
    for lg in COLLECT_LEAGUES:
        d = df[df["league"] == lg]
        done = int(((d["status"] == "FT") & (d["has_odds"] == 1)).sum())
        out[lg] = {"toplanan": int(len(d)), "hazir": done, "hedef": target}
    return out
