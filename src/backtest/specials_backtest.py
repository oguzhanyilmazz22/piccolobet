"""Özel bahisler (korner, iki yarıda KG, 6+ gol) için walk-forward backtest.

python -m src.backtest.specials_backtest
"""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, REPORTS, get_logger, load_config
from src.features.odds_features import devig_dict
from src.fetch.history import load_matches
from src.models.odds_implied import implied_lambdas
from src.models.poisson import DixonColes
from src.models.specials import (CORNER_LINES, SCORES, SpecialsCalibrator, corner_long, first_half_share,
                                 fit_corner_model, raw_specials, score_key, score_long,
                                 HTFT, htft_col, htft_long)

log = get_logger("specials_bt")
START, EVAL = "2022-07-01", "2023-07-01"


def market_lambdas(r):
    ms = devig_dict({"1": r.o_h, "X": r.o_d, "2": r.o_a}) if pd.notna(r.o_h) else {}
    if not ms:
        return None, None
    ou = devig_dict({"Alt": r.o_under25, "Üst": r.o_over25}) if pd.notna(r.o_over25) else {}
    return implied_lambdas(ms["1"], ms["X"], ms["2"], ou.get("Üst") if ou else None)


def generate() -> pd.DataFrame:
    cfg = load_config()
    mt = load_matches()
    mt = mt[mt["league"].isin(cfg["leagues"])].reset_index(drop=True)
    import bisect
    goals, corners, shares = {}, {}, {}
    vy = cfg.get("veri_yeterlilik", {}) or {}
    min_team, min_corner = vy.get("min_takim_maci", 8), vy.get("min_korner_maci", 8)
    tdates, cdates = {}, {}

    def n_recent(store, lg, team, d):
        ds = store.get((lg, team), [])
        return len(ds) - bisect.bisect_left(ds, (pd.Timestamp(d) - pd.Timedelta(days=365)).strftime("%Y-%m-%d"))

    for r in mt[mt["date"] < START].itertuples():
        for t in (r.home, r.away):
            tdates.setdefault((r.league, t), []).append(r.date)
            if pd.notna(r.hc):
                cdates.setdefault((r.league, t), []).append(r.date)
    out = []
    days = sorted(mt.loc[mt["date"] >= START, "date"].unique())
    for i, d in enumerate(days):
        today = mt[mt["date"] == d]
        for r in today.itertuples():
            last = goals.get(r.league)
            if last is None or (pd.Timestamp(d) - pd.Timestamp(last[0])).days >= 7:
                lo = (pd.Timestamp(d) - pd.Timedelta(days=cfg["train_window_days"])).strftime("%Y-%m-%d")
                tr = mt[(mt["league"] == r.league) & (mt["date"] < d) & (mt["date"] >= lo)]
                ok = len(tr) >= 150   # veri yoksa tahmin yok
                goals[r.league] = (d, DixonColes(cfg["half_life_days"]).fit(tr, d) if ok else None)
                corners[r.league] = fit_corner_model(tr, d, cfg["half_life_days"]) if ok else None
                shares[r.league] = first_half_share(tr)
            dc = goals[r.league][1]
            if dc is None or min(n_recent(tdates, r.league, r.home, d), n_recent(tdates, r.league, r.away, d)) < min_team:
                continue
            corner_ok = min(n_recent(cdates, r.league, r.home, d), n_recent(cdates, r.league, r.away, d)) >= min_corner
            lh_dc, la_dc = dc.expected_goals(r.home, r.away)
            lh_mk, la_mk = market_lambdas(r)
            cm = corners.get(r.league)
            cmu = cdisp = None
            if cm is not None and corner_ok:
                a, b = cm[0].expected_goals(r.home, r.away)
                cmu, cdisp = a + b, cm[1]
            sp = raw_specials(lh_dc, la_dc, dc.rho, lh_mk, la_mk, shares[r.league], cmu, cdisp)
            row = {"match_id": r.match_id, "date": d, "league": r.league, "home": r.home, "away": r.away,
                   "bh_raw": sp["bh"], "six_raw": sp["six"], "corner_mu": cmu,
                   "six_hit": int(r.fthg + r.ftag >= 6), "has_odds": lh_mk is not None,
                   "bh_hit": (int(r.hthg > 0 and r.htag > 0 and (r.fthg - r.hthg) > 0 and (r.ftag - r.htag) > 0)
                              if pd.notna(r.hthg) else np.nan),
                   "corners_total": (r.hc + r.ac) if pd.notna(r.hc) else np.nan}
            for L, p in sp.get("corners", {}).items():
                row[f"c{int(L * 10)}_raw"] = p
            if pd.notna(r.hthg):
                ht = "1" if r.hthg > r.htag else ("X" if r.hthg == r.htag else "2")
                ft = "1" if r.fthg > r.ftag else ("X" if r.fthg == r.ftag else "2")
            for k in HTFT:
                row[htft_col(k) + "_raw"] = sp["htft"][k]
                row[htft_col(k) + "_hit"] = int(ht + "/" + ft == k) if pd.notna(r.hthg) else np.nan
            for sc in SCORES:
                row[f"sc{sc[0]}{sc[1]}_raw"] = sp["scores"][score_key(sc)]
                row[f"sc{sc[0]}{sc[1]}_hit"] = int(r.fthg == sc[0] and r.ftag == sc[1])
            out.append(row)
        for r in today.itertuples():   # takım tarihlerini günün sonunda ekle (geleceği görme yok)
            for t in (r.home, r.away):
                tdates.setdefault((r.league, t), []).append(d)
                if pd.notna(r.hc):
                    cdates.setdefault((r.league, t), []).append(d)
        if i % 150 == 0:
            log.info("Özel backtest: %s (%d/%d)", d, i, len(days))
    return pd.DataFrame(out)


