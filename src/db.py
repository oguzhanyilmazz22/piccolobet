"""SQLite veritabanı: tablo şemaları ve yardımcılar."""
from __future__ import annotations

from sqlalchemy import create_engine, text

from src.config import DB_PATH

_engine = None

SCHEMA = [
    # Geçmiş maçlar (football-data.co.uk). o_* = açılış (maç öncesi ilk toplanan), c_* = kapanış
    """CREATE TABLE IF NOT EXISTS matches (
        match_id TEXT PRIMARY KEY, league TEXT, season TEXT, date TEXT, time TEXT,
        home TEXT, away TEXT, fthg INTEGER, ftag INTEGER,
        o_h REAL, o_d REAL, o_a REAL, c_h REAL, c_d REAL, c_a REAL,
        o_over25 REAL, o_under25 REAL, c_over25 REAL, c_under25 REAL,
        source TEXT, hc INTEGER, ac INTEGER, hthg INTEGER, htag INTEGER)""",
    "CREATE INDEX IF NOT EXISTS ix_matches_date ON matches(date)",
    # Günlük bülten
    """CREATE TABLE IF NOT EXISTS fixtures (
        fixture_id TEXT PRIMARY KEY, source TEXT, ext_id TEXT, league TEXT, date TEXT, time TEXT,
        kickoff_utc TEXT, home TEXT, away TEXT, home_fd TEXT, away_fd TEXT,
        status TEXT, fthg INTEGER, ftag INTEGER)""",
    # Oran anlık görüntüleri (ilk görülen = açılış)
    """CREATE TABLE IF NOT EXISTS odds_snapshots (
        fixture_id TEXT, taken_at TEXT, source TEXT, market TEXT, outcome TEXT, odds REAL)""",
    "CREATE INDEX IF NOT EXISTS ix_odds_fix ON odds_snapshots(fixture_id)",
    # Canlı tahminler
    """CREATE TABLE IF NOT EXISTS predictions (
        run_date TEXT, fixture_id TEXT, league TEXT, kickoff TEXT, home TEXT, away TEXT,
        market TEXT, outcome TEXT, is_pick INTEGER, prob REAL,
        p_dc REAL, p_odds REAL, p_sim REAL, sim_n INTEGER,
        open_odds REAL, cur_odds REAL, value REAL, agreement TEXT,
        hit INTEGER, settled_at TEXT,
        PRIMARY KEY (fixture_id, market, outcome))""",
    # Özel bahis tahminleri (korner, iki yarıda KG, 6+ gol)
    """CREATE TABLE IF NOT EXISTS special_predictions (
        run_date TEXT, fixture_id TEXT, league TEXT, kickoff TEXT, home TEXT, away TEXT,
        kind TEXT, selection TEXT, prob REAL, odds REAL, value REAL, extra TEXT,
        hit INTEGER, settled_at TEXT, PRIMARY KEY (fixture_id, kind, selection))""",
    # Backtest temel model tahminleri
    """CREATE TABLE IF NOT EXISTS base_predictions (
        match_id TEXT, date TEXT, league TEXT, market TEXT, outcome TEXT,
        p_dc REAL, p_odds REAL, p_sim REAL, sim_n INTEGER, odds REAL, hit INTEGER,
        PRIMARY KEY (match_id, market, outcome))""",
]


MIGRATIONS = {"matches": {"hc": "INTEGER", "ac": "INTEGER", "hthg": "INTEGER", "htag": "INTEGER"},
              "fixtures": {"veri_notu": "TEXT"}}   # veri_notu: tahmin yapılmadıysa gerekçesi


def engine():
    global _engine
    if _engine is None:
        _engine = create_engine(f"sqlite:///{DB_PATH}")
        with _engine.begin() as c:
            for s in SCHEMA:
                c.execute(text(s))
            for tbl, cols in MIGRATIONS.items():
                have = {r[1] for r in c.execute(text(f"PRAGMA table_info({tbl})"))}
                for col, typ in cols.items():
                    if col not in have:
                        c.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {typ}"))
    return _engine


def execute(sql: str, params=None):
    with engine().begin() as c:
        return c.execute(text(sql), params or {})
