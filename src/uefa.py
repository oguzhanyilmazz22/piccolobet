"""UEFA kupaları (Şampiyonlar Ligi, Avrupa Ligi, Konferans Ligi) — ligler arası Elo tabanlı gol modeli.

Veri:
  * ClubElo puanları (xgabora derlemesi, MIT): 2000'den bugüne ayda iki anlık görüntü, ~20 ülke.
    Son görüntüden sonrası, takip ettiğimiz liglerin ve UEFA'nın sonuçlarıyla Elo güncellemesiyle ilerletilir.
  * Geçmiş UEFA sonuçları: openfootball/champions-league (CL + ön elemeler, 2011–2026).
  * Güncel sezon sonuçları: Wikipedia lig aşaması sayfaları (skor + gol dakikaları -> ilk yarı skoru).
Model: log λ_ev = a + b·d,  log λ_dep = c + e·d,  d = (Elo_ev − Elo_dep)/100 (Poisson regresyon, sezon sezon test).
Kural: iki takımın da güncel (≤ elo_max_age_days) Elo puanı yoksa maça tahmin yapılmaz.
"""
from __future__ import annotations

import bisect
import io
import re
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor

from src.config import get_logger, load_config
from src.models.poisson import score_matrix

log = get_logger("uefa")

COMPS = {"Şampiyonlar Ligi": {"of": "cl", "wiki": "{y}–{y2} UEFA Champions League league phase",
                              "nesine": ["uefa şampiyonlar ligi", "şampiyonlar ligi"]},
         "Avrupa Ligi": {"of": "elq", "wiki": "{y}–{y2} UEFA Europa League league phase",
                         "nesine": ["uefa avrupa ligi", "avrupa ligi"]},
         "Konferans Ligi": {"of": "confq", "wiki": "{y}–{y2} UEFA Conference League league phase",
                            "nesine": ["uefa konferans ligi", "konferans ligi"]}}
ELO_URL = "https://raw.githubusercontent.com/xgabora/Club-Football-Match-Data-2000-2025/main/data/EloRatings.csv"
OF_URL = "https://raw.githubusercontent.com/openfootball/champions-league/master/{season}/{file}.txt"
OF_FILES = ["cl", "clq", "elq", "confq"]
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
RHO = -0.05


def _cfg():
    c = load_config().get("uefa", {}) or {}
    return {"max_age": c.get("elo_max_age_days", 150), "first_season": c.get("ilk_sezon", 2011)}


# ---------------- Elo ----------------
def load_elo() -> pd.DataFrame:
    from src.fetch.history import _get
    raw = _get(ELO_URL, "xgabora_elo.csv", max_age_hours=24 * 3)
    if raw is None:
        return pd.DataFrame(columns=["date", "club", "country", "elo"])
    e = pd.read_csv(io.BytesIO(raw))
    e["elo"] = pd.to_numeric(e["elo"], errors="coerce")
    return e.dropna(subset=["elo"])


class EloBook:
    """Kulüp Elo geçmişi + kayıtlı güncellemeler. elo(club, date) o tarihten önceki son değeri verir."""

    def __init__(self, elo: pd.DataFrame):
        self.hist: dict[str, tuple[list[str], list[float]]] = {}
        self.country: dict[str, str] = {}
        for club, g in elo.sort_values("date").groupby("club"):
            self.hist[club] = (g["date"].tolist(), g["elo"].tolist())
            self.country[club] = g["country"].iloc[-1]

    def clubs(self, country: str | None = None) -> list[str]:
        return [c for c, k in self.country.items() if country is None or k == country]

    def get(self, club: str, date: str, max_age: int | None = None) -> float | None:
        h = self.hist.get(club)
        if not h:
            return None
        i = bisect.bisect_left(h[0], date) - 1
        if i < 0:
            return None
        if max_age is not None and (pd.Timestamp(date) - pd.Timestamp(h[0][i])).days > max_age:
            return None
        return h[1][i]

    def push(self, club: str, date: str, value: float):
        d, v = self.hist.setdefault(club, ([], []))
        d.append(date)
        v.append(value)


def advance_elo(book: EloBook, matches: pd.DataFrame, k: float = 20.0, hfa: float = 60.0):
    """Son anlık görüntüden sonraki maçlarla Elo'yu ilerlet (ClubElo benzeri, gol farkı çarpanlı)."""
    last_snap = {c: h[0][-1] for c, h in book.hist.items() if h[0]}
    for r in matches.sort_values("date").itertuples():
        h, a = r.home, r.away
        if h not in book.hist or a not in book.hist:
            continue
        if r.date <= last_snap.get(h, "") and r.date <= last_snap.get(a, ""):
            continue
        eh, ea = book.hist[h][1][-1], book.hist[a][1][-1]
        exp = 1 / (1 + 10 ** ((ea - eh - hfa) / 400))
        s = 1.0 if r.fthg > r.ftag else 0.5 if r.fthg == r.ftag else 0.0
        gd = abs(r.fthg - r.ftag)
        mult = 1 if gd <= 1 else (1.5 if gd == 2 else (11 + gd) / 8)
        book.push(h, r.date, eh + k * mult * (s - exp))
        book.push(a, r.date, ea - k * mult * (s - exp))