def walk_forward(bt: pd.DataFrame) -> pd.DataFrame:
    bt = bt.copy()
    bt["month"] = bt["date"].str[:7]
    res = []
    for mo in sorted(bt.loc[bt["date"] >= EVAL, "month"].unique()):
        cal = SpecialsCalibrator().fit(bt[bt["month"] < mo])
        te = bt[bt["month"] == mo].copy()
        te["bh"] = cal.predict("bh", te["bh_raw"])
        te["six"] = cal.predict("six", te["six_raw"])
        for kk in HTFT:
            c = htft_col(kk)
            if c + "_raw" in te:
                te[c] = cal.predict("htft", te[c + "_raw"])
        for sc in SCORES:
            k = f"sc{sc[0]}{sc[1]}"
            if f"{k}_raw" in te:
                te[k] = cal.predict("score", te[f"{k}_raw"])
        for L in CORNER_LINES:
            col = f"c{int(L * 10)}_raw"
            if col in te:
                m = te[col].notna()
                te.loc[m, f"c{int(L * 10)}"] = cal.predict("corner", te.loc[m, col])
        res.append(te)
    return pd.concat(res, ignore_index=True)


def corner_picks(df: pd.DataFrame) -> pd.DataFrame:
    """Her maç için en olası korner seçeneği (çizgi × Alt/Üst)."""
    rows = []
    for r in df.dropna(subset=["corners_total", "c95"]).itertuples():
        best = None
        for L in CORNER_LINES:
            po = getattr(r, f"c{int(L * 10)}")
            for side, p in (("Üst", po), ("Alt", 1 - po)):
                if best is None or p > best[2]:
                    best = (L, side, p)
        L, side, p = best
        hit = r.corners_total > L if side == "Üst" else r.corners_total < L
        rows.append({"match_id": r.match_id, "date": r.date, "line": L, "side": side, "prob": p, "hit": int(hit)})
    return pd.DataFrame(rows)


def pct(x):
    return "—" if x is None or pd.isna(x) else f"%{100 * x:.1f}"


