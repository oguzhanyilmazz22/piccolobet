"""Editör köşesi (HamburgerBet/Beco Tahminleri): editörün Google Form ile girdiği seçimler.

Form yanıtlarının kod sütunu hariç kopyası (Google E-Tablolar, 'Web'de yayınla' -> CSV) okunur.
Her seçim bültendeki maçla eşleştirilir; aynı seçim için Nesine oranı, modelimizin olasılığı ve
değer eklenir; maç bitince tuttu/tutmadı işlenir.
"""
from __future__ import annotations

import difflib
import io
import re

import pandas as pd
import requests
from sqlalchemy import text

from src.config import get_logger, load_config
from src.db import engine, execute
from src.teams import norm

log = get_logger("editor")
SCHEMA = """CREATE TABLE IF NOT EXISTS editor_picks (
    pick_id TEXT PRIMARY KEY, submitted TEXT, match_text TEXT, match_date TEXT, market_label TEXT, selection TEXT,
    comment TEXT, fixture_id TEXT, market TEXT, outcome TEXT, src TEXT, odds REAL, model_prob REAL, hit INTEGER)"""

MARKET_MAP = {"maç sonucu": "MS", "mac sonucu": "MS", "çifte şans": "CS", "cifte sans": "CS", "karşılıklı gol": "KG",
              "karsilikli gol": "KG", "1.5 gol": "O15", "2.5 gol": "O25", "3.5 gol": "O35", "korner": "KORNER",
              "iy/ms": "IYMS", "i̇y/ms": "IYMS"}


def _cfg():
    c = load_config().get("editor", {}) or {}
    return {"name": c.get("ad", "Editör"), "url": c.get("csv_url")}


def _ensure():
    with engine().begin() as c:
        c.execute(text(SCHEMA))


def normalize_selection(market: str, sel: str) -> str | None:
    s = (sel or "").strip()
    low = norm(s)
    if market == "MS":
        m = {"1": "1", "x": "X", "0": "X", "2": "2", "ms 1": "1", "ms x": "X", "ms 2": "2", "ms 0": "X"}
        return m.get(low)
    if market == "CS":
        low = low.replace(" ", "").replace("-", "").replace("0", "x")
        return {"1x": "1X", "x1": "1X", "12": "12", "21": "12", "x2": "X2", "2x": "X2"}.get(low)
    if market == "KG":
        return "Var" if "var" in low else ("Yok" if "yok" in low else None)
    if market in ("O15", "O25", "O35"):
        return "Üst" if ("ust" in low or "over" in low) else ("Alt" if ("alt" in low or "under" in low) else None)
    if market == "KORNER":
        side = "Üst" if ("ust" in low or "over" in low) else ("Alt" if ("alt" in low or "under" in low) else None)
        line = re.search(r"(\d+(?:[.,]\d)?)", s)
        if not side or not line:
            return None
        v = float(line.group(1).replace(",", "."))
        if v == int(v):
            v += 0.5
        return f"{side} {v:.1f}"
    if market == "IYMS":
        m = re.match(r"^\s*([12xX0])\s*[/\-]\s*([12xX0])\s*$", s)
        if not m:
            return None
        f = lambda c: "X" if c in "xX0" else c
        return f"{f(m.group(1))}/{f(m.group(2))}"
    return None


def _split_teams(t: str) -> tuple[str, str] | None:
    parts = re.split(r"\s+[-–—]\s+|\s+vs\.?\s+|\s*[-–—]\s*", (t or "").strip(), maxsplit=1)
    return (parts[0], parts[1]) if len(parts) == 2 else None


def _parse_date(s: str) -> str | None:
    s = (s or "").strip()
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return pd.to_datetime(s, format=fmt).strftime("%Y-%m-%d")
        except Exception:
            pass
    try:
        return pd.to_datetime(s, dayfirst=True).strftime("%Y-%m-%d")
    except Exception:
        return None


