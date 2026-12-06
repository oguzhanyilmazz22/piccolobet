"""Sanal kasa (gerçek para yok): stratejileri gerçek oranlar ve sonuçlarla takip eder.

KASA 1 — "Seans kuponu": Gün içinde saat sırasıyla seanslar. Her seansta, birbirine yakın saatte başlayan
maçlardan toplam oranı >= 1.50 olan 1–3 maçlık kupon kurulur (tutma olasılığı en yüksek kombinasyon).
Kasanın tamamı yatırılır; kazanılırsa tüm kasa bir sonraki seansa devreder. Kasa sıfırlanırsa 1000 TL ile
yeniden başlanır ve "sıfırlama" sayılır.

KASA 2 — "Sürpriz sistem kuponu": 6 maç; her maçta 6+ gol (5.5 Üst), İY/MS 1/2, İY/MS 2/1 veya iki yarıda KG
Var seçeneklerinden en olası olan. Sistem 3-4-5-6 (20+15+6+1 = 42 kombinasyon), kombinasyon başına sabit birim.
"""
from __future__ import annotations

import itertools
import json
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.config import get_logger, load_config
from src.db import engine, execute

log = get_logger("kasa")

SCHEMA = """CREATE TABLE IF NOT EXISTS v_coupons (
    id TEXT PRIMARY KEY, kasa TEXT, date TEXT, seq INTEGER, start_time TEXT, end_time TEXT,
    legs TEXT, total_odds REAL, est_prob REAL, system TEXT, unit REAL, stake REAL, status TEXT,
    payout REAL, bank_before REAL, bank_after REAL, created_at TEXT, settled_at TEXT)"""

MATCH_MINUTES = 115   # başlama + ~115 dk = bitiş varsayımı


def _cfg():
    c = load_config().get("sanal_kasa", {}) or {}
    return {"start": c.get("baslangic", 1000.0), "target": c.get("hedef_oran", 1.50), "max_legs": c.get("max_mac", 3),
            "window": c.get("seans_penceresi_dk", 90), "max_target": c.get("ust_oran", 1.75),
            "min_leg_prob": c.get("min_mac_olasiligi", 0.60), "unit": c.get("sistem_birim", 2.0)}


def _ensure():
    with engine().begin() as c:
        c.execute(text(SCHEMA))


