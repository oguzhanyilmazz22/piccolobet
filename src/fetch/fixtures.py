"""Günün bülteni + iddaa oranları — Nesine bülten servisi (tek istek, anahtarsız).

Nesine'nin llms.txt dosyası sitenin yapay zekâ araçlarınca kullanılmasına izin verir; servis
günde birkaç kez (sabah + oran snapshot'ları) çağrılır.
Lig eşleşmesi: ülke kodu + takımların bu sezonki lig kadrosuyla eşleşmesi (ör. 'Hollanda 1. Lig'
gibi belirsiz adlar takım listesiyle doğrulanır).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from src.config import RAW, get_logger, load_config
from src.db import engine
from src.models.markets.base import get_markets
from src.teams import TeamMatcher

log = get_logger("fixtures")
URL = "https://bulten.nesine.com/api/bulten/getprebultenfull"
UA = {"User-Agent": "Mozilla/5.0 (futbol-ajan; kisisel istatistik)", "Accept-Encoding": "gzip"}

# Lig -> Nesine lig adının başladığı ülke adı (ülke kodu yerine ad: daha güvenilir)
COUNTRY_NAME = {"Süper Lig": "türkiye", "Premier League": "ingiltere", "Championship": "ingiltere",
                "League One": "ingiltere", "League Two": "ingiltere", "La Liga": "ispanya", "La Liga 2": "ispanya",
                "Serie A": "italya", "Serie B": "italya", "Bundesliga": "almanya", "2. Bundesliga": "almanya",
                "Ligue 1": "fransa", "Ligue 2": "fransa", "Eredivisie": "hollanda", "Primeira Liga": "portekiz",
                "Belçika Pro Lig": "belçika", "Yunanistan Süper Lig": "yunanistan", "İskoçya Premiership": "iskoçya",
                "İskoçya Championship": "iskoçya", "İskoçya League One": "iskoçya", "İskoçya League Two": "iskoçya"}


def _lower_tr(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()
# Ek marketler (çizgili): Nesine MTID -> kod. Seçenek adı "Alt 9.5" / "Üst 9.5"
SPECIAL_MTIDS = {216: "CRN", 155: "GOL"}   # 216 = toplam korner A/Ü, 155 = 4.5/5.5/6.5 gol A/Ü
HTFT_ORDER = ["1/1", "1/X", "1/2", "X/1", "X/X", "X/2", "2/1", "2/X", "2/2"]
# Maç skoru (MTID 777): N sırası -> skor (bülten verisiyle doğrulandı)
SCORE_ORDER = [(1, 0), (2, 0), (2, 1), (3, 0), (3, 1), (3, 2), (4, 0), (4, 1), (4, 2), (4, 3), (5, 0), (5, 1),
               (0, 0), (1, 1), (2, 2), (3, 3), (0, 1), (0, 2), (1, 2), (0, 3), (1, 3), (2, 3), (0, 4), (1, 4),
               (2, 4), (3, 4), (0, 5), (1, 5)]
EXCLUDE = ("kupa", "kadın", "kadin", "u19", "u21", "u23", "gençler", "genc", "playoff", "play-off", "serie c",
           "özel", "ozel", "next gen", "rfef", "federasyon", "ulusal", "güney", "kuzey", "elit", "slb",
           "efl kupası", "hazırlık", "dostluk")


def _current_teams() -> dict[str, list[str]]:
    df = pd.read_sql("SELECT league, home FROM matches WHERE season=(SELECT MAX(season) FROM matches)", engine())
    return df.groupby("league")["home"].apply(lambda s: sorted(set(s))).to_dict()


def fetch_nesine() -> dict | None:
    try:
        r = requests.get(URL, headers=UA, timeout=40)
        r.raise_for_status()
        js = r.json()
        (RAW / "nesine_last.json").write_bytes(r.content)
        return js
    except Exception as e:
        log.error("Nesine bülteni alınamadı: %s", e)
        return None


def parse_bulletin(js: dict, day: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(fixtures, odds) döndürür. day='YYYY-MM-DD' (İstanbul) verilirse yalnız o gün."""
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    markets = get_markets(cfg["markets"])
    by_mtid = {m.nesine_mtid: m for m in markets if m.nesine_mtid}
    teams = _current_teams()
    matcher = TeamMatcher(teams)
    lnames = {l["LID"]: (l["N"], l.get("CC")) for l in js["sg"].get("LA", [])}
    now = datetime.now(tz).isoformat(timespec="seconds")
    fx, od = [], []
    for e in js["sg"]["EA"]:
        if e.get("TYPE") != 1 or "HN" not in e:  # TYPE 1 = futbol
            continue
        lname, cc = lnames.get(e.get("LC"), ("", ""))
        if any(x in lname.lower() for x in EXCLUDE):
            continue
        ko = datetime.fromtimestamp(e["ESD"] / 1000, tz)
        d = ko.strftime("%Y-%m-%d")
        if day and d != day:
            continue
        league = home = away = None
        ln = _lower_tr(lname)
        cand_lgs = [lg for lg in cfg["leagues"] if ln.startswith(COUNTRY_NAME.get(lg, "#"))]
        # 1) birebir/takma ad eşleşmesi; 2) yoksa benzerlik — yalnız tek bir lig uyuyorsa
        for strict in (True, False):
            hits = []
            for lg in cand_lgs:
                h = matcher.match(lg, e["HN"], cutoff=0.85, strict=strict)
                a = matcher.match(lg, e["AN"], cutoff=0.85, strict=strict)
                if h and a and h in teams.get(lg, []) and a in teams.get(lg, []):
                    hits.append((lg, h, a))
            if len(hits) == 1 or (strict and hits):
                league, home, away = hits[0]
                break
        collect = None
        if not league:   # UEFA kupaları: bu sezonun katılımcılarıyla eşleştir (adlar Elo adları)
            from src.uefa import comp_for_nesine
            comp = comp_for_nesine(ln)
            if comp:
                h = matcher.match(comp, e["HN"], cutoff=0.8, strict=True) or matcher.match(comp, e["HN"], cutoff=0.8)
                a = matcher.match(comp, e["AN"], cutoff=0.8, strict=True) or matcher.match(comp, e["AN"], cutoff=0.8)
                if h and a and h in teams.get(comp, []) and a in teams.get(comp, []):
                    league, home, away = comp, h, a
        if not league:
            from src.leagues import COLLECT_LEAGUES
            collect = next((cl for cl, v in COLLECT_LEAGUES.items() if any(ln.startswith(k) for k in v["nesine"])), None)
            if not collect:
                continue
            league, home, away = collect, e["HN"], e["AN"]   # veri toplama: ham adlarla kaydedilir
        fid = f"{league}|{d}|{home}|{away}"
        fx.append({"fixture_id": fid, "source": "nesine", "ext_id": str(e["C"]), "league": league, "date": d,
                   "time": ko.strftime("%H:%M"), "kickoff_utc": datetime.utcfromtimestamp(e["ESD"] / 1000).isoformat(),
                   "home": e["HN"], "away": e["AN"], "home_fd": home, "away_fd": away, "status": "NS"})
        for m in e.get("MA", []):
            if m.get("MTID") == 5:     # İY/MS, standart sıra (bültenle doğrulandı)
                for o in m.get("OCA", []):
                    n = o.get("N", 0)
                    if 1 <= n <= 9 and o.get("O") and float(o["O"]) > 1.01:
                        od.append({"fixture_id": fid, "taken_at": now, "source": "nesine", "market": "IYMS",
                                   "outcome": HTFT_ORDER[n - 1], "odds": float(o["O"])})
                continue
            if m.get("MTID") == 801:   # hangi yarıda KG: N3 = her iki yarıda KG Var (bültenle doğrulandı)
                for o in m.get("OCA", []):
                    if o.get("N") == 3 and o.get("O") and float(o["O"]) > 1.01:
                        od.append({"fixture_id": fid, "taken_at": now, "source": "nesine", "market": "IKIYARI",
                                   "outcome": "Var", "odds": float(o["O"])})
                continue
            if m.get("MTID") == 777:
                for o in m.get("OCA", []):
                    n = o.get("N", 0)
                    if 1 <= n <= len(SCORE_ORDER) and o.get("O") and float(o["O"]) > 1.01:
                        a, b = SCORE_ORDER[n - 1]
                        od.append({"fixture_id": fid, "taken_at": now, "source": "nesine", "market": "SKOR",
                                   "outcome": f"{a}-{b}", "odds": float(o["O"])})
                continue
            sp = SPECIAL_MTIDS.get(m.get("MTID"))
            if sp:
                for o in m.get("OCA", []):
                    side = {1: "Alt", 2: "Üst"}.get(o.get("N"))
                    if side and o.get("O") and float(o["O"]) > 1.01:
                        od.append({"fixture_id": fid, "taken_at": now, "source": "nesine", "market": sp,
                                   "outcome": f"{side} {float(m.get('SOV', 0)):.1f}", "odds": float(o["O"])})
                continue
            mk = by_mtid.get(m.get("MTID"))
            if mk is None:
                continue
            for o in m.get("OCA", []):
                oc = mk.nesine_outcomes.get(o.get("N"))
                if oc and o.get("O") and float(o["O"]) > 1.01:
                    od.append({"fixture_id": fid, "taken_at": now, "source": "nesine", "market": mk.code,
                               "outcome": oc, "odds": float(o["O"])})
    return pd.DataFrame(fx), pd.DataFrame(od)


