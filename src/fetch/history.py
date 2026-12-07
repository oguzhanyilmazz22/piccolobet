"""Geçmiş maç + oran verisi.

Kaynaklar (hepsi ücretsiz, açık lisanslı):
  1. xgabora/Club-Football-Match-Data (MIT) — football-data.co.uk kaynaklı; sonuçlar +
     maç öncesi (açılış) 1X2 ve 2.5 Alt/Üst oranları. 2000'den bugüne.
  2. openfootball/football.json (CC0) — güncel sezon sonuçları (oran yok), 8 lig.
  3. omercagatay/superlig-2026-27-simulator (MIT) — TFF'den güncel Süper Lig sonuçları.
"""
from __future__ import annotations

import io
from datetime import date

import pandas as pd
import requests

from src.config import HIST, get_logger, load_config
from src.db import engine, execute
from src.leagues import FD_TO_LEAGUE, LEAGUES
from src.teams import TeamMatcher

log = get_logger("history")

XGABORA_URL = "https://raw.githubusercontent.com/xgabora/Club-Football-Match-Data-2000-2025/main/data/Matches.csv"
OPENFOOTBALL_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{code}.json"
SUPERLIG_URL = "https://raw.githubusercontent.com/omercagatay/superlig-2026-27-simulator/main/data/fixtures_{season}.json"
UA = {"User-Agent": "futbol-ajan/1.0 (kisisel istatistik projesi)"}


def season_start_year(d: date | None = None) -> int:
    d = d or date.today()
    return d.year if d.month >= 7 else d.year - 1


def season_label(y: int) -> str:
    return f"{y % 100:02d}{(y + 1) % 100:02d}"


def _get(url: str, cache_name: str, max_age_hours: float = 12) -> bytes | None:
    """İndir; hata olursa önbellekteki dosyayla devam et."""
    import time
    path = HIST / cache_name
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600:
        return path.read_bytes()
    try:
        r = requests.get(url, timeout=120, headers=UA)
        r.raise_for_status()
        path.write_bytes(r.content)
        return r.content
    except Exception as e:
        log.warning("İndirilemedi (%s): %s — önbellek kullanılacak", url, e)
        return path.read_bytes() if path.exists() else None


def load_xgabora(first_season: int) -> pd.DataFrame:
    raw = _get(XGABORA_URL, "xgabora_matches.csv", max_age_hours=24 * 3)
    if raw is None:
        return pd.DataFrame()
    m = pd.read_csv(io.BytesIO(raw), low_memory=False)
    m = m[m["Division"].isin(FD_TO_LEAGUE)]
    d = pd.to_datetime(m["MatchDate"], errors="coerce")
    sy = d.dt.year.where(d.dt.month >= 7, d.dt.year - 1)
    m = m[sy >= first_season].copy()
    d = pd.to_datetime(m["MatchDate"])
    sy = d.dt.year.where(d.dt.month >= 7, d.dt.year - 1)
    out = pd.DataFrame({
        "league": m["Division"].map(FD_TO_LEAGUE),
        "season": sy.map(season_label),
        "date": d.dt.strftime("%Y-%m-%d"),
        # xgabora saatleri CET-1 (=UTC) — İstanbul için +3
        "time": (pd.to_datetime(m["MatchTime"], format="%H:%M:%S", errors="coerce")
                 + pd.Timedelta(hours=3)).dt.strftime("%H:%M"),
        "home": m["HomeTeam"].str.strip(),
        "away": m["AwayTeam"].str.strip(),
        "fthg": pd.to_numeric(m["FTHome"], errors="coerce"),
        "ftag": pd.to_numeric(m["FTAway"], errors="coerce"),
        "o_h": pd.to_numeric(m["OddHome"], errors="coerce"),
        "o_d": pd.to_numeric(m["OddDraw"], errors="coerce"),
        "o_a": pd.to_numeric(m["OddAway"], errors="coerce"),
        "o_over25": pd.to_numeric(m["Over25"], errors="coerce"),
        "o_under25": pd.to_numeric(m["Under25"], errors="coerce"),
        "hc": pd.to_numeric(m["HomeCorners"], errors="coerce"),
        "ac": pd.to_numeric(m["AwayCorners"], errors="coerce"),
        "hthg": pd.to_numeric(m["HTHome"], errors="coerce"),
        "htag": pd.to_numeric(m["HTAway"], errors="coerce"),
        "source": "xgabora/football-data",
        "_prio": 1,
    })
    return out


FD_URL = "https://www.football-data.co.uk/mmz4281/{season}/{code}.csv"


def footballdata_reachable() -> bool:
    try:
        return requests.head("https://www.football-data.co.uk/", timeout=6, headers=UA).status_code < 500
    except Exception:
        return False


def _num(df, cols):
    s = pd.Series(float("nan"), index=df.index)
    for c in cols:
        if c in df.columns:
            s = s.fillna(pd.to_numeric(df[c], errors="coerce"))
    return s


