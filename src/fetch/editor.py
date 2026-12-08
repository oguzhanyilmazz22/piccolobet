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


def infer_line(line: str) -> tuple[str, str, str, str] | None:
    """Toplu satır: 'Ev - Deplasman : seçim // yorum' -> (maç, bahis kodu, seçim (normalize), yorum).
    Bahis türü seçimden anlaşılır: 1/0/2 -> MS, 1X -> ÇŞ, KG Var -> KG, 2.5 Üst -> Gol, Korner ..., İY/MS ..."""
    raw = (line or "").strip()
    if not raw:
        return None
    comment = ""
    if "//" in raw:
        raw, comment = raw.split("//", 1)
    m = re.match(r"^(.+?)\s*[:|=]\s*(.+)$", raw.strip())
    if not m:
        return None
    match_text, sel = m.group(1).strip(), m.group(2).strip()
    low = norm(sel)
    market, rest = None, sel
    if low.startswith(("korner", "corner", "kor ")):
        market, rest = "KORNER", re.sub(r"(?i)^(korner|corner|kor)\s*", "", sel)
    elif low.startswith(("iy ms", "iyms", "iy/ms", "htft")) or re.match(r"^\s*[12xX0]\s*/\s*[12xX0]\s*$", sel):
        market, rest = "IYMS", re.sub(r"(?i)^\s*(i̇y/ms|iy/ms|iyms|iy ms|htft)\s*", "", sel)
    else:
        legs = parse_legs(sel)
        if not legs:
            return None
        if len(legs) > 1:
            return match_text, "KOMBI", " + ".join(leg_label(l) for l in legs), comment.strip()
        kind, val = legs[0]
        if kind == "GOL":
            side, line = val.split()
            code = {"1.5": "O15", "2.5": "O25", "3.5": "O35"}.get(line)
            return (match_text, code, side, comment.strip()) if code else (match_text, "GOL", val, comment.strip())
        return match_text, kind, val, comment.strip()
    if not market:
        return None
    out = normalize_selection(market, rest)
    return (match_text, market, out, comment.strip()) if out else None


_TR = str.maketrans("üÜıIİşŞçÇğĞöÖ", "uuiiissccggoo")
_LEG_ORDER = {"MS": 0, "CS": 1, "KG": 2, "GOL": 3}


def parse_legs(sel: str) -> list[tuple[str, str]] | None:
    """'KG VAR 2.5 ÜST', '1 ve 2.5 üst', '4.5 Alt', 'X2 & KG Yok' -> [(tür, değer), ...]; anlaşılmayan parça varsa None.
    Türler: MS (1/X/2), CS (1X/12/X2), KG (Var/Yok), GOL ('Üst 2.5' — her çizgi)."""
    s = " " + (sel or "").translate(_TR).lower() + " "
    legs = []
    m = re.search(r"(?:kg|karsilikli gol)\s*(var|yok)", s)
    if m:
        legs.append(("KG", m.group(1).capitalize()))
        s = s[:m.start()] + " " + s[m.end():]
    pat = r"(\d+)\s*[.,]\s*5\s*(?:gol\s*)?(ust|alt|over|under)|(ust|alt|over|under)\s*(\d+)\s*[.,]\s*5"
    for g in re.finditer(pat, s):
        n, side = (g.group(1), g.group(2)) if g.group(1) else (g.group(4), g.group(3))
        legs.append(("GOL", f"{'Üst' if side in ('ust', 'over') else 'Alt'} {n}.5"))
    s = re.sub(pat, " ", s)
    rest = re.sub(r"\b(ve|and|ile|gol|ms|mac sonucu|cifte sans|cs)\b|[+&,;]", " ", s).strip()
    if rest in ("var", "yok") and not any(k == "KG" for k, _ in legs):
        legs.append(("KG", rest.capitalize()))
    elif rest:
        r = re.sub(r"[\s\-/]", "", rest.replace("0", "x"))
        if r in ("1", "x", "2"):
            legs.append(("MS", r.upper()))
        elif r in ("1x", "x1", "12", "21", "x2", "2x"):
            legs.append(("CS", {"1x": "1X", "x1": "1X", "12": "12", "21": "12", "x2": "X2", "2x": "X2"}[r]))
        else:
            return None
    kinds = [k for k, _ in legs]
    if not legs or any(kinds.count(k) > 1 for k in ("MS", "CS", "KG")):
        return None
    return sorted(legs, key=lambda l: _LEG_ORDER[l[0]])


