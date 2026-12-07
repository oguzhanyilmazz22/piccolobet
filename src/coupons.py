"""Günün kuponları — modelin en güvendiği tahminlerden.

  surpriz  : 6 maç; 6+ gol / İY-MS 1/2, 2/1 / iki yarıda KG Var seçeneklerinden her maçta en olası olan
  guvenli  : 2–3 maç, toplam oran 1.50–1.65, tutma olasılığı en yüksek
  karisik  : maç sayısı serbest, toplam oran 8–10, tutma olasılığı en yüksek (tam arama / knapsack)
  korner   : 4 maç, her maçta en olası toplam korner seçeneği

Yalnızca başlamamış maçlar kullanılır. Bir kuponun herhangi bir maçı başladıysa kupon donar, sonraki
güncellemelerde değişmez. Tahmini tutma olasılığı = maç olasılıklarının çarpımı (bağımsızlık varsayımı).
"""
from __future__ import annotations

import itertools
import json
import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.config import get_logger, load_config
from src.db import engine, execute

log = get_logger("coupons")

SCHEMA = """CREATE TABLE IF NOT EXISTS coupons (
    id TEXT PRIMARY KEY, date TEXT, type TEXT, legs TEXT, total_odds REAL, est_prob REAL, created_at TEXT)"""

TYPES = {
    "guvenli": "🛡️ 1.50 Kuponu",
    "karisik": "🎯 Karışık 8–10 Oran",
    "korner": "🚩 Korner Kuponu (4 maç)",
    "surpriz": "🎲 Sürpriz 6 Maç — sistem 3-4-5-6",
}


def _cfg():
    c = load_config().get("kuponlar", {}) or {}
    return {"g_min": c.get("guvenli_min_oran", 1.50), "g_max": c.get("guvenli_max_oran", 1.65),
            "k_min": c.get("karisik_min_oran", 8.0), "k_max": c.get("karisik_max_oran", 10.0),
            "k_min_prob": c.get("karisik_min_olasilik", 0.30), "k_max_legs": c.get("karisik_max_mac", 12)}


def _ensure():
    with engine().begin() as c:
        c.execute(text(SCHEMA))


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def pool(day: str, now_utc: str | None = None) -> pd.DataFrame:
    """Başlamamış maçların, oranı bültende açık tüm seçenekleri (ana bahisler + özel bahisler)."""
    now_utc = now_utc or _now_utc()
    eng = engine()
    p = pd.read_sql("""SELECT p.fixture_id, f.time, f.kickoff_utc, p.home, p.away, p.league, p.market, p.outcome, p.prob,
                       p.cur_odds AS odds, p.p_dc, p.p_odds, p.p_sim, 'P' AS src
                       FROM predictions p JOIN fixtures f USING(fixture_id) WHERE p.run_date=:d""", eng, params={"d": day})
    s = pd.read_sql("""SELECT s.fixture_id, f.time, f.kickoff_utc, s.home, s.away, s.league, s.kind AS market, s.selection AS outcome,
                       s.prob, s.odds, 'S' AS src FROM special_predictions s JOIN fixtures f USING(fixture_id)
                       WHERE s.run_date=:d""", eng, params={"d": day})
    d = pd.concat([p, s], ignore_index=True)
    d = d[d["odds"].notna() & (d["odds"] > 1.01) & (d["kickoff_utc"] > now_utc)]
    return d


def _legs(rows) -> list[dict]:
    return [{"fixture_id": r["fixture_id"], "time": r["time"], "kickoff_utc": r["kickoff_utc"], "home": r["home"],
             "away": r["away"], "league": r["league"], "market": r["market"], "outcome": r["outcome"],
             "odds": round(float(r["odds"]), 2), "prob": round(float(r["prob"]), 4), "src": r["src"]}
            for r in sorted(rows, key=lambda r: (r["time"], r["home"]))]


def build_guvenli(d: pd.DataFrame, c) -> list[dict] | None:
    cand = d[(d["src"] == "P") | (d["market"] == "KORNER")]
    cand = cand[cand["prob"] >= 0.70].sort_values("prob", ascending=False).groupby("fixture_id").head(3)
    recs = cand.to_dict("records")
    best = None
    for k in (2, 3):
        for combo in itertools.combinations(recs, k):
            if len({r["fixture_id"] for r in combo}) < k:
                continue
            o = float(np.prod([r["odds"] for r in combo]))
            if not (c["g_min"] <= o <= c["g_max"]):
                continue
            pr = float(np.prod([r["prob"] for r in combo]))
            if best is None or (pr, -o) > best[0]:
                best = ((pr, -o), combo)
    return _legs(best[1]) if best else None


def build_karisik(d: pd.DataFrame, c) -> list[dict] | None:
    """max Σlog p  öyle ki  log(8) <= Σlog o <= log(10); her maçtan en fazla 1 seçim (0.01'lik log-oran kovaları)."""
    cand = d[d["prob"] >= c["k_min_prob"]]
    cand = cand[(cand["market"] != "KORNER") | (cand["prob"] >= 0.60)]   # korner modeli düşük olasılıkta zayıf
    lo, hi = math.log(c["k_min"]), math.log(c["k_max"])
    B = int(hi / 0.01) + 2
    NEG = -1e18
    dp = [(0.0, ())] + [(NEG, ())] * B           # dp[b] = (en iyi Σlog p, seçim indeksleri)
    recs = cand.to_dict("records")
    by_fix = {}
    for i, r in enumerate(recs):
        by_fix.setdefault(r["fixture_id"], []).append(i)
    for fid, idxs in by_fix.items():
        new = list(dp)
        for b, (val, sel) in enumerate(dp):
            if val == NEG or len(sel) >= c["k_max_legs"]:
                continue
            for i in idxs:
                lb = b + max(1, round(math.log(recs[i]["odds"]) / 0.01))
                if lb > B:
                    continue
                v = val + math.log(recs[i]["prob"])
                if v > new[lb][0]:
                    new[lb] = (v, sel + (i,))
        dp = new
    best = None
    for b in range(int(lo / 0.01), B + 1):
        val, sel = dp[b]
        if val == NEG or not sel:
            continue
        o = float(np.prod([recs[i]["odds"] for i in sel]))
        if lo - 1e-9 <= math.log(o) <= hi + 1e-9 and (best is None or val > best[0]):
            best = (val, sel)
    return _legs([recs[i] for i in best[1]]) if best else None