def report(pred: pd.DataFrame) -> dict:
    L = [f"# Özel Bahisler Backtest — {date.today():%d.%m.%Y}", "",
         f"Dönem: {pred['date'].min()} → {pred['date'].max()} (walk-forward), {pred['match_id'].nunique():,} maç".replace(",", "."), ""]
    summ = {}
    # Korner
    cp = corner_picks(pred)
    cp["bin"] = pd.cut(cp["prob"], [0, .6, .7, .8, .85, .9, .95, 1.001], right=False,
                       labels=["<%60", "%60–70", "%70–80", "%80–85", "%85–90", "%90–95", "%95+"])
    g = cp.groupby("bin", observed=False).agg(n=("hit", "size"), p=("prob", "mean"), hit=("hit", "mean"))
    L += ["## Toplam korner (her maçın en olası seçeneği, çizgiler 7.5–11.5)", "",
          "| Model dedi | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|"]
    L += [f"| {i} | {int(r.n)} | {pct(r.p)} | {pct(r.hit)} |" for i, r in g.iterrows() if r.n]
    cl = corner_long(pred.rename(columns={f"c{int(x * 10)}": f"c{int(x * 10)}_cal" for x in CORNER_LINES}))
    summ["corner_bins"] = g.reset_index().astype(str).to_dict("records")
    # tüm çizgilerde kalibrasyon
    allc = []
    for Lc in CORNER_LINES:
        c = f"c{int(Lc * 10)}"
        d = pred.dropna(subset=[c, "corners_total"])
        allc.append(pd.DataFrame({"p": d[c], "y": (d["corners_total"] > Lc).astype(int)}))
        allc.append(pd.DataFrame({"p": 1 - d[c], "y": (d["corners_total"] < Lc).astype(int)}))
    allc = pd.concat(allc)
    gb = allc.groupby(pd.cut(allc["p"], np.linspace(0, 1, 11)), observed=False).agg(n=("y", "size"), p=("p", "mean"), y=("y", "mean"))
    L += ["", "Tüm korner seçenekleri (her çizgi, Alt ve Üst):", "", "| Aralık | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|"]
    L += [f"| {i} | {int(r.n)} | {pct(r.p)} | {pct(r.y)} |" for i, r in gb.iterrows() if r.n >= 30]
    # İki yarıda KG ve 6+
    for key, name, base in (("bh", "Her iki yarıda KG Var", "bh_hit"), ("six", "6+ gol (5.5 Üst)", "six_hit")):
        d = pred.dropna(subset=[base])
        d = d.assign(dec=pd.qcut(d[key], 10, labels=[f"D{i}" for i in range(1, 11)]))
        g = d.groupby("dec", observed=False).agg(n=(base, "size"), p=(key, "mean"), hit=(base, "mean"),
                                                  lo=(key, "min"), hi=(key, "max"))
        # her gün en olası 5 maç
        top = d.sort_values(key, ascending=False).groupby("date").head(5)
        L += ["", f"## {name}", "", f"Taban oran (tüm maçlar): {pct(d[base].mean())} | "
              f"Her gün en olası 5 maç: {pct(top[base].mean())} (n={len(top)}, ort. tahmin {pct(top[key].mean())}) | "
              f"Olasılığı ≥%15 olanlar: {pct(d.loc[d[key] >= .15, base].mean())} (n={int((d[key] >= .15).sum())})", "",
              "| Dilim (düşük→yüksek) | Olasılık aralığı | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|---|"]
        L += [f"| {i} | {pct(r.lo)}–{pct(r.hi)} | {int(r.n)} | {pct(r.p)} | {pct(r.hit)} |" for i, r in g.iterrows()]
        summ[key] = {"base": float(d[base].mean()), "top5": float(top[base].mean()), "top5_p": float(top[key].mean()),
                     "top5_n": int(len(top)), "deciles": g.reset_index().astype(str).to_dict("records")}
    # İY/MS
    hl = htft_long(pred, suffix="")
    if len(hl):
        L += ["", "## İlk Yarı / Maç Sonu (1/2, 2/1, 1/0, 2/0, 0/0)", "",
              "| İY/MS | n | Ort. tahmin | Gerçekleşen | Olasılığı en yüksek %10'luk dilim (tahmin → gerçekleşen) |", "|---|---|---|---|---|"]
        summ["htft"] = {}
        for k, g in hl.groupby("sel", sort=False):
            top = g[g["p_raw"] >= g["p_raw"].quantile(0.9)]
            L.append(f"| {k.replace('X', '0')} | {len(g)} | {pct(g['p_raw'].mean())} | {pct(g['hit'].mean())} | "
                     f"{pct(top['p_raw'].mean())} → {pct(top['hit'].mean())} (n={len(top)}) |")
            summ["htft"][k] = {"p": float(g["p_raw"].mean()), "hit": float(g["hit"].mean()),
                               "top_p": float(top["p_raw"].mean()), "top_hit": float(top["hit"].mean())}
    # Maç skorları
    sl = score_long(pred, suffix="")
    if len(sl):
        L += ["", "## Maç skoru (2-1, 1-2, 2-0, 1-0, 0-0)", "",
              "| Skor | n | Ort. tahmin | Gerçekleşen | Maçın en olası skoru seçildiğinde (n / tuttu) |", "|---|---|---|---|---|"]
        best = sl.loc[sl.groupby("match_id")["p_raw"].idxmax()]
        summ["scores"] = {}
        for sc, g in sl.groupby("score", sort=False):
            b = best[best["score"] == sc]
            L.append(f"| {sc} | {len(g)} | {pct(g['p_raw'].mean())} | {pct(g['hit'].mean())} | {len(b)} / {pct(b['hit'].mean()) if len(b) else '—'} |")
            summ["scores"][sc] = {"p": float(g["p_raw"].mean()), "hit": float(g["hit"].mean())}
        sb = sl.assign(b=pd.cut(sl["p_raw"], [0, .05, .08, .11, .14, .17, 1], right=False))
        g = sb.groupby("b", observed=False).agg(n=("hit", "size"), p=("p_raw", "mean"), h=("hit", "mean"))
        L += ["", "Tüm skor tahminlerinde kalibrasyon:", "", "| Olasılık | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|"]
        L += [f"| {i} | {int(r.n)} | {pct(r.p)} | {pct(r.h)} |" for i, r in g.iterrows() if r.n]
        summ["score_best_hit"] = float(best["hit"].mean())
    out = REPORTS / "backtest"
    out.mkdir(exist_ok=True)
    (out / "ozel_bahisler.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (MODELS_DIR / "specials_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1))
    return summ


def main(reuse: bool = False):
    p = MODELS_DIR / "specials_base.parquet"
    if reuse and p.exists():
        bt = pd.read_parquet(p)
    else:
        bt = generate()
        bt.to_parquet(p)
    pred = walk_forward(bt)
    pred.to_parquet(MODELS_DIR / "specials_backtest.parquet")
    report(pred)
    SpecialsCalibrator().fit(bt).save(MODELS_DIR / "specials.pkl")
    log.info("Özel backtest tamam -> reports/backtest/ozel_bahisler.md")


if __name__ == "__main__":
    import sys
    main("--reuse" in sys.argv)
