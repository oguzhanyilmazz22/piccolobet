"""Zaman sıralı (walk-forward) backtest.

1) Temel tahminler: her gün için Dixon-Coles yalnızca o günden önceki maçlarla (haftalık yeniden)
   eğitilir; benzer-oran indeksi yalnızca geçmiş maçları içerir. -> base_predictions tablosu
2) Ensemble: her ay başında o aydan önceki temel tahminlerle eğitilir, o ayı tahmin eder.
3) Raporlar: olasılık aralığına göre isabet, bahis türü bazında isabet, kalibrasyon grafiği, ROI.

Çalıştırma:  python -m src.backtest.run_backtest [--reuse-base]
"""
from __future__ import annotations

import argparse
import json
from datetime import date

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, REPORTS, get_logger, load_config
from src.db import engine, execute
from src.fetch.history import load_matches
from src.models.base_preds import base_rows, historical_odds
from src.models.ensemble import Ensemble
from src.models.markets.base import get_markets
from src.models.poisson import DixonColes
from src.models.similar_odds import SimilarOddsIndex

log = get_logger("backtest")
BASE_START = "2022-07-01"   # temel tahminler (ensemble eğitimi için 1 sezon ısınma)
EVAL_START = "2023-07-01"   # değerlendirme: 2023-24, 2024-25, 2025-26 (+ 2026-27'nin oranlı kısmı)
REFIT_DAYS = 7
BINS = [0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]
BIN_LABELS = ["<%50", "%50–60", "%60–70", "%70–80", "%80–90", "%90+"]
MARKET_TR = {"MS": "Maç Sonucu", "CS": "Çifte Şans", "KG": "Karşılıklı Gol",
             "O15": "1.5 Gol", "O25": "2.5 Gol", "O35": "3.5 Gol"}


def add_to_index(idx: SimilarOddsIndex, day: pd.DataFrame, markets, cache: dict):
    for r in day.itertuples():
        rows = cache.get(r.match_id)
        if rows is None:
            rows = base_rows(r.league, r.home, r.away, historical_odds(r), markets, None, None)
        for b in rows:
            m = next(mm for mm in markets if mm.code == b["market"])
            won = m.settle((int(r.fthg), int(r.ftag)))[b["outcome"]]
            idx.add(r.league, b["market"], b["outcome"], b["fair_odds"], won)