def build_korner(d: pd.DataFrame, n: int = 4) -> list[dict] | None:
    cand = d[d["market"] == "KORNER"]
    if cand["fixture_id"].nunique() < n:
        return None
    best = cand.loc[cand.groupby("fixture_id")["prob"].idxmax()].sort_values("prob", ascending=False).head(n)
    return _legs(best.to_dict("records"))


def build_surpriz(d: pd.DataFrame, n: int = 6, min_n: int = 3) -> list[dict] | None:
    m = ((d["market"] == "GOL6") & (d["outcome"] == "Üst 5.5")) | ((d["market"] == "IYMS") & d["outcome"].isin(["1/2", "2/1"])) \
        | ((d["market"] == "IKIYARI_KG") & (d["outcome"] == "Var"))
    cand = d[m]
    if cand["fixture_id"].nunique() < min_n:   # maç az olan günlerde eldeki kadar (en az 3)
        return None
    best = cand.loc[cand.groupby("fixture_id")["prob"].idxmax()].sort_values("prob", ascending=False).head(n)
    return _legs(best.to_dict("records"))


def p_at_least(probs: list[float], k: int) -> float:
    """En az k seçimin tutma olasılığı (bağımsız, Poisson-binom)."""
    dist = [1.0]
    for p in probs:
        nd = [0.0] * (len(dist) + 1)
        for i, v in enumerate(dist):
            nd[i] += v * (1 - p)
            nd[i + 1] += v * p
        dist = nd
    return float(sum(dist[k:]))


def build(day: str, now_utc: str | None = None):
    """Günün kuponlarını kur/güncelle. Maçı başlamış kupon donuk kalır."""
    _ensure()
    now_utc = now_utc or _now_utc()
    c = _cfg()
    d = pool(day, now_utc)
    exist = pd.read_sql("SELECT * FROM coupons WHERE date=:d", engine(), params={"d": day}).set_index("type")
    builders = {"guvenli": lambda: build_guvenli(d, c), "karisik": lambda: build_karisik(d, c),
                "korner": lambda: build_korner(d), "surpriz": lambda: build_surpriz(d)}
    ts = datetime.now().isoformat(timespec="seconds")
    for t, fn in builders.items():
        if t in exist.index:
            legs_old = json.loads(exist.loc[t, "legs"])
            if any(l["kickoff_utc"] <= now_utc for l in legs_old):
                continue   # kupon başladı: donuk
        legs = fn()
        if not legs:
            if t in exist.index:
                execute("DELETE FROM coupons WHERE id=:id", {"id": f"{day}-{t}"})
            continue
        execute("""INSERT OR REPLACE INTO coupons (id, date, type, legs, total_odds, est_prob, created_at)
                   VALUES (:id,:d,:t,:l,:o,:p,:c)""",
                {"id": f"{day}-{t}", "d": day, "t": t, "l": json.dumps(legs, ensure_ascii=False),
                 "o": float(np.prod([l["odds"] for l in legs])),
                 "p": p_at_least([l["prob"] for l in legs], 3) if t == "surpriz" else float(np.prod([l["prob"] for l in legs])),
                 "c": ts})
    log.info("Kuponlar güncellendi: %s", day)


def leg_hit(leg) -> int | str | None:
    """1 tuttu, 0 tutmadı, None bekliyor, 'E' ertelendi (oran 1.00 sayılır)."""
    st = pd.read_sql("SELECT status FROM fixtures WHERE fixture_id=:f", engine(), params={"f": leg["fixture_id"]})
    if not st.empty and st["status"].iloc[0] == "ERT":
        return "E"
    if leg["src"] == "P":
        q = "SELECT hit FROM predictions WHERE fixture_id=:f AND market=:m AND outcome=:o"
    else:
        q = "SELECT hit FROM special_predictions WHERE fixture_id=:f AND kind=:m AND selection=:o"
    r = pd.read_sql(q, engine(), params={"f": leg["fixture_id"], "m": leg["market"], "o": leg["outcome"]})
    if r.empty or pd.isna(r["hit"].iloc[0]):
        return None
    return int(r["hit"].iloc[0])


def load(day: str) -> pd.DataFrame:
    _ensure()
    df = pd.read_sql("SELECT * FROM coupons WHERE date=:d", engine(), params={"d": day})
    if df.empty:
        return df
    df["order"] = df["type"].map({t: i for i, t in enumerate(TYPES)})
    return df.sort_values("order")


def status(legs: list[dict], ctype: str = "") -> tuple[str, list]:
    hits = [leg_hit(l) for l in legs]
    if ctype == "surpriz":   # sistem 3-4-5-6: en az 3 tutan kazandırır (ertelenen = tuttu sayılır, oran 1.00)
        won, lost = sum(h in (1, "E") for h in hits), sum(h == 0 for h in hits)
        if won >= 3:
            return "kazandı", hits
        if len(hits) - lost < 3:
            return "kaybetti", hits
        return "açık", hits
    if any(h == 0 for h in hits):
        return "kaybetti", hits
    if all(h in (1, "E") for h in hits):
        return "kazandı", hits
    return "açık", hits
