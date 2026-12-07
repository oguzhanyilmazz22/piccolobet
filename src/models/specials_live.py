"""Günlük akış için özel bahis tahminleri: korner, her iki yarıda KG, 6+ gol."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, get_logger
from src.features.odds_features import devig_dict
from src.models.odds_implied import implied_lambdas
from src.models.specials import SpecialsCalibrator, first_half_share, fit_corner_model, raw_specials

log = get_logger("specials")
LIVE_CORNER_LINES = [6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5]


def _mk_lambdas(od: dict):
    ms = devig_dict(od.get("MS", {}))
    if not ms:
        return None, None
    ou = devig_dict(od.get("O25", {}))
    return implied_lambdas(ms["1"], ms["X"], ms["2"], ou.get("Üst") if ou else None)


def compute(fx: pd.DataFrame, mt: pd.DataFrame, open_o: dict, cur_o: dict, dcs: dict, cfg: dict) -> pd.DataFrame:
    p = MODELS_DIR / "specials.pkl"
    cal = SpecialsCalibrator.load(p) if p.exists() else SpecialsCalibrator()
    lo = (pd.Timestamp(fx["date"].iloc[0]) - pd.Timedelta(days=cfg["train_window_days"])).strftime("%Y-%m-%d")
    corner_models, shares = {}, {}
    for lg in fx["league"].unique():
        tr = mt[(mt["league"] == lg) & (mt["date"] >= lo)]
        corner_models[lg] = fit_corner_model(tr, fx["date"].iloc[0], cfg["half_life_days"])
        shares[lg] = first_half_share(tr)
    # "veri yoksa tahmin yok": takım başına son 365 günde yeterli korner verisi
    min_c = (cfg.get("veri_yeterlilik", {}) or {}).get("min_korner_maci", 8)
    rc = mt[(mt["date"] >= (pd.Timestamp(fx["date"].iloc[0]) - pd.Timedelta(days=365)).strftime("%Y-%m-%d"))
            & mt["hc"].notna()]
    ccnt = pd.concat([rc[["league", "home"]].rename(columns={"home": "t"}),
                      rc[["league", "away"]].rename(columns={"away": "t"})]).value_counts()
    rows = []
    for f in fx.itertuples():
        od, cu = open_o.get(f.fixture_id, {}), cur_o.get(f.fixture_id, {})
        dc = dcs.get(f.league)
        if dc is None:
            continue
        lh_dc, la_dc = dc.expected_goals(f.home_fd, f.away_fd)
        lh_mk, la_mk = _mk_lambdas(od)
        from src.uefa import COMPS as UEFA_COMPS
        if f.league in UEFA_COMPS:   # UEFA: gol beklentisi piyasadan (Elo gol modeli gol bahislerinde zayıf)
            if lh_mk is None:
                continue
            lh_dc = la_dc = None
        cm = corner_models.get(f.league)
        cmu = cdisp = None
        if cm is not None:
            a, b = cm[0].expected_goals(f.home_fd, f.away_fd)
            cmu, cdisp = a + b, cm[1]
        from src.models.specials import corner_over_probs
        sp = raw_specials(lh_dc, la_dc, dc.rho, lh_mk, la_mk, shares[f.league])
        base = {"fixture_id": f.fixture_id, "league": f.league, "time": f.time, "home": f.home, "away": f.away}
        # Her iki yarıda KG
        rows.append({**base, "kind": "IKIYARI_KG", "selection": "Var", "prob": float(cal.predict("bh", [sp["bh"]])[0]),
                     "odds": (cu.get("IKIYARI", {}) or od.get("IKIYARI", {})).get("Var"), "extra": json.dumps({"xg": round(sp["lh"] + sp["la"], 2)})})
        # 6+ gol
        o6 = (cu.get("GOL", {}) or od.get("GOL", {})).get("Üst 5.5")
        p6 = float(cal.predict("six", [sp["six"]])[0])
        rows.append({**base, "kind": "GOL6", "selection": "Üst 5.5", "prob": p6, "odds": o6,
                     "extra": json.dumps({"xg": round(sp["lh"] + sp["la"], 2)})})
        # İY/MS (1/2, 2/1, 1/X, 2/X, X/X)
        hfo = {**od.get("IYMS", {}), **cu.get("IYMS", {})}
        for k, praw in sp["htft"].items():
            rows.append({**base, "kind": "IYMS", "selection": k, "prob": float(cal.predict("htft", [praw])[0]),
                         "odds": hfo.get(k), "extra": json.dumps({"xg": round(sp["lh"] + sp["la"], 2)})})
        # Korner: bültendeki çizgiler (yoksa modelin standart çizgileri) — yalnız yeterli korner verisi varsa
        corner_ok = min(int(ccnt.get((f.league, f.home_fd), 0)), int(ccnt.get((f.league, f.away_fd), 0))) >= min_c
        if cmu and corner_ok:
            crn = {**od.get("CRN", {}), **cu.get("CRN", {})}
            lines = sorted({float(k.split()[1]) for k in crn}) or LIVE_CORNER_LINES[1:-1]
            pov = corner_over_probs(cmu, cdisp, lines)
            for L in lines:
                po = float(cal.predict("corner", [pov[L]])[0])
                for side, pp in (("Üst", po), ("Alt", 1 - po)):
                    sel = f"{side} {L:.1f}"
                    rows.append({**base, "kind": "KORNER", "selection": sel, "prob": pp, "odds": crn.get(sel),
                                 "extra": json.dumps({"beklenen_korner": round(cmu, 1)})})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["value"] = df["prob"] * df["odds"].astype(float) - 1
    return df


def settle(selection: str, kind: str, r) -> int | None:
    """r: matches satırı (fthg, ftag, hthg, htag, hc, ac)."""
    if kind == "GOL6":
        return int(r.fthg + r.ftag >= 6)
    if kind == "IKIYARI_KG":
        if pd.isna(r.hthg):
            return None
        return int(r.hthg > 0 and r.htag > 0 and r.fthg - r.hthg > 0 and r.ftag - r.htag > 0)
    if kind == "IYMS":
        if pd.isna(r.hthg):
            return None
        ht = "1" if r.hthg > r.htag else ("X" if r.hthg == r.htag else "2")
        ft = "1" if r.fthg > r.ftag else ("X" if r.fthg == r.ftag else "2")
        return int(f"{ht}/{ft}" == selection)
    if kind == "SKOR":
        a, b = (int(x) for x in selection.split("-"))
        return int(r.fthg == a and r.ftag == b)
    if kind == "KORNER":
        if pd.isna(r.hc):
            return None
        side, line = selection.split()
        tot = r.hc + r.ac
        return int(tot > float(line)) if side == "Üst" else int(tot < float(line))
    return None
