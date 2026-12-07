"""Spor Toto haftalık programı (Nesine Spor Toto servisi; Nesine llms.txt yapay zekâ kullanımına izin verir).

Programdaki her maçın 'bahiskod'u Nesine bülten kodudur (fixtures.ext_id) — tahminlerimize doğrudan bağlanır.
Hafta sonu: Süper Lig + 5 büyük lig; hafta içi: Şampiyonlar / Avrupa / Konferans Ligi.
"""
from __future__ import annotations

import pandas as pd
import requests
from sqlalchemy import text

from src.config import get_logger
from src.db import engine, execute

log = get_logger("sportoto")
URL = "https://st.nesine.com/v2/Program"
UA = {"User-Agent": "Mozilla/5.0 (futbol-ajan; kisisel istatistik)"}
SCHEMA = """CREATE TABLE IF NOT EXISTS sportoto (
    pno INTEGER, match_no INTEGER, name TEXT, home TEXT, away TEXT, date TEXT, time TEXT, bahiskod TEXT,
    result TEXT, pct1 REAL, pct0 REAL, pct2 REAL, last_play TEXT, PRIMARY KEY (pno, match_no))"""


def _ensure():
    with engine().begin() as c:
        c.execute(text(SCHEMA))


def fetch_program() -> pd.DataFrame:
    _ensure()
    try:
        r = requests.get(URL, headers=UA, timeout=30)
        r.raise_for_status()
        d = r.json().get("d") or {}
    except Exception as e:
        log.warning("Spor Toto programı alınamadı: %s", e)
        return pd.DataFrame()
    rows = []
    for m in d.get("matches", []) or []:
        dd = m.get("eventDate", "")
        iso = f"{dd[6:10]}-{dd[3:5]}-{dd[0:2]}" if len(dd) == 10 else None
        rows.append({"pno": d.get("pNo"), "match_no": m.get("matchNo"), "name": m.get("name"), "home": m.get("homeTeam"),
                     "away": m.get("awayTeam"), "date": iso, "time": m.get("eventTime"), "bahiskod": str(m.get("bahiskod")),
                     "result": (m.get("result") or "").strip() or None, "pct1": m.get("percentage1"),
                     "pct0": m.get("percentage0"), "pct2": m.get("percentage2"), "last_play": d.get("programLastPlayDate")})
    df = pd.DataFrame(rows)
    for r in df.to_dict("records"):
        execute("""INSERT INTO sportoto (pno, match_no, name, home, away, date, time, bahiskod, result, pct1, pct0, pct2, last_play)
                   VALUES (:pno,:match_no,:name,:home,:away,:date,:time,:bahiskod,:result,:pct1,:pct0,:pct2,:last_play)
                   ON CONFLICT(pno, match_no) DO UPDATE SET result=excluded.result, pct1=excluded.pct1, pct0=excluded.pct0,
                   pct2=excluded.pct2, time=excluded.time, date=excluded.date""", r)
    if len(df):
        log.info("Spor Toto programı %s: %d maç", df["pno"].iloc[0], len(df))
    return df


def program_codes(pno: int | None = None) -> set[str]:
    """Güncel (veya verilen) programın Nesine bülten kodları."""
    _ensure()
    q = "SELECT bahiskod FROM sportoto WHERE pno=(SELECT MAX(pno) FROM sportoto)" if pno is None else \
        "SELECT bahiskod FROM sportoto WHERE pno=:p"
    return set(pd.read_sql(q, engine(), params={"p": pno} if pno else None)["bahiskod"].astype(str))


def load_program(pno: int | None = None) -> pd.DataFrame:
    """Program + bizim tahminlerimiz (MS 1/X/2 olasılıkları) + sonuç."""
    _ensure()
    eng = engine()
    p = pd.read_sql("SELECT * FROM sportoto WHERE pno=" + ("(SELECT MAX(pno) FROM sportoto)" if pno is None else str(int(pno))),
                    eng).sort_values("match_no")
    if p.empty:
        return p
    fx = pd.read_sql("SELECT fixture_id, ext_id, league, fthg, ftag, status, veri_notu FROM fixtures WHERE ext_id IN (%s)"
                     % ",".join(f"'{c}'" for c in p["bahiskod"]), eng)
    pr = pd.read_sql("SELECT fixture_id, outcome, prob, hit FROM predictions WHERE market='MS' AND fixture_id IN (%s)"
                     % (",".join("'" + f.replace("'", "''") + "'" for f in fx["fixture_id"]) or "''"), eng)
    wide = pr.pivot_table(index="fixture_id", columns="outcome", values="prob")
    p = p.merge(fx, left_on="bahiskod", right_on="ext_id", how="left")
    for oc in ("1", "X", "2"):
        p["p" + oc] = p["fixture_id"].map(wide[oc]) if oc in wide else None
    return p