def generate_base(start: str = BASE_START) -> pd.DataFrame:
    cfg = load_config()
    markets = get_markets(cfg["markets"])
    mt = load_matches(played_only=True)
    mt = mt[mt["league"].isin(cfg["leagues"])].reset_index(drop=True)
    idx = SimilarOddsIndex(cfg["odds_window"], cfg["min_similar_odds_sample"])
    hist = mt[(mt["date"] < start) & mt["o_h"].notna()]
    log.info("Benzer-oran indeksi ısındırılıyor: %d geçmiş maç", len(hist))
    for _, day in hist.groupby("date"):
        add_to_index(idx, day, markets, {})

    import bisect
    models: dict[str, tuple[str, DixonColes | None]] = {}
    min_team = (cfg.get("veri_yeterlilik", {}) or {}).get("min_takim_maci", 8)
    team_dates: dict[tuple[str, str], list[str]] = {}
    hist_all = mt[mt["date"] < start]
    for r in hist_all.itertuples():
        team_dates.setdefault((r.league, r.home), []).append(r.date)
        team_dates.setdefault((r.league, r.away), []).append(r.date)

    def n_recent(lg, team, d):
        ds = team_dates.get((lg, team), [])
        lo = (pd.Timestamp(d) - pd.Timedelta(days=365)).strftime("%Y-%m-%d")
        return len(ds) - bisect.bisect_left(ds, lo)

    out = []
    days = sorted(mt.loc[mt["date"] >= start, "date"].unique())
    for i, d in enumerate(days):
        day = mt[mt["date"] == d]
        cache = {}
        for r in day.itertuples():
            last = models.get(r.league)
            if last is None or (pd.Timestamp(d) - pd.Timestamp(last[0])).days >= REFIT_DAYS:
                lo = (pd.Timestamp(d) - pd.Timedelta(days=cfg["train_window_days"])).strftime("%Y-%m-%d")
                tr = mt[(mt["league"] == r.league) & (mt["date"] < d) & (mt["date"] >= lo)]
                # veri yoksa tahmin yok: ligde yeterli geçmiş yoksa model kurulmaz
                models[r.league] = (d, DixonColes(cfg["half_life_days"]).fit(tr, d) if len(tr) >= 150 else None)
            if pd.isna(r.o_h) or models[r.league][1] is None:
                continue  # oranı/verisi olmayan maç değerlendirmeye girmez (DC eğitiminde kullanılır)
            if n_recent(r.league, r.home, d) < min_team or n_recent(r.league, r.away, d) < min_team:
                continue  # canlıdaki kural: takımlardan birinin yeterli maçı yoksa tahmin yok
            rows = base_rows(r.league, r.home, r.away, historical_odds(r), markets, models[r.league][1], idx)
            cache[r.match_id] = rows
            for b in rows:
                m = next(mm for mm in markets if mm.code == b["market"])
                out.append({"match_id": r.match_id, "date": d, "league": r.league, **b,
                            "hit": int(m.settle((int(r.fthg), int(r.ftag)))[b["outcome"]])})
        add_to_index(idx, day[day["o_h"].notna()], markets, cache)
        for r in day.itertuples():   # takım maç tarihleri (o günden sonra kullanılmak üzere)
            team_dates.setdefault((r.league, r.home), []).append(d)
            team_dates.setdefault((r.league, r.away), []).append(d)
        if i % 100 == 0:
            log.info("Temel tahmin: %s (%d/%d gün, %d satır)", d, i, len(days), len(out))
    base = pd.DataFrame(out)
    base["odds"] = base["offered_odds"]
    execute("DELETE FROM base_predictions")
    cols = ["match_id", "date", "league", "market", "outcome", "p_dc", "p_odds", "p_sim", "sim_n", "hit"]
    b2 = base[cols].copy()
    b2["odds"] = base["offered_odds"]
    b2.to_sql("base_predictions", engine(), if_exists="append", index=False)
    base.to_parquet(MODELS_DIR / "base_predictions.parquet")
    return base


def walk_forward(base: pd.DataFrame, eval_start: str = EVAL_START) -> pd.DataFrame:
    base = base.copy()
    base["month"] = base["date"].str[:7]
    months = sorted(base.loc[base["date"] >= eval_start, "month"].unique())
    res = []
    for mo in months:
        tr = base[base["month"] < mo]
        te = base[base["month"] == mo]
        ens = Ensemble().fit(tr)
        te = te.copy()
        te["prob"] = ens.predict(te).to_numpy()
        res.append(te)
        log.info("Ensemble walk-forward %s: eğitim %d, test %d satır", mo, len(tr), len(te))
    return pd.concat(res, ignore_index=True)


def picks(df: pd.DataFrame, col: str = "prob") -> pd.DataFrame:
    """Her maç x market için en olası seçenek."""
    i = df.groupby(["match_id", "market"])[col].idxmax()
    return df.loc[i]