def leg_label(leg: tuple[str, str]) -> str:
    k, v = leg
    return {"MS": f"MS {v}", "CS": f"ÇŞ {v}", "KG": f"KG {v}"}.get(k) or " ".join(reversed(v.split()))


def _legs_from_outcome(market: str, outcome: str) -> list[tuple[str, str]]:
    """Kayıtlı seçimi (KOMBI 'KG Var + 2.5 Üst' / GOL 'Alt 4.5') bacaklara çevir."""
    if market == "GOL":
        return [("GOL", outcome)]
    out = []
    for part in outcome.split(" + "):
        k, v = part.split(" ", 1)
        if k in ("MS", "KG"):
            out.append((k, v))
        elif k == "ÇŞ":
            out.append(("CS", v))
        else:                      # '2.5 Üst'
            out.append(("GOL", f"{v} {k}"))
    return out


def leg_hit(leg: tuple[str, str], h: int, a: int) -> bool:
    k, v = leg
    if k == "MS":
        return v == ("1" if h > a else "X" if h == a else "2")
    if k == "CS":
        r = "1" if h > a else "X" if h == a else "2"
        return r in {"1X": "1X", "12": "12", "X2": "X2"}[v]
    if k == "KG":
        return (h > 0 and a > 0) == (v == "Var")
    side, line = v.split()
    return (h + a > float(line)) == (side == "Üst")


def _market_prob(fixture_id: str, legs: list[tuple[str, str]]) -> float | None:
    """Nesine MS + 2.5 A/Ü oranlarından kurulan piyasa skor matrisinde bacakların birlikte tutma olasılığı."""
    from src.models.odds_implied import market_matrix
    o = pd.read_sql("""SELECT market, outcome, odds FROM odds_snapshots s WHERE fixture_id=:f AND market IN ('MS','O25')
                       AND taken_at=(SELECT MAX(taken_at) FROM odds_snapshots WHERE fixture_id=s.fixture_id AND market=s.market)""",
                    engine(), params={"f": fixture_id})
    odds = {}
    for r in o.itertuples():
        odds.setdefault(r.market, {})[r.outcome] = float(r.odds)
    ms = odds.get("MS", {})
    if len(ms) == 2:   # çok düşük oran (≤1.01) bültende kaydedilmez: kalanı ~%6 marjla tamamla
        miss = ({"1", "X", "2"} - set(ms)).pop()
        ms[miss] = 1 / max(0.02, 1.06 - sum(1 / v for v in ms.values()))
    if len(ms) < 3:
        return None
    mx = market_matrix(odds)
    if mx is None:
        return None
    n = mx.shape[0]
    return float(sum(mx[h, a] for h in range(n) for a in range(mx.shape[1]) if all(leg_hit(l, h, a) for l in legs)))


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