def match_fixture(match_text: str, date: str) -> str | None:
    """Editörün yazdığı 'Ev - Deplasman' metnini o tarihteki (±1 gün) bülten maçına eşle."""
    teams = _split_teams(match_text)
    if not teams or not date:
        return None
    lo = (pd.Timestamp(date) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    hi = (pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    fx = pd.read_sql("SELECT fixture_id, home, away, home_fd, away_fd FROM fixtures WHERE date BETWEEN :a AND :b",
                     engine(), params={"a": lo, "b": hi})
    best, best_s = None, 0.0
    h, a = norm(teams[0]), norm(teams[1])
    for r in fx.itertuples():
        sh = max(difflib.SequenceMatcher(None, h, norm(x or "")).ratio() for x in (r.home, r.home_fd))
        sa = max(difflib.SequenceMatcher(None, a, norm(x or "")).ratio() for x in (r.away, r.away_fd))
        s = min(sh, sa)
        if s > best_s:
            best, best_s = r.fixture_id, s
    return best if best_s >= 0.6 else None


def _lookup(fixture_id: str, market: str, outcome: str) -> tuple[str, float | None, float | None]:
    """(kaynak, oran, model olasılığı)"""
    eng = engine()
    if market in ("KORNER", "IYMS"):
        r = pd.read_sql("SELECT odds, prob FROM special_predictions WHERE fixture_id=:f AND kind=:k AND selection=:s",
                        eng, params={"f": fixture_id, "k": market, "s": outcome})
        src = "S"
        snap_m = {"KORNER": "CRN", "IYMS": "IYMS"}[market]
    else:
        r = pd.read_sql("SELECT cur_odds AS odds, prob FROM predictions WHERE fixture_id=:f AND market=:m AND outcome=:o",
                        eng, params={"f": fixture_id, "m": market, "o": outcome})
        src, snap_m = "P", market
    odds = float(r["odds"].iloc[0]) if len(r) and pd.notna(r["odds"].iloc[0]) else None
    prob = float(r["prob"].iloc[0]) if len(r) and pd.notna(r["prob"].iloc[0]) else None
    if odds is None:
        o = pd.read_sql("SELECT odds FROM odds_snapshots WHERE fixture_id=:f AND market=:m AND outcome=:o "
                        "ORDER BY taken_at DESC LIMIT 1", eng, params={"f": fixture_id, "m": snap_m, "o": outcome})
        odds = float(o["odds"].iloc[0]) if len(o) else None
    return src, odds, prob


def _settle(fixture_id: str, market: str, outcome: str) -> int | None:
    from src.models.markets.base import get_markets
    from src.models.specials_live import settle as sp_settle
    f = pd.read_sql("SELECT league, date, home_fd, away_fd, status FROM fixtures WHERE fixture_id=:f", engine(),
                    params={"f": fixture_id})
    if f.empty:
        return None
    f = f.iloc[0]
    m = pd.read_sql("SELECT * FROM matches WHERE league=:l AND home=:h AND away=:a AND fthg IS NOT NULL", engine(),
                    params={"l": f.league, "h": f.home_fd, "a": f.away_fd})
    if m.empty:
        return None
    m = m.assign(dd=(pd.to_datetime(m["date"]) - pd.Timestamp(f.date)).dt.days.abs()).sort_values("dd")
    if m["dd"].iloc[0] > 2:
        return None
    r = m.iloc[0]
    if market in ("KORNER", "IYMS"):
        return sp_settle(outcome, market, r)
    mk = get_markets([market])
    return int(mk[0].settle((int(r.fthg), int(r.ftag)))[outcome]) if mk else None


def sync() -> int:
    """Formdaki seçimleri oku, eşleştir, oran/model/sonuç ekle."""
    _ensure()
    c = _cfg()
    if not c["url"]:
        return 0
    try:
        r = requests.get(c["url"], timeout=30, headers={"User-Agent": "futbol-ajan/1.0"})
        r.raise_for_status()
        df = pd.read_csv(io.BytesIO(r.content), dtype=str).fillna("")
    except Exception as e:
        log.warning("Editör seçimleri okunamadı: %s", e)
        return 0
    if df.empty:
        return 0
    cols = list(df.columns)   # Zaman damgası, Maç, Maç tarihi, Bahis türü, Seçim, Kısa yorum
    n = 0
    for row in df.itertuples(index=False):
        ts, match_text, mdate, mlabel, sel = row[0], row[1], row[2], row[3], row[4]
        comment = row[5] if len(cols) > 5 else ""
        if not ts or not match_text:
            continue
        pid = f"{ts}|{match_text}|{mlabel}|{sel}"
        date = _parse_date(mdate)
        market = MARKET_MAP.get(mlabel.strip().lower().replace("i̇", "i"), MARKET_MAP.get(mlabel.strip().lower()))
        outcome = normalize_selection(market, sel) if market else None
        old = pd.read_sql("SELECT fixture_id, hit FROM editor_picks WHERE pick_id=:p", engine(), params={"p": pid})
        if len(old) and pd.notna(old["hit"].iloc[0]):
            continue   # sonuçlanmış seçim değişmez
        fid = old["fixture_id"].iloc[0] if len(old) and old["fixture_id"].iloc[0] else match_fixture(match_text, date)
        src = odds = prob = hit = None
        if fid and market and outcome:
            src, odds, prob = _lookup(fid, market, outcome)
            hit = _settle(fid, market, outcome)
        execute("""INSERT OR REPLACE INTO editor_picks (pick_id, submitted, match_text, match_date, market_label, selection,
                   comment, fixture_id, market, outcome, src, odds, model_prob, hit) VALUES (:p,:ts,:mt,:d,:ml,:s,:c,:f,:m,:o,
                   :src,:odds,:prob,:hit)""",
                {"p": pid, "ts": ts, "mt": match_text, "d": date, "ml": mlabel, "s": sel, "c": comment, "f": fid,
                 "m": market, "o": outcome, "src": src, "odds": odds, "prob": prob, "hit": hit})
        n += 1
    log.info("Editör seçimleri güncellendi: %d", n)
    return n


def load(days: int = 30) -> pd.DataFrame:
    _ensure()
    cut = (pd.Timestamp.today().normalize() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    return pd.read_sql("""SELECT e.*, f.time, f.home, f.away, f.league, f.fthg, f.ftag, f.status FROM editor_picks e
                          LEFT JOIN fixtures f USING(fixture_id) WHERE COALESCE(e.match_date, '9999') >= :c
                          ORDER BY e.match_date DESC, f.time""", engine(), params={"c": cut})
