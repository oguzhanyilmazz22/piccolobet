"""Bulut için veritabanını küçült: yeniden üretilebilen tabloları (matches, base_predictions) boşaltır.
Canlı geçmiş (fixtures, odds_snapshots, predictions, special_predictions) korunur.

python -m src.maintenance compact
"""
from __future__ import annotations

import sys

from sqlalchemy import text

from src.db import engine


def compact():
    with engine().begin() as c:
        c.execute(text("DELETE FROM matches"))
        c.execute(text("DELETE FROM base_predictions"))
        c.execute(text("DROP TABLE IF EXISTS _matches_tmp"))
    with engine().connect() as c:
        c.execution_options(isolation_level="AUTOCOMMIT").execute(text("VACUUM"))


if __name__ == "__main__":
    if sys.argv[1:] == ["compact"]:
        compact()
        print("sıkıştırıldı")