def _t(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _hm(m: int) -> str:
    m %= 24 * 60
    return f"{m // 60:02d}:{m % 60:02d}"


# ---------------- aday seçimler ----------------
def _candidates_kasa1(day: str) -> pd.DataFrame:
    eng = engine()
    p = pd.read_sql("""SELECT p.fixture_id, f.time, p.home, p.away, p.league, p.market, p.outcome, p.prob, p.cur_odds AS odds,
                       'P' AS src FROM predictions p JOIN fixtures f USING(fixture_id) WHERE p.run_date=:d AND p.cur_odds IS NOT NULL""",
                    eng, params={"d": day})
    c = pd.read_sql("""SELECT s.fixture_id, f.time, s.home, s.away, s.league, s.kind AS market, s.selection AS outcome, s.prob,
                       s.odds, 'S' AS src FROM special_predictions s JOIN fixtures f USING(fixture_id)
                       WHERE s.run_date=:d AND s.kind='KORNER' AND s.odds IS NOT NULL""", eng, params={"d": day})
    d = pd.concat([p, c], ignore_index=True)
    return d[(d["odds"] > 1.01) & (d["prob"] >= _cfg()["min_leg_prob"])]


def _best_combo(cands: pd.DataFrame, target: float, max_target: float, max_legs: int):
    """Her maçtan en fazla 1 seçim; toplam oran >= hedef olan, tutma olasılığı en yüksek 1–3'lü."""
    best = None
    # maç başına en iyi birkaç seçenek (arama alanını küçült)
    pool = cands.sort_values("prob", ascending=False).groupby("fixture_id").head(4)
    recs = pool.to_dict("records")
    for k in range(1, max_legs + 1):
        for combo in itertools.combinations(recs, k):
            if len({r["fixture_id"] for r in combo}) < k:
                continue
            odds = float(np.prod([r["odds"] for r in combo]))
            if odds < target or odds > max_target:
                continue
            prob = float(np.prod([r["prob"] for r in combo]))
            key = (prob, -odds)
            if best is None or key > best[0]:
                best = (key, combo, odds, prob)
    return best


def build_kasa1(day: str, now_min: int) -> list[dict]:
    c = _cfg()
    cands = _candidates_kasa1(day)
    cands = cands[cands["time"].map(_t) > now_min + 5]   # başlamamış maçlar
    out, seq, t0 = [], 1, None
    times = sorted(cands["time"].map(_t).unique())
    i = 0
    while i < len(times):
        start = times[i]
        if t0 is not None and start < t0:
            i += 1
            continue
        win = cands[(cands["time"].map(_t) >= start) & (cands["time"].map(_t) <= start + c["window"])]
        best = _best_combo(win, c["target"], c["max_target"], c["max_legs"])
        if best is None:
            i += 1
            continue
        _, combo, odds, prob = best
        last_ko = max(_t(r["time"]) for r in combo)
        legs = [{"fixture_id": r["fixture_id"], "time": r["time"], "home": r["home"], "away": r["away"], "league": r["league"],
                 "market": r["market"], "outcome": r["outcome"], "odds": round(float(r["odds"]), 2), "prob": round(float(r["prob"]), 4),
                 "src": r["src"]} for r in sorted(combo, key=lambda r: r["time"])]
        out.append({"kasa": "seans", "seq": seq, "start_time": _hm(min(_t(r["time"]) for r in combo)),
                    "end_time": _hm(last_ko + MATCH_MINUTES), "legs": legs, "total_odds": round(odds, 3), "est_prob": prob})
        seq += 1
        t0 = last_ko + MATCH_MINUTES + 5   # sonraki seans, bu kupon bitince
        i = 0
        times = [t for t in times if t >= t0]
    return out


def build_kasa2(day: str, now_min: int) -> dict | None:
    c = _cfg()
    eng = engine()
    s = pd.read_sql("""SELECT s.fixture_id, f.time, s.home, s.away, s.league, s.kind AS market, s.selection AS outcome, s.prob, s.odds
                       FROM special_predictions s JOIN fixtures f USING(fixture_id) WHERE s.run_date=:d AND s.odds IS NOT NULL
                       AND ((s.kind='GOL6' AND s.selection='Üst 5.5') OR (s.kind='IYMS' AND s.selection IN ('1/2','2/1'))
                            OR (s.kind='IKIYARI_KG' AND s.selection='Var'))""", eng, params={"d": day})
    s = s[(s["time"].map(_t) > now_min + 5) & (s["odds"] > 1.01)]
    if s["fixture_id"].nunique() < 6:
        return None
    best = s.loc[s.groupby("fixture_id")["prob"].idxmax()].sort_values("prob", ascending=False).head(6)
    legs = [{"fixture_id": r.fixture_id, "time": r.time, "home": r.home, "away": r.away, "league": r.league, "market": r.market,
             "outcome": r.outcome, "odds": round(float(r.odds), 2), "prob": round(float(r.prob), 4), "src": "S"}
            for r in best.sort_values("time").itertuples()]
    return {"kasa": "sistem", "seq": 1, "start_time": legs[0]["time"], "end_time": _hm(max(_t(l["time"]) for l in legs) + MATCH_MINUTES),
            "legs": legs, "total_odds": round(float(np.prod([l["odds"] for l in legs])), 2),
            "est_prob": float(np.prod([l["prob"] for l in legs])), "system": "3,4,5,6", "unit": c["unit"]}


def create_daily(day: str, now: datetime | None = None):
    """Günün sanal kuponlarını oluşturur (gün içinde bir kez; açık kuponlar korunur)."""
    _ensure()
    exist = pd.read_sql("SELECT id FROM v_coupons WHERE date=:d", engine(), params={"d": day})
    if len(exist):
        log.info("Sanal kuponlar zaten oluşturulmuş: %d", len(exist))
        return
    now = now or datetime.now()
    nm = now.hour * 60 + now.minute
    coupons = build_kasa1(day, nm)
    k2 = build_kasa2(day, nm)
    if k2:
        coupons.append(k2)
    ts = now.isoformat(timespec="seconds")
    for cp in coupons:
        cid = f"{day}-{cp['kasa']}-{cp['seq']}"
        stake = cp["unit"] * 42 if cp["kasa"] == "sistem" else None   # seans kuponunda stake = o anki kasa (sonuçlanırken)
        execute("""INSERT OR REPLACE INTO v_coupons (id, kasa, date, seq, start_time, end_time, legs, total_odds, est_prob, system,
                   unit, stake, status, created_at) VALUES (:id,:kasa,:date,:seq,:st,:et,:legs,:to,:ep,:sys,:unit,:stake,'açık',:ts)""",
                {"id": cid, "kasa": cp["kasa"], "date": day, "seq": cp["seq"], "st": cp["start_time"], "et": cp["end_time"],
                 "legs": json.dumps(cp["legs"], ensure_ascii=False), "to": cp["total_odds"], "ep": cp["est_prob"],
                 "sys": cp.get("system"), "unit": cp.get("unit"), "stake": stake, "ts": ts})
    log.info("Sanal kupon oluşturuldu: %d seans + %d sistem", sum(c["kasa"] == "seans" for c in coupons), int(bool(k2)))


# ---------------- sonuçlandırma ----------------
def _leg_hit(leg) -> int | None:
    if leg["src"] == "P":
        q = "SELECT hit FROM predictions WHERE fixture_id=:f AND market=:m AND outcome=:o"
    else:
        q = "SELECT hit FROM special_predictions WHERE fixture_id=:f AND kind=:m AND selection=:o"
    r = pd.read_sql(q, engine(), params={"f": leg["fixture_id"], "m": leg["market"], "o": leg["outcome"]})
    if r.empty or pd.isna(r["hit"].iloc[0]):
        return None
    return int(r["hit"].iloc[0])


def system_payout(legs: list[dict], hits: list[int], unit: float, sizes=(3, 4, 5, 6)) -> float:
    won = [l for l, h in zip(legs, hits) if h == 1]
    pay = 0.0
    for k in sizes:
        for combo in itertools.combinations(won, k):
            pay += unit * float(np.prod([l["odds"] for l in combo]))
    return pay


def settle():
    """Açık kuponları sırasıyla sonuçlandırır; kasa bakiyelerini zincirleme hesaplar."""
    _ensure()
    c = _cfg()
    df = pd.read_sql("SELECT * FROM v_coupons ORDER BY date, kasa, seq", engine())
    if df.empty:
        return
    banks = {}
    for kasa in ("seans", "sistem"):
        bank = c["start"]
        for r in df[df["kasa"] == kasa].itertuples():
            if r.status in ("kazandı", "kaybetti", "iade"):
                bank = r.bank_after
                continue
            legs = json.loads(r.legs)
            hits = [_leg_hit(l) for l in legs]
            if kasa == "seans":
                if any(h == 0 for h in hits):
                    status = "kaybetti"
                elif all(h == 1 for h in hits):
                    status = "kazandı"
                else:
                    break   # zincir: önceki kupon bitmeden sonrakinin kasası belli olmaz
                before = bank if bank > 0.5 else c["start"]   # kasa bittiyse 1000 ile yeniden başla
                stake = before
                payout = stake * float(np.prod([l["odds"] for l in legs])) if status == "kazandı" else 0.0
            else:
                if any(h is None for h in hits):
                    continue
                before = bank if bank >= (r.stake or 0) else c["start"]
                stake = r.stake
                payout = system_payout(legs, hits, r.unit)
                status = "kazandı" if payout > 0 else "kaybetti"
            after = before - stake + payout
            execute("""UPDATE v_coupons SET status=:s, stake=:st, payout=:p, bank_before=:b, bank_after=:a, settled_at=:t
                       WHERE id=:id""", {"s": status, "st": stake, "p": payout, "b": before, "a": after,
                                         "t": datetime.now().isoformat(timespec="seconds"), "id": r.id})
            bank = after
        banks[kasa] = bank
    log.info("Sanal kasa: %s", {k: round(v, 2) for k, v in banks.items()})


def summary() -> dict:
    _ensure()
    c = _cfg()
    df = pd.read_sql("SELECT * FROM v_coupons ORDER BY date, kasa, seq", engine())
    out = {}
    for kasa in ("seans", "sistem"):
        d = df[df["kasa"] == kasa]
        done = d[d["status"].isin(["kazandı", "kaybetti"])]
        bank = float(done["bank_after"].iloc[-1]) if len(done) else c["start"]
        resets, prev = 0, c["start"]
        for r in done.itertuples():   # kasa bitip 1000 ile yeniden başlanan kuponlar
            if prev < (0.5 if kasa == "seans" else (r.stake or 0)):
                resets += 1
            prev = r.bank_after
        out[kasa] = {"bank": bank, "n": int(len(done)), "won": int((done["status"] == "kazandı").sum()),
                     "open": int((d["status"] == "açık").sum()), "resets": max(resets, 0),
                     "history": [(r.date, r.seq, float(r.bank_after)) for r in done.itertuples()]}
    return out