# ---------------- isim eşleme ----------------
_matchers: dict = {}


COUNTRY_FIX = {"ROU": "ROM", "MCO": "FRA", "WAL": "ENG"}   # openfootball/Wikipedia -> ClubElo ülke kodu


def to_elo_name(book: EloBook, name: str, country: str | None) -> str | None:
    from src.teams import TeamMatcher
    country = COUNTRY_FIX.get(country, country) if country else None
    key = country or "*"
    if key not in _matchers:
        _matchers[key] = TeamMatcher({key: book.clubs(country) if country else book.clubs()})
    m = _matchers[key]
    hit = m.match(key, name, strict=True) or m.match(key, name, cutoff=0.86)
    return hit


# ---------------- geçmiş sonuçlar ----------------
LINE = re.compile(r"^\s*(?:\d{1,2}[.:]\d{2}\s+)?(.+?)\s+\(([A-Z]{3})\)\s+v\s+(.+?)\s+\(([A-Z]{3})\)\s+(\d+)-(\d+)(.*)$")


def parse_openfootball(text: str, comp: str, season_start: int) -> list[dict]:
    rows, cur = [], None
    for ln in text.splitlines():
        dm = re.match(r"^\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$", ln)
        if dm:
            mon, day, yr = MONTHS[dm.group(1)], int(dm.group(2)), dm.group(3)
            year = int(yr) if yr else (season_start if mon >= 7 else season_start + 1)
            cur = f"{year}-{mon:02d}-{day:02d}"
            continue
        m = LINE.match(ln)
        if not m or not cur:
            continue
        h, ch, a, ca, g1, g2, rest = m.groups()
        g1, g2 = int(g1), int(g2)
        if "a.e.t" in rest or "pen" in rest:   # 90. dakika skoru: parantezdeki ilk skor
            p = re.findall(r"(\d+)-(\d+)", rest)
            if p:
                g1, g2 = int(p[0][0]), int(p[0][1])
        ht = re.search(r"\((\d+)-(\d+)\)", rest) if "a.e.t" not in rest and "pen" not in rest else None
        rows.append({"comp": comp, "date": cur, "home": h.strip(), "hc": ch, "away": a.strip(), "ac": ca,
                     "fthg": g1, "ftag": g2, "hthg": int(ht.group(1)) if ht else None, "htag": int(ht.group(2)) if ht else None})
    return rows


def _goal_minutes(block: str) -> list[int]:
    mins = []
    for t in re.findall(r"\{\{\s*goal\s*\|([^}]*)\}\}", block):
        for part in t.split("|"):
            mm = re.match(r"^\s*(\d+)(?:\+\d+)?\s*$", part)
            if mm:
                mins.append(int(mm.group(1)))
    return mins


def parse_wiki_boxes(w: str, comp: str) -> list[dict]:
    from src.fetch.results_wiki import _clean_name
    rows = []
    for box in re.split(r"\{\{\s*#invoke:\s*Football box\s*\|\s*main", w)[1:]:
        f = {}
        for key in ("date", "team1", "score", "team2"):
            m = re.search(r"\|\s*" + key + r"\s*=\s*([^\n]*)", box)
            f[key] = m.group(1) if m else ""
        d = re.search(r"Start date\|(\d{4})\|(\d{1,2})\|(\d{1,2})", f["date"])
        sc = re.search(r"(\d+)\s*[–\-]\s*(\d+)", re.sub(r"<[^>]+>", "", f["score"]))
        c1 = re.search(r"fbaicon\|([A-Z]{3})", f["team1"])
        c2 = re.search(r"fbaicon\|([A-Z]{3})", f["team2"])
        if not d or not c1 or not c2:
            continue
        g1m = re.search(r"\|\s*goals1\s*=(.*?)\|\s*goals2\s*=", box, re.S)
        g2m = re.search(r"\|\s*goals2\s*=(.*?)\|\s*(?:stadium|attendance|referee)\s*=", box, re.S)
        row = {"comp": comp, "date": f"{d.group(1)}-{int(d.group(2)):02d}-{int(d.group(3)):02d}",
               "home": _clean_name(re.sub(r"\{\{fbaicon\|[A-Z]{3}\}\}", "", f["team1"])), "hc": c1.group(1),
               "away": _clean_name(re.sub(r"\{\{fbaicon\|[A-Z]{3}\}\}", "", f["team2"])), "ac": c2.group(1),
               "fthg": None, "ftag": None, "hthg": None, "htag": None}
        if sc:
            row["fthg"], row["ftag"] = int(sc.group(1)), int(sc.group(2))
            m1 = _goal_minutes(g1m.group(1)) if g1m else []
            m2 = _goal_minutes(g2m.group(1)) if g2m else []
            if len(m1) == row["fthg"] and len(m2) == row["ftag"]:   # dakikalar tamsa ilk yarı skoru
                row["hthg"], row["htag"] = sum(x <= 45 for x in m1), sum(x <= 45 for x in m2)
        rows.append(row)
    return rows