def save(fx: pd.DataFrame, od: pd.DataFrame):
    from src.db import execute
    if not fx.empty:
        for r in fx.to_dict("records"):
            execute("""INSERT INTO fixtures (fixture_id, source, ext_id, league, date, time, kickoff_utc, home, away,
                       home_fd, away_fd, status) VALUES (:fixture_id,:source,:ext_id,:league,:date,:time,:kickoff_utc,
                       :home,:away,:home_fd,:away_fd,:status)
                       ON CONFLICT(fixture_id) DO UPDATE SET time=excluded.time, kickoff_utc=excluded.kickoff_utc""", r)
    if not od.empty:
        od.to_sql("odds_snapshots", engine(), if_exists="append", index=False)


FD_FIXTURES = "https://www.football-data.co.uk/fixtures.csv"


def fetch_footballdata_fixtures(day: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Yedek kaynak: football-data.co.uk/fixtures.csv (1X2 + 2.5 Alt/Üst oranları; korner oranı yok).
    Türkiye'den engelli, bulutta (yurt dışı) çalışır."""
    import io
    from src.leagues import FD_TO_LEAGUE
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    try:
        r = requests.get(FD_FIXTURES, timeout=30, headers={"User-Agent": "futbol-ajan/1.0"})
        r.raise_for_status()
        df = pd.read_csv(io.BytesIO(r.content), encoding="utf-8-sig", on_bad_lines="skip")
    except Exception as e:
        log.error("football-data fikstürleri alınamadı: %s", e)
        return pd.DataFrame(), pd.DataFrame()
    df = df[df["Div"].isin(FD_TO_LEAGUE)]
    teams = _current_teams()
    matcher = TeamMatcher(teams)
    now = datetime.now(tz).isoformat(timespec="seconds")
    fx, od = [], []
    for g in df.to_dict("records"):
        row = pd.Series(g)
        lg = FD_TO_LEAGUE[row.Div]
        if lg not in cfg["leagues"]:
            continue
        try:
            ko = pd.Timestamp(datetime.strptime(f"{row.Date} {row.Time}", "%d/%m/%Y %H:%M"), tz="Europe/London").tz_convert(tz)
        except Exception:
            continue
        d = ko.strftime("%Y-%m-%d")
        if d != day:
            continue
        h = matcher.match(lg, row.HomeTeam, add_new=True)
        a = matcher.match(lg, row.AwayTeam, add_new=True)
        fid = f"{lg}|{d}|{h}|{a}"
        fx.append({"fixture_id": fid, "source": "football-data", "ext_id": "", "league": lg, "date": d,
                   "time": ko.strftime("%H:%M"), "kickoff_utc": ko.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%S"),
                   "home": row.HomeTeam, "away": row.AwayTeam, "home_fd": h, "away_fd": a, "status": "NS"})
        pick = lambda *cols: next((float(g[c]) for c in cols if c in g and pd.notna(g[c]) and float(g[c]) > 1.01), None)
        vals = {("MS", "1"): pick("B365H", "AvgH"), ("MS", "X"): pick("B365D", "AvgD"), ("MS", "2"): pick("B365A", "AvgA"),
                ("O25", "Üst"): pick("B365>2.5", "Avg>2.5"), ("O25", "Alt"): pick("B365<2.5", "Avg<2.5")}
        for (m, o), v in vals.items():
            if v:
                od.append({"fixture_id": fid, "taken_at": now, "source": "football-data", "market": m, "outcome": o, "odds": v})
    return pd.DataFrame(fx), pd.DataFrame(od)


def fetch_today(day: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    cfg = load_config()
    day = day or datetime.now(ZoneInfo(cfg["timezone"])).strftime("%Y-%m-%d")
    js = fetch_nesine()
    fx, od = parse_bulletin(js, None) if js is not None else (pd.DataFrame(), pd.DataFrame())
    if not fx.empty:   # bugünün maçları + güncel Spor Toto programındaki maçlar (önceden tahmin için)
        try:
            from src.fetch.sportoto import fetch_program, program_codes
            fetch_program()
            codes = program_codes()
        except Exception as e:
            log.warning("Spor Toto programı okunamadı: %s", e)
            codes = set()
        keep = (fx["date"] == day) | fx["ext_id"].astype(str).isin(codes)
        od = od[od["fixture_id"].isin(fx.loc[keep, "fixture_id"])]
        fx = fx[keep]
    if fx.empty:
        log.warning("Nesine'den maç gelmedi — football-data.co.uk fikstürleri deneniyor")
        fx, od = fetch_footballdata_fixtures(day)
    save(fx, od)
    log.info("Bülten: %s için %d maç, %d oran", day, len(fx), len(od))
    return fx, od


if __name__ == "__main__":
    fx, od = fetch_today()
    print(fx[["league", "time", "home", "away", "home_fd", "away_fd"]].to_string())