def summarize(pred: pd.DataFrame) -> dict:
    pk = picks(pred).copy()
    pk["bin"] = pd.cut(pk["prob"], BINS, labels=BIN_LABELS, right=False)
    by_bin = pk.groupby("bin", observed=False).agg(n=("hit", "size"), hit=("hit", "mean"), avg_p=("prob", "mean"))
    by_mkt = pk.groupby("market").agg(n=("hit", "size"), hit=("hit", "mean"), avg_p=("prob", "mean"))
    by_mkt_bin = pk.groupby(["market", "bin"], observed=False).agg(n=("hit", "size"), hit=("hit", "mean"),
                                                                   avg_p=("prob", "mean"))

    # olasılık kalitesi: tüm seçenekler üzerinde Brier & log-loss (model vs yalnız piyasa vs yalnız DC)
    def scores(col):
        p = pred[col].fillna(pred["p_odds"]).clip(1e-4, 1 - 1e-4)
        y = pred["hit"]
        return {"brier": float(((p - y) ** 2).mean()), "logloss": float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())}
    quality = {c: scores(c) for c in ("prob", "p_odds", "p_dc", "p_sim")}
    q_mkt = {mk: {c: float(((g[c].fillna(g["p_odds"]) - g["hit"]) ** 2).mean()) for c in ("prob", "p_odds", "p_dc", "p_sim")}
             for mk, g in pred.groupby("market")}

    # ROI (sabit 1 birim): oranı olan türler (MS, 2.5 Gol, Çifte Şans~sentetik)
    pk["value"] = pk["prob"] * pk["odds"] - 1
    roi = {}
    has = pk[pk["odds"].notna()]
    for name, sub in (("tümü", has), ("pozitif_değer", has[has["value"] > 0])):
        roi[name] = {"n": int(len(sub)), "roi": float((sub["hit"] * sub["odds"] - 1).mean()) if len(sub) else None}
        roi[name]["markets"] = {mk: {"n": int(len(g)), "roi": float((g["hit"] * g["odds"] - 1).mean())}
                                for mk, g in sub.groupby("market")}
    # tüm seçeneklerde kalibrasyon (10'luk dilimler)
    cal = pred.assign(b=pd.cut(pred["prob"], np.linspace(0, 1, 11), include_lowest=True)).groupby("b", observed=False).agg(
        n=("hit", "size"), pred=("prob", "mean"), real=("hit", "mean"))
    return {"by_bin": by_bin, "by_mkt": by_mkt, "by_mkt_bin": by_mkt_bin, "quality": quality,
            "q_mkt": q_mkt, "roi": roi, "cal": cal, "n_matches": int(pred["match_id"].nunique()),
            "period": (pred["date"].min(), pred["date"].max())}


def calibration_plot(pred: pd.DataFrame, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.5))
    ax = axes[0]
    ax.plot([0, 1], [0, 1], "--", color="#999", lw=1, label="mükemmel kalibrasyon")
    for col, lab, c in (("prob", "Ensemble (nihai)", "#1f6feb"), ("p_odds", "Yalnız açılış oranı", "#e3883d"),
                        ("p_dc", "Yalnız Dixon-Coles", "#2da44e")):
        g = pred.assign(b=pd.cut(pred[col], np.linspace(0, 1, 21))).groupby("b", observed=False).agg(
            p=(col, "mean"), r=("hit", "mean"), n=("hit", "size"))
        g = g[g["n"] >= 50]
        ax.plot(g["p"], g["r"], "o-", ms=3.5, lw=1.4, color=c, label=lab)
    ax.set_xlabel("Tahmin edilen olasılık"); ax.set_ylabel("Gerçekleşen oran")
    ax.set_title("Kalibrasyon — tüm bahis seçenekleri"); ax.legend(frameon=False, fontsize=9); ax.grid(alpha=.25)
    ax = axes[1]
    pk = picks(pred)
    ax.plot([0.3, 1], [0.3, 1], "--", color="#999", lw=1)
    for mk, g in pk.groupby("market"):
        gg = g.assign(b=pd.cut(g["prob"], np.linspace(0.3, 1, 15))).groupby("b", observed=False).agg(
            p=("prob", "mean"), r=("hit", "mean"), n=("hit", "size"))
        gg = gg[gg["n"] >= 40]
        ax.plot(gg["p"], gg["r"], "o-", ms=3, lw=1.2, label=MARKET_TR[mk])
    ax.set_xlabel("Seçilen tahminin olasılığı"); ax.set_ylabel("Gerçekleşen isabet")
    ax.set_title("Kalibrasyon — bahis türüne göre (en olası seçenek)"); ax.legend(frameon=False, fontsize=9); ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def pct(x):
    if x is None or pd.isna(x):
        return "—"
    return ("−" if x < 0 else "") + f"%{abs(100 * x):.1f}"


