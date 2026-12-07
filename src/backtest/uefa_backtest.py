"""UEFA Elo-gol modeli için sezon sezon (walk-forward) test.

python -m src.backtest.uefa_backtest
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, REPORTS, get_logger
from src.models.markets.base import get_markets
from src.models.poisson import score_matrix
from src import uefa as U

log = get_logger("uefa_bt")
MARKETS = ["MS", "CS", "KG", "O15", "O25", "O35"]
TR = {"MS": "Maç Sonucu", "CS": "Çifte Şans", "KG": "Karşılıklı Gol", "O15": "1.5 Gol", "O25": "2.5 Gol", "O35": "3.5 Gol"}


def season_of(d: str) -> int:
    y, m = int(d[:4]), int(d[5:7])
    return y if m >= 7 else y - 1


def run():
    book = U.EloBook(U.load_elo())
    hist = U.attach_elo(book, U.load_history())
    hist["season"] = hist["date"].map(season_of)
    log.info("UEFA geçmişi: %d maç (Elo'lu), sezon %s–%s", len(hist), hist.season.min(), hist.season.max())
    mk = get_markets(MARKETS)
    rows = []
    for s in sorted(hist["season"].unique()):
        tr, te = hist[hist.season < s], hist[hist.season == s]
        if len(tr) < 300 or te.empty:
            continue
        coef = U.fit_coef(tr)
        for r in te.itertuples():
            lh = np.exp(coef["a"] + coef["b"] * r.d)
            la = np.exp(coef["c"] + coef["e"] * r.d)
            m = score_matrix(lh, la, U.RHO)
            for market in mk:
                p = market.prob_from_score_matrix(m)
                won = market.settle((int(r.fthg), int(r.ftag)))
                best = max(p, key=p.get)
                for oc, pv in p.items():
                    rows.append({"season": s, "market": market.code, "outcome": oc, "prob": pv,
                                 "hit": int(won[oc]), "pick": int(oc == best), "match": f"{r.date}|{r.home}|{r.away}"})
    pr = pd.DataFrame(rows)
    pk = pr[pr.pick == 1]
    out = {"matches": int(pk["match"].nunique()), "seasons": [int(pk.season.min()), int(pk.season.max())]}
    L = ["# UEFA Elo-gol modeli — sezon sezon test", "",
         f"Test: {out['seasons'][0]}–{out['seasons'][1]} sezonları, {out['matches']:,} maç (her sezon yalnız önceki "
         "sezonlarla eğitildi). Elo puanı olmayan takımların maçları dahil değil.".replace(",", "."), "",
         "## Olasılık aralığına göre (her maç × bahis türünde en olası seçenek)", "",
         "| Model dedi | n | Ort. tahmin | Gerçekleşen |", "|---|---|---|---|"]
    pk = pk.assign(bin=pd.cut(pk["prob"], [0, .5, .6, .7, .8, .9, 1.01], right=False,
                              labels=["<%50", "%50–60", "%60–70", "%70–80", "%80–90", "%90+"]))
    g = pk.groupby("bin", observed=False).agg(n=("hit", "size"), p=("prob", "mean"), h=("hit", "mean"))
    L += [f"| {i} | {int(r.n)} | %{100 * r.p:.1f} | %{100 * r.h:.1f} |" for i, r in g.iterrows() if r.n]
    out["by_bin"] = [{"bin": str(i), "n": int(r.n), "p": float(r.p), "hit": float(r.h)} for i, r in g.iterrows() if r.n]
    L += ["", "## Bahis türüne göre", "", "| Bahis | n | Ort. tahmin | Gerçekleşen | Brier (model) | Brier (sabit oran) |", "|---|---|---|---|---|---|"]
    out["by_market"] = {}
    for m, gg in pk.groupby("market"):
        allm = pr[pr.market == m]
        base = allm.groupby("outcome")["hit"].transform("mean")
        b_model = float(((allm.prob - allm.hit) ** 2).mean())
        b_base = float(((base - allm.hit) ** 2).mean())
        L.append(f"| {TR[m]} | {len(gg)} | %{100 * gg.prob.mean():.1f} | %{100 * gg.hit.mean():.1f} | {b_model:.4f} | {b_base:.4f} |")
        out["by_market"][m] = {"n": int(len(gg)), "p": float(gg.prob.mean()), "hit": float(gg.hit.mean()),
                               "brier": b_model, "brier_base": b_base}
    L += ["", "Brier: düşük = iyi. 'Sabit oran' = her seçeneğe geçmiş ortalama sıklığı veren tahminsiz kıyas.", ""]
    (REPORTS / "backtest").mkdir(exist_ok=True)
    (REPORTS / "backtest" / "uefa.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    coef = U.fit_coef(hist)
    out["coef"] = coef
    (MODELS_DIR / "uefa_model.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    log.info("UEFA testi tamam -> reports/backtest/uefa.md")
    return out


if __name__ == "__main__":
    run()
