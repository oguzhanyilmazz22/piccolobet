"""Özel bahisler: toplam korner Alt/Üst, her iki yarıda KG Var, 6+ gol (5.5 Üst).

- Korner: Dixon-Coles yapısında (hücum/savunma = korner kazanma/yeme eğilimi) zaman ağırlıklı
  Poisson regresyon; toplam korner dağılımı aşırı yayılımı (overdispersion) için negatif binom.
- İki yarıda KG: gol beklentisi ilk yarı payıyla (lig bazında, ~%44) iki yarıya bölünür;
  P = P(İY KG) × P(2Y KG). Gol beklentisi Dixon-Coles ve oran-implied λ'ların ortalaması.
- 6+ gol: Dixon-Coles ve piyasa skor matrislerinden P(toplam ≥ 6) ortalaması.
Tüm ham olasılıklar walk-forward backtest'te öğrenilen Platt (lojistik) kalibrasyonundan geçer.
"""
from __future__ import annotations

import pickle

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson
from sklearn.linear_model import LogisticRegression

from src.models.poisson import DixonColes, score_matrix

CORNER_LINES = [7.5, 8.5, 9.5, 10.5, 11.5]
SCORES = [(2, 1), (1, 2), (2, 0), (1, 0), (0, 0)]   # kullanıcının istediği maç skorları (ev-dep)


HTFT = ["1/2", "2/1", "1/X", "2/X", "X/X"]          # kullanıcının istediği İY/MS seçenekleri (X = 0 = beraberlik)
HTFT_LABEL = {k: k.replace("X", "0") for k in HTFT}  # iddaa yazımı: 1/0, 2/0, 0/0


def _diff_dist(lh: float, la: float, n: int = 11) -> dict[int, float]:
    """Gol farkı (ev - dep) dağılımı, bağımsız Poisson."""
    from src.models.poisson import _pmf
    ph, pa = _pmf(lh)[:n], _pmf(la)[:n]
    out = {}
    for a in range(n):
        for b in range(n):
            out[a - b] = out.get(a - b, 0.0) + ph[a] * pa[b]
    return out


def htft_probs(lh: float, la: float, share1: float) -> dict[str, float]:
    """İY/MS olasılıkları: 1. yarı ve 2. yarı gol farkları bağımsız Poisson farkı."""
    d1 = _diff_dist(lh * share1, la * share1)
    d2 = _diff_dist(lh * (1 - share1), la * (1 - share1))
    res = lambda x: "1" if x > 0 else ("X" if x == 0 else "2")
    out = {}
    for x1, p1 in d1.items():
        for x2, p2 in d2.items():
            k = res(x1) + "/" + res(x1 + x2)
            out[k] = out.get(k, 0.0) + p1 * p2
    tot = sum(out.values())
    return {k: v / tot for k, v in out.items()}


def score_key(s) -> str:
    return f"{s[0]}-{s[1]}"
EPS = 1e-4


def fit_corner_model(df: pd.DataFrame, ref_date, half_life: float = 180) -> tuple[DixonColes, float] | None:
    d = df.dropna(subset=["hc", "ac"])
    if len(d) < 150:
        return None
    dd = d.rename(columns={"fthg": "_g1", "ftag": "_g2"}).rename(columns={"hc": "fthg", "ac": "ftag"})
    m = DixonColes(half_life, ridge=2.0, use_rho=False).fit(dd, ref_date)
    lh, la = m._lambdas_idx(dd["home"].map(m.teams).to_numpy(), dd["away"].map(m.teams).to_numpy())
    mu = lh + la
    tot = (dd["fthg"] + dd["ftag"]).to_numpy()
    disp = float(np.clip(((tot - mu) ** 2).mean() / mu.mean(), 1.0, 2.5))  # var/ortalama oranı
    return m, disp


def corner_over_probs(mu: float, disp: float, lines=CORNER_LINES) -> dict[float, float]:
    """P(toplam korner > çizgi). disp=var/mean; disp<=1 ise Poisson."""
    out = {}
    for L in lines:
        k = int(np.floor(L))
        if disp <= 1.0001:
            out[L] = float(1 - poisson.cdf(k, mu))
        else:
            n = mu / (disp - 1)
            p = n / (n + mu)
            out[L] = float(1 - nbinom.cdf(k, n, p))
    return out


def first_half_share(df: pd.DataFrame) -> float:
    d = df.dropna(subset=["hthg", "htag"])
    if len(d) < 200:
        return 0.44
    return float((d["hthg"] + d["htag"]).sum() / max((d["fthg"] + d["ftag"]).sum(), 1))


def p_btts_both_halves(lh: float, la: float, share1: float) -> float:
    def btts(a, b):
        return (1 - np.exp(-a)) * (1 - np.exp(-b))
    return float(btts(lh * share1, la * share1) * btts(lh * (1 - share1), la * (1 - share1)))


def p_six_plus(matrix: np.ndarray) -> float:
    n = matrix.shape[0]
    tot = np.add.outer(np.arange(n), np.arange(n))
    return float(matrix[tot >= 6].sum())