def load_history() -> pd.DataFrame:
    from src.fetch.history import _get
    rows = []
    for y in range(_cfg()["first_season"], datetime.now().year + 1):
        s = f"{y}-{(y + 1) % 100:02d}"
        for f in OF_FILES:
            raw = _get(OF_URL.format(season=s, file=f), f"of_uefa_{f}_{s}.txt", max_age_hours=24 * 7)
            if raw:
                rows += parse_openfootball(raw.decode("utf-8", "replace"), {"cl": "Şampiyonlar Ligi"}.get(f, "UEFA ön eleme"), y)
    return pd.DataFrame(rows)


def load_current(season_start: int) -> pd.DataFrame:
    from src.fetch.results_wiki import _wikitext
    rows = []
    for comp, v in COMPS.items():
        w = _wikitext(v["wiki"].format(y=season_start, y2=f"{(season_start + 1) % 100:02d}"))
        rows += parse_wiki_boxes(w, comp)
    return pd.DataFrame(rows)


# ---------------- model ----------------
class EloGoalModel:
    """Dixon-Coles arayüzüyle uyumlu: expected_goals / predict_matrix / knows / rho."""

    def __init__(self, book: EloBook, coef: dict, on_date: str, max_age: int):
        self.book, self.coef, self.on_date, self.max_age = book, coef, on_date, max_age
        self.rho = RHO

    def elo(self, team):
        return self.book.get(team, self.on_date, self.max_age)

    def knows(self, team) -> bool:
        return self.elo(team) is not None

    def expected_goals(self, home, away):
        d = (self.elo(home) - self.elo(away)) / 100
        c = self.coef
        return float(np.exp(c["a"] + c["b"] * d)), float(np.exp(c["c"] + c["e"] * d))

    def predict_matrix(self, home, away):
        lh, la = self.expected_goals(home, away)
        return score_matrix(lh, la, RHO)


def fit_coef(df: pd.DataFrame) -> dict:
    X = df[["d"]].to_numpy()
    mh = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(X, df["fthg"])
    ma = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(X, df["ftag"])
    return {"a": float(mh.intercept_), "b": float(mh.coef_[0]), "c": float(ma.intercept_), "e": float(ma.coef_[0])}


def attach_elo(book: EloBook, df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["home_e"] = [to_elo_name(book, n, c) for n, c in zip(out["home"], out["hc"])]
    out["away_e"] = [to_elo_name(book, n, c) for n, c in zip(out["away"], out["ac"])]
    out["eh"] = [book.get(t, d, 45) if t else None for t, d in zip(out["home_e"], out["date"])]
    out["ea"] = [book.get(t, d, 45) if t else None for t, d in zip(out["away_e"], out["date"])]
    out = out.dropna(subset=["eh", "ea", "fthg", "ftag"])
    out["d"] = (out["eh"] - out["ea"]) / 100
    return out


# ---------------- canlı akış yardımcıları ----------------
_BOOK = None


def base_book() -> EloBook:
    global _BOOK
    if _BOOK is None:
        _BOOK = EloBook(load_elo())
    return _BOOK


def current_matches_for_history() -> pd.DataFrame:
    """Güncel sezon UEFA maçları (sonuçlu/sonuçsuz), takım adları Elo adlarına çevrilmiş — matches tablosu için."""
    from src.fetch.history import season_label, season_start_year
    y = season_start_year()
    cur = load_current(y)
    if cur.empty:
        return cur
    book = base_book()
    cur["home"] = [to_elo_name(book, n, c) or n for n, c in zip(cur["home"], cur["hc"])]
    cur["away"] = [to_elo_name(book, n, c) or n for n, c in zip(cur["away"], cur["ac"])]
    cur = cur.rename(columns={"comp": "league"}).drop(columns=["hc", "ac"])
    cur["season"] = season_label(y)
    cur["source"] = "wikipedia-uefa"
    cur["_prio"] = 2
    return cur


def live_model(day: str, matches: pd.DataFrame) -> EloGoalModel:
    """Bugün için Elo modeli: son anlık görüntü + sonrasındaki (yurt içi + UEFA) sonuçlarla ilerletilmiş Elo."""
    import copy
    import json
    from src.config import MODELS_DIR
    book = copy.deepcopy(base_book())
    last = max((h[0][-1] for h in book.hist.values() if h[0]), default="2000-01-01")
    advance_elo(book, matches[(matches["date"] > last) & (matches["date"] < day)])
    p = MODELS_DIR / "uefa_model.json"
    if p.exists():
        coef = json.loads(p.read_text())["coef"]
    else:
        coef = fit_coef(attach_elo(base_book(), load_history()))
    return EloGoalModel(book, coef, day, _cfg()["max_age"])


def comp_for_nesine(lname_lower: str) -> str | None:
    for comp, v in COMPS.items():
        if any(lname_lower.startswith(k) for k in v["nesine"]):
            return comp
    return None
