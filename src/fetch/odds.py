"""Oran snapshot'ları: ilk görülen oran = açılış, en son = güncel."""
from __future__ import annotations

import pandas as pd

from src.db import engine


def odds_for(fixture_ids: list[str]) -> tuple[dict, dict]:
    """(açılış, güncel) -> {fixture_id: {market: {outcome: oran}}}"""
    if not fixture_ids:
        return {}, {}
    q = "SELECT * FROM odds_snapshots WHERE fixture_id IN (%s)" % ",".join(f"'{f.replace(chr(39), chr(39)*2)}'" for f in fixture_ids)
    df = pd.read_sql(q, engine())
    if df.empty:
        return {}, {}
    df = df.sort_values("taken_at")
    first = df.groupby(["fixture_id", "market", "outcome"]).first()["odds"]
    last = df.groupby(["fixture_id", "market", "outcome"]).last()["odds"]

    def nest(s):
        out: dict = {}
        for (f, m, o), v in s.items():
            out.setdefault(f, {}).setdefault(m, {})[o] = float(v)
        return out
    return nest(first), nest(last)


def take_snapshot():
    """Gün içi ek snapshot (oran hareketi için). Maça ~2 saatten az kalanlar atlanmaz ama
    açılış zaten ilk kayıttır; güncel oran en son kayıttır."""
    from src.fetch.fixtures import fetch_today
    return fetch_today()