def raw_specials(lh_dc, la_dc, rho, lh_mk, la_mk, share1, corner_mu=None, corner_disp=None) -> dict:
    """Ham (kalibre edilmemiş) özel olasılıklar."""
    lams = [(lh_dc, la_dc)] if lh_dc else []
    if lh_mk:
        lams.append((lh_mk, la_mk))
    lh = float(np.exp(np.mean([np.log(a) for a, _ in lams])))
    la = float(np.exp(np.mean([np.log(b) for _, b in lams])))
    mats = []
    if lh_dc:
        mats.append(score_matrix(lh_dc, la_dc, rho))
    if lh_mk:
        mats.append(score_matrix(lh_mk, la_mk, -0.05))
    six = [p_six_plus(m) for m in mats]
    scores = {score_key(sc): float(np.mean([m[sc] for m in mats])) for sc in SCORES}
    hf = [htft_probs(a, b, share1) for a, b in lams]
    htft = {k: float(np.mean([h.get(k, 0.0) for h in hf])) for k in HTFT}
    out = {"bh": p_btts_both_halves(lh, la, share1), "six": float(np.mean(six)), "lh": lh, "la": la,
           "scores": scores, "htft": htft}
    if corner_mu:
        out["corner_mu"] = corner_mu
        out["corners"] = corner_over_probs(corner_mu, corner_disp)
    return out


def _logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


class Platt:
    def __init__(self):
        self.lr = None

    def fit(self, p, y):
        if len(y) >= 300 and 0 < np.mean(y) < 1:
            self.lr = LogisticRegression(C=10.0, max_iter=1000).fit(_logit(p).reshape(-1, 1), y)
        return self

    def predict(self, p):
        p = np.asarray(p, float)
        if self.lr is None:
            return p
        return self.lr.predict_proba(_logit(p).reshape(-1, 1))[:, 1]


class Iso:
    """İzotonik kalibrasyon (korner: çok veri var, kuyruklarda Platt yetersiz kaldı)."""

    def __init__(self):
        self.m = None

    def fit(self, p, y):
        from sklearn.isotonic import IsotonicRegression
        if len(y) >= 2000:
            self.m = IsotonicRegression(out_of_bounds="clip", y_min=0.01, y_max=0.99).fit(p, y)
        return self

    def predict(self, p):
        p = np.asarray(p, float)
        return p if self.m is None else self.m.predict(p)


class SpecialsCalibrator:
    """bh / six / corner (Üst olasılığı, tüm çizgiler havuzlanmış) için Platt kalibrasyonu."""

    def __init__(self):
        self.models = {}

    def fit(self, bt: pd.DataFrame) -> "SpecialsCalibrator":
        for key in ("bh", "six"):
            d = bt.dropna(subset=[f"{key}_raw", f"{key}_hit"])
            self.models[key] = Platt().fit(d[f"{key}_raw"].to_numpy(), d[f"{key}_hit"].astype(int).to_numpy())
        hl = htft_long(bt)
        if len(hl):
            self.models["htft"] = Platt().fit(hl["p_raw"].to_numpy(), hl["hit"].astype(int).to_numpy())
        sc = score_long(bt)
        if len(sc):
            self.models["score"] = Platt().fit(sc["p_raw"].to_numpy(), sc["hit"].astype(int).to_numpy())
        c = corner_long(bt)
        if len(c):
            # Üst ve Alt olasılıkları birlikte (simetrik) kalibre edilir
            p = np.r_[c["p_over_raw"].to_numpy(), 1 - c["p_over_raw"].to_numpy()]
            y = np.r_[c["over_hit"].to_numpy(), (1 - c["over_hit"]).to_numpy()]
            self.models["corner"] = Iso().fit(p, y)
        return self

    CORNER_CAP = 0.80  # backtest: %75–80 her sezon tutarlı, üstü sezondan sezona dalgalı (2025-26: %86 → %71)

    def predict(self, key, p):
        m = self.models.get(key)
        out = m.predict(p) if m is not None else np.asarray(p, float)
        if key == "corner":
            out = np.clip(out, 1 - self.CORNER_CAP, self.CORNER_CAP)
        return out

    def save(self, path):
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path):
        with open(path, "rb") as f:
            return pickle.load(f)


def htft_col(k: str) -> str:
    return "hf_" + k.replace("/", "").replace("X", "0")


def htft_long(bt: pd.DataFrame, suffix: str = "_raw") -> pd.DataFrame:
    rows = []
    for k in HTFT:
        col = htft_col(k) + suffix
        if col not in bt:
            continue
        d = bt.dropna(subset=[col, htft_col(k) + "_hit"])
        rows.append(pd.DataFrame({"match_id": d["match_id"], "date": d["date"], "sel": k, "p_raw": d[col],
                                  "hit": d[htft_col(k) + "_hit"]}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def score_long(bt: pd.DataFrame, suffix: str = "_raw") -> pd.DataFrame:
    rows = []
    for sc in SCORES:
        col = f"sc{sc[0]}{sc[1]}{suffix}"
        if col not in bt:
            continue
        d = bt.dropna(subset=[col])
        rows.append(pd.DataFrame({"match_id": d["match_id"], "date": d["date"], "score": score_key(sc),
                                  "p_raw": d[col], "hit": d[f"sc{sc[0]}{sc[1]}_hit"]}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def corner_long(bt: pd.DataFrame) -> pd.DataFrame:
    """Geniş tabloyu (c75_raw ...) çizgi bazında uzun tabloya çevirir."""
    rows = []
    for L in CORNER_LINES:
        col = f"c{int(L * 10)}_raw"
        if col not in bt:
            continue
        d = bt.dropna(subset=[col, "corners_total"])
        rows.append(pd.DataFrame({"match_id": d["match_id"], "date": d["date"], "line": L,
                                  "p_over_raw": d[col], "over_hit": (d["corners_total"] > L).astype(int)}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