def load_footballdata(leagues: list[str], seasons: list[int]) -> pd.DataFrame:
    """football-data.co.uk doğrudan (Türkiye'den engelli; bulutta/yurt dışında çalışır).
    Güncel sezonun skor, korner, ilk yarı ve oranlarını verir."""
    if not footballdata_reachable():
        log.info("football-data.co.uk erişilemiyor — açık kaynak yedeklerle devam")
        return pd.DataFrame()
    frames = []
    for lg in leagues:
        code = LEAGUES[lg]["fd"]
        for y in seasons:
            raw = _get(FD_URL.format(season=season_label(y), code=code), f"fd_{code}_{season_label(y)}.csv", 6)
            if not raw:
                continue
            try:
                df = pd.read_csv(io.BytesIO(raw), encoding="latin-1", on_bad_lines="skip").dropna(subset=["HomeTeam", "Date"])
            except Exception as e:
                log.warning("football-data ayrıştırılamadı %s %s: %s", code, y, e)
                continue
            d = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
            frames.append(pd.DataFrame({
                "league": lg, "season": season_label(y), "date": d.dt.strftime("%Y-%m-%d"),
                "time": (pd.to_datetime(df["Time"], format="%H:%M", errors="coerce") + pd.Timedelta(hours=2)).dt.strftime("%H:%M")
                if "Time" in df else None,  # football-data saatleri İngiltere saati (kışın UTC)
                "home": df["HomeTeam"].str.strip(), "away": df["AwayTeam"].str.strip(),
                "fthg": _num(df, ["FTHG"]), "ftag": _num(df, ["FTAG"]),
                "o_h": _num(df, ["B365H", "AvgH", "PSH"]), "o_d": _num(df, ["B365D", "AvgD", "PSD"]),
                "o_a": _num(df, ["B365A", "AvgA", "PSA"]),
                "o_over25": _num(df, ["B365>2.5", "Avg>2.5", "P>2.5"]), "o_under25": _num(df, ["B365<2.5", "Avg<2.5", "P<2.5"]),
                "hc": _num(df, ["HC"]), "ac": _num(df, ["AC"]), "hthg": _num(df, ["HTHG"]), "htag": _num(df, ["HTAG"]),
                "source": "football-data", "_prio": 0,
            }).dropna(subset=["date"]))
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    log.info("football-data.co.uk: %d maç", len(out))
    return out


OF_CODES = {"Premier League": "en.1", "Championship": "en.2", "La Liga": "es.1", "Serie A": "it.1",
            "Bundesliga": "de.1", "Ligue 1": "fr.1", "Eredivisie": "nl.1", "Primeira Liga": "pt.1"}


def _schedule(lg: str, y: int, matcher: TeamMatcher) -> list[dict]:
    """Güncel sezon fikstürü (tarih/saat) + varsa skor: openfootball veya TFF (Süper Lig)."""
    import json
    rows = []
    if lg in OF_CODES:
        s = f"{y}-{(y + 1) % 100:02d}"
        raw = _get(OPENFOOTBALL_URL.format(season=s, code=OF_CODES[lg]), f"of_{OF_CODES[lg]}_{s}.json")
        for mt in (json.loads(raw).get("matches", []) if raw else []):
            sc = mt.get("score")
            ft = sc.get("ft") if isinstance(sc, dict) else None  # liste biçimli skorlar güvenilmez
            rows.append({"date": mt["date"], "time": mt.get("time"), "home": mt["team1"], "away": mt["team2"],
                         "fthg": ft[0] if ft else None, "ftag": ft[1] if ft else None})
    elif lg == "Süper Lig":
        s = f"{y}_{(y + 1) % 100:02d}"
        raw = _get(SUPERLIG_URL.format(season=s), f"superlig_{s}.json")
        for mt in (json.loads(raw) if raw else []):
            rows.append({"date": mt["date"], "time": mt.get("kickoff"), "home": mt["home"], "away": mt["away"],
                         "fthg": mt.get("home_score"), "ftag": mt.get("away_score")})
    for r in rows:
        r["home"] = matcher.match(lg, r["home"], add_new=True)
        r["away"] = matcher.match(lg, r["away"], add_new=True)
    return rows


def load_current_results(leagues: list[str], matcher: TeamMatcher) -> pd.DataFrame:
    """Güncel sezon: fikstür (openfootball/TFF) + skorlar (TFF / Wikipedia sonuç matrisi)."""
    from src.fetch.results_wiki import fetch_league
    y = season_start_year()
    out = []
    for lg in leagues:
        sched = {(r["home"], r["away"]): r for r in _schedule(lg, y, matcher)}
        wiki, upd = fetch_league(lg, y)
        for h, a, g1, g2 in wiki:
            h = matcher.match(lg, h, add_new=True); a = matcher.match(lg, a, add_new=True)
            r = sched.get((h, a))
            if r is None:
                r = {"date": upd or date.today().isoformat(), "time": None, "home": h, "away": a}
                sched[(h, a)] = r
            if r.get("fthg") is None or pd.isna(r.get("fthg")):
                r["fthg"], r["ftag"] = g1, g2
        for r in sched.values():
            out.append({**r, "league": lg, "source": "wikipedia+fikstur", "_prio": 2})
    df = pd.DataFrame(out)
    if not df.empty:
        df["season"] = season_label(y)
        today = date.today().isoformat()
        # gelecekteki maçların skorları olamaz
        df.loc[df["date"] > today, ["fthg", "ftag"]] = None
    return df