def write_report(s: dict, ens: Ensemble, path_md, plot_name):
    L = [f"# Backtest Sonuçları — {date.today():%d.%m.%Y}", "",
         f"Dönem: {s['period'][0]} → {s['period'][1]} (walk-forward, geleceği görmeden) | "
         f"Maç: {s['n_matches']:,}".replace("Maç: " + f"{s['n_matches']:,}", "Maç: " + f"{s['n_matches']:,}".replace(",", ".")), "",
         "Model aylık yeniden eğitildi; Dixon-Coles haftalık, sadece o tarihten önceki maçlarla.", "",
         "## Olasılık aralığına göre isabet (her maç × bahis türünde en olası seçenek)", "",
         "| Model dedi | Tahmin sayısı | Ortalama tahmin | Gerçekleşen |", "|---|---|---|---|"]
    for b, r in s["by_bin"].iterrows():
        if r["n"]:
            L.append(f"| {b} | {int(r['n']):,} | {pct(r['avg_p'])} | {pct(r['hit'])} |".replace(",", "."))
    L += ["", "## Bahis türü bazında", "", "| Bahis | Tahmin | Ortalama tahmin | Gerçekleşen | Brier (model) | Brier (yalnız oran) |",
          "|---|---|---|---|---|---|"]
    for mk, r in s["by_mkt"].iterrows():
        q = s["q_mkt"][mk]
        L.append(f"| {MARKET_TR[mk]} | {int(r['n']):,} | {pct(r['avg_p'])} | {pct(r['hit'])} | {q['prob']:.4f} | {q['p_odds']:.4f} |".replace(",", "."))
    L += ["", "## Bahis türü × olasılık aralığı", "", "| Bahis | Aralık | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|---|"]
    for (mk, b), r in s["by_mkt_bin"].iterrows():
        if r["n"] >= 20:
            L.append(f"| {MARKET_TR[mk]} | {b} | {int(r['n'])} | {pct(r['avg_p'])} | {pct(r['hit'])} |")
    q = s["quality"]
    L += ["", "## Olasılık kalitesi (tüm seçenekler, düşük = iyi)", "", "| Model | Brier | Log-loss |", "|---|---|---|"]
    for c, lab in (("prob", "Ensemble (nihai)"), ("p_odds", "Yalnız açılış oranı"), ("p_dc", "Yalnız Dixon-Coles"), ("p_sim", "Yalnız benzer oran")):
        L.append(f"| {lab} | {q[c]['brier']:.4f} | {q[c]['logloss']:.4f} |")
    L += ["", "## Teorik ROI (sabit 1 birim, açılış oranıyla)", "",
          "KG, 1.5 ve 3.5 Gol için geçmiş oran verisi olmadığından ROI yalnızca MS, 2.5 Gol ve Çifte Şans "
          "(1X2 oranlarından türetilmiş yaklaşık oran) için hesaplandı.", "",
          "| Grup | Bahis | n | ROI |", "|---|---|---|---|"]
    for g, v in s["roi"].items():
        L.append(f"| {g} | toplam | {v['n']:,} | {pct(v['roi'])} |".replace(",", "."))
        for mk, mv in v["markets"].items():
            L.append(f"| {g} | {MARKET_TR[mk]} | {mv['n']:,} | {pct(mv['roi'])} |".replace(",", "."))
    L += ["", f"![Kalibrasyon]({plot_name})", "", "## Ensemble ağırlıkları (lojistik regresyon katsayıları, logit ölçeği)", "",
          "| Seçenek | Dixon-Coles | Açılış oranı | Benzer oran | Sabit |", "|---|---|---|---|---|"]
    for k, w in ens.weights.items():
        L.append(f"| {k[0]} {k[1]} | {w['p_dc']} | {w['p_odds']} | {w['p_sim']} | {w['intercept']} |")
    path_md.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(reuse_base: bool = False):
    p = MODELS_DIR / "base_predictions.parquet"
    if reuse_base and p.exists():
        base = pd.read_parquet(p)
        if "odds" not in base:
            base["odds"] = base["offered_odds"]
    else:
        base = generate_base()
    pred = walk_forward(base)
    pred.to_parquet(MODELS_DIR / "backtest_predictions.parquet")
    from src.models.banko import save_stats
    save_stats(pred)
    s = summarize(pred)
    final = Ensemble().fit(base)
    final.save(MODELS_DIR / "ensemble.pkl")
    out = REPORTS / "backtest"
    out.mkdir(exist_ok=True)
    calibration_plot(pred, out / "kalibrasyon.png")
    write_report(s, final, out / "backtest.md", "kalibrasyon.png")
    js = {k: (v.reset_index().astype(str).to_dict("records") if isinstance(v, pd.DataFrame) else v) for k, v in s.items()}
    (MODELS_DIR / "backtest_summary.json").write_text(json.dumps(js, ensure_ascii=False, indent=1, default=str))
    log.info("Backtest tamam -> %s", out / "backtest.md")
    return s


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse-base", action="store_true")
    main(ap.parse_args().reuse_base)