def match_fixture(match_text: str, date: str | None, after: str | None = None) -> str | None:
    """Editörün yazdığı 'Ev - Deplasman' metnini bülten maçına eşle: tarih varsa ±1 gün,
    yoksa gönderim gününden itibaren 7 gün içinde."""
    teams = _split_teams(match_text)
    if not teams or not (date or after):
        return None
    if date:
        lo = (pd.Timestamp(date) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        hi = (pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        lo = pd.Timestamp(after).strftime("%Y-%m-%d")
        hi = (pd.Timestamp(after) + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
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
    if market in ("KOMBI", "GOL"):   # kombine/serbest çizgi: olasılık piyasa skor matrisinden; tek oran yalnız GOL'de
        odds = None
        if market == "GOL":
            o = pd.read_sql("SELECT odds FROM odds_snapshots WHERE fixture_id=:f AND market='GOL' AND outcome=:o "
                            "ORDER BY taken_at DESC LIMIT 1", eng, params={"f": fixture_id, "o": outcome})
            odds = float(o["odds"].iloc[0]) if len(o) else None
            side, line = outcome.split()
            opp = pd.read_sql("SELECT odds FROM odds_snapshots WHERE fixture_id=:f AND market='GOL' AND outcome=:o "
                              "ORDER BY taken_at DESC LIMIT 1", eng,
                              params={"f": fixture_id, "o": f"{'Alt' if side == 'Üst' else 'Üst'} {line}"})
            if odds and len(opp):   # iki taraf da varsa doğrudan marjsız olasılık
                a, b = 1 / odds, 1 / float(opp["odds"].iloc[0])
                return "M", odds, a / (a + b)
        return "M", odds, _market_prob(fixture_id, _legs_from_outcome(market, outcome))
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
    if market in ("KOMBI", "GOL"):
        return int(all(leg_hit(l, int(r.fthg), int(r.ftag)) for l in _legs_from_outcome(market, outcome)))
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
    cols = list(df.columns)   # Zaman damgası, Maç, Maç tarihi, Bahis türü, Seçim, Kısa yorum, [Toplu tahminler]
    bulk_col = next((i for i, c in enumerate(cols) if "toplu" in c.lower() or "tahminler" in c.lower()), None)
    items = []   # (pick_id, ts, maç, tarih, etiket, seçim_ham, yorum, market, outcome)
    for row in df.itertuples(index=False):
        ts = row[0]
        if not ts:
            continue
        if len(row) > 4 and row[1] and row[4]:   # tekli giriş
            mlabel, sel = row[3], row[4]
            market = MARKET_MAP.get(mlabel.strip().lower().replace("i̇", "i"), MARKET_MAP.get(mlabel.strip().lower()))
            items.append((f"{ts}|{row[1]}|{mlabel}|{sel}", ts, row[1], _parse_date(row[2]), mlabel, sel,
                          row[5] if len(row) > 5 else "", market, normalize_selection(market, sel) if market else None))
        if bulk_col is not None and row[bulk_col]:   # toplu giriş: her satır bir tahmin
            for ln in str(row[bulk_col]).splitlines():
                inf = infer_line(ln)
                if not ln.strip():
                    continue
                if inf is None:
                    items.append((f"{ts}|{ln.strip()}", ts, ln.strip(), None, "?", ln.strip(), "anlaşılamadı", None, None))
                    continue
                mt, market, outcome, com = inf
                label = {"MS": "Maç Sonucu", "CS": "Çifte Şans", "KG": "Karşılıklı Gol", "O15": "1.5 Gol", "O25": "2.5 Gol",
                         "O35": "3.5 Gol", "KORNER": "Korner", "IYMS": "İY/MS", "GOL": "Gol Alt/Üst",
                         "KOMBI": "Kombine"}[market]
                items.append((f"{ts}|{ln.strip()}", ts, mt, None, label, outcome, com, market, outcome))
    n = 0
    for pid, ts, match_text, date, mlabel, sel, comment, market, outcome in items:
        old = pd.read_sql("SELECT fixture_id, hit FROM editor_picks WHERE pick_id=:p", engine(), params={"p": pid})
        if len(old) and pd.notna(old["hit"].iloc[0]):
            continue   # sonuçlanmış seçim değişmez
        sub_day = _parse_date(str(ts).split(" ")[0])
        fid = old["fixture_id"].iloc[0] if len(old) and old["fixture_id"].iloc[0] else match_fixture(match_text, date, sub_day)
        if fid and not date:
            date = pd.read_sql("SELECT date FROM fixtures WHERE fixture_id=:f", engine(), params={"f": fid})["date"].iloc[0]
        src = odds = prob = hit = None
        if fid and market and outcome:
            src, odds, prob = _lookup(fid, market, outcome)
            hit = _settle(fid, market, outcome)
        execute("""INSERT OR REPLACE INTO editor_picks (pick_id, submitted, match_text, match_date, market_label, selection,
                   comment, fixture_id, market, outcome, src, odds, model_prob, hit) VALUES (:p,:ts,:mt,:d,:ml,:s,:c,:f,:m,:o,
                   :src,:odds,:prob,:hit)""",
                {"p": pid, "ts": ts, "mt": match_text, "d": date or sub_day, "ml": mlabel, "s": sel, "c": comment, "f": fid,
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