def _drop_shifted_duplicates(df: pd.DataFrame, max_days: int = 4) -> pd.DataFrame:
    """Wikipedia/fikstür satırı (öncelik 2), aynı eşleşmenin güçlü kaynaktaki (football-data/xgabora)
    satırından en fazla 4 gün farklı tarihliyse aynı maçtır: skoru eksik güçlü satıra aktarılır, kendisi atılır.
    (Aynı eşleşme bir sezonda tekrar oynansa bile aralarında haftalar vardır.)"""
    if df.empty or "_prio" not in df:
        return df
    df = df.reset_index(drop=True)
    key = df["league"] + "|" + df["home"] + "|" + df["away"]
    weak = df.index[df["_prio"] >= 2]
    strong = df.index[df["_prio"] <= 1]
    if not len(weak) or not len(strong):
        return df
    w = pd.DataFrame({"wi": weak, "k": key[weak].values, "wd": pd.to_datetime(df.loc[weak, "date"]).values})
    s = pd.DataFrame({"si": strong, "k": key[strong].values, "sd": pd.to_datetime(df.loc[strong, "date"]).values})
    m = w.merge(s, on="k")
    m = m[(m["wd"] - m["sd"]).abs().dt.days <= max_days]
    for r in m.itertuples():
        if pd.isna(df.at[r.si, "fthg"]) and pd.notna(df.at[r.wi, "fthg"]):
            df.at[r.si, "fthg"], df.at[r.si, "ftag"] = df.at[r.wi, "fthg"], df.at[r.wi, "ftag"]
    return df.drop(index=m["wi"].unique()).reset_index(drop=True)


def build(first_season: int | None = None) -> pd.DataFrame:
    cfg = load_config()
    y = season_start_year()
    first_season = first_season or (y - cfg["history_seasons"] + 1)
    leagues = cfg["leagues"]
    base = load_xgabora(first_season)
    base = base[base["league"].isin(leagues)]
    known = base.groupby("league")["home"].apply(lambda s: sorted(set(s))).to_dict()
    matcher = TeamMatcher(known)
    fd = load_footballdata(leagues, [y - 1, y])
    cur = load_current_results(leagues, matcher)
    if matcher.unmatched:
        log.warning("Eşleşmeyen takımlar (data/team_aliases.yaml'a eklenebilir): %s", sorted(matcher.unmatched))
    try:   # veri toplanan liglerin biriken maçları (yeterli veriye ulaşınca model bunlarla kurulur)
        from src.fetch.collect import collected_matches
        col = collected_matches()
    except Exception as e:
        log.warning("Veri toplama maçları eklenemedi: %s", e)
        col = pd.DataFrame()
    try:   # UEFA kupaları güncel sezon (Wikipedia) — sonuç işleme ve Elo güncellemesi için
        from src.uefa import current_matches_for_history
        ue = current_matches_for_history()
    except Exception as e:
        log.warning("UEFA maçları eklenemedi: %s", e)
        ue = pd.DataFrame()
    df = pd.concat([fd, base, cur, col, ue], ignore_index=True)
    df = _drop_shifted_duplicates(df)
    df["match_id"] = df["league"] + "|" + df["date"] + "|" + df["home"] + "|" + df["away"]
    # Aynı maç birden çok kaynakta: öncelik football-data > xgabora > wikipedia; eksik alanlar
    # sıradaki kaynaktan doldurulur (groupby.first boş olmayan ilk değeri alır)
    df = df.sort_values(["match_id", "_prio"])
    agg = df.groupby("match_id").first().drop(columns="_prio").reset_index()
    return agg


def load_to_db(df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    cols = ["match_id", "league", "season", "date", "time", "home", "away", "fthg", "ftag",
            "o_h", "o_d", "o_a", "o_over25", "o_under25", "source", "hc", "ac", "hthg", "htag"]
    df = df[cols]
    df.to_sql("_matches_tmp", engine(), if_exists="replace", index=False)
    c = ",".join(cols)
    execute(f"INSERT OR REPLACE INTO matches ({c}) SELECT {c} FROM _matches_tmp")
    execute("DROP TABLE _matches_tmp")
    return len(df)


def update_history() -> int:
    df = build()
    if len(df) > 1000:  # tablo her seferinde kaynaklardan baştan kurulur (eski hatalı satır kalmasın)
        execute("DELETE FROM matches")
    n = load_to_db(df)
    log.info("Geçmiş veri güncellendi: %d maç", n)
    return n


def load_matches(played_only: bool = True) -> pd.DataFrame:
    q = "SELECT * FROM matches"
    if played_only:
        q += " WHERE fthg IS NOT NULL AND ftag IS NOT NULL"
    return pd.read_sql(q + " ORDER BY date, time", engine())


if __name__ == "__main__":
    update_history()
