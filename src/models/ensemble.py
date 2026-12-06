"""Üç modelin (Dixon-Coles, açılış oranı, benzer oran geçmişi) birleştirilmesi + kalibrasyon.

- Her "temel seçenek" için ayrı lojistik regresyon (stacking): MS-1, MS-X, MS-2, KG-Var,
  O15-Üst, O25-Üst, O35-Üst. Girdiler: üç modelin logit olasılıkları.
- Lojistik çıktısına izotonik regresyon kalibrasyonu (katlar dışı / out-of-fold tahminlerle).
- MS üç seçeneği normalize edilir; Çifte Şans MS'den, ikili türlerin karşı seçeneği 1-p'den türetilir
  (tutarlılık için).
"""
from __future__ import annotations

import pickle

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold

BASE_KEYS = [("MS", "1"), ("MS", "X"), ("MS", "2"), ("KG", "Var"), ("O15", "Üst"), ("O25", "Üst"), ("O35", "Üst")]
FEATURES = ["p_dc", "p_odds", "p_sim"]
EPS = 1e-4


def _logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def _X(df: pd.DataFrame) -> np.ndarray:
    X = df[FEATURES].copy()
    X["p_sim"] = X["p_sim"].fillna(X["p_odds"])
    X["p_dc"] = X["p_dc"].fillna(X["p_odds"])
    return _logit(X.to_numpy())


class StackedCalibrated:
    def __init__(self, C: float = 1.0, isotonic: bool = True):
        self.C = C
        self.isotonic = isotonic
        self.lr = None
        self.iso = None

    def fit(self, X, y):
        self.lr = LogisticRegression(C=self.C, max_iter=1000).fit(X, y)
        if self.isotonic and len(y) >= 500:
            oof = np.zeros(len(y))
            for tr, te in KFold(5, shuffle=False).split(X):
                oof[te] = LogisticRegression(C=self.C, max_iter=1000).fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
            self.iso = IsotonicRegression(out_of_bounds="clip", y_min=0.005, y_max=0.995).fit(oof, y)
        return self

    def predict(self, X):
        p = self.lr.predict_proba(X)[:, 1]
        if self.iso is not None:
            # izotonik basamaklarını yumuşatmak için lojistik ile ortalama
            p = 0.5 * p + 0.5 * self.iso.predict(p)
        return np.clip(p, 0.005, 0.995)


class Ensemble:
    def __init__(self, isotonic: bool = True):
        self.models: dict[tuple[str, str], StackedCalibrated] = {}
        self.isotonic = isotonic
        self.weights: dict = {}

    def fit(self, base: pd.DataFrame) -> "Ensemble":
        for key in BASE_KEYS:
            d = base[(base["market"] == key[0]) & (base["outcome"] == key[1])].dropna(subset=["p_odds", "hit"])
            if len(d) < 200:
                continue
            m = StackedCalibrated(isotonic=self.isotonic).fit(_X(d), d["hit"].astype(int).to_numpy())
            self.models[key] = m
            self.weights[key] = dict(zip(FEATURES, np.round(m.lr.coef_[0], 3)), intercept=round(float(m.lr.intercept_[0]), 3))
        return self

    def _base_predict(self, rows: pd.DataFrame) -> pd.Series:
        out = pd.Series(np.nan, index=rows.index)
        for key, m in self.models.items():
            mask = (rows["market"] == key[0]) & (rows["outcome"] == key[1])
            if mask.any():
                out[mask] = m.predict(_X(rows[mask]))
        return out

    def predict(self, rows: pd.DataFrame) -> pd.Series:
        """rows: her maç x market x seçenek için p_dc/p_odds/p_sim. Nihai olasılığı döndürür."""
        rows = rows.copy()
        rows["_p"] = self._base_predict(rows)
        final = pd.Series(np.nan, index=rows.index)
        for mid, g in rows.groupby("match_id"):
            get = lambda mk, oc: g.loc[(g["market"] == mk) & (g["outcome"] == oc), "_p"]
            # MS: normalize
            ms = {oc: get("MS", oc) for oc in ("1", "X", "2")}
            if all(len(v) and v.notna().all() for v in ms.values()):
                tot = sum(float(v.iloc[0]) for v in ms.values())
                pm = {oc: float(v.iloc[0]) / tot for oc, v in ms.items()}
                for oc, v in ms.items():
                    final[v.index] = pm[oc]
                for oc, val in (("1X", pm["1"] + pm["X"]), ("12", pm["1"] + pm["2"]), ("X2", pm["X"] + pm["2"])):
                    idx = g.index[(g["market"] == "CS") & (g["outcome"] == oc)]
                    final[idx] = val
            for mk, pos, neg in (("KG", "Var", "Yok"), ("O15", "Üst", "Alt"), ("O25", "Üst", "Alt"), ("O35", "Üst", "Alt")):
                v = get(mk, pos)
                if len(v) and v.notna().all():
                    p = float(v.iloc[0])
                    final[v.index] = p
                    final[g.index[(g["market"] == mk) & (g["outcome"] == neg)]] = 1 - p
        # model eğitilemeyen satırlar için piyasa olasılığına geri dön
        return final.fillna(rows["p_odds"])

    def save(self, path):
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path) -> "Ensemble":
        with open(path, "rb") as f:
            return pickle.load(f)


def agreement(p_dc, p_odds, p_sim) -> str:
    vals = [v for v in (p_dc, p_odds, p_sim) if v is not None and not pd.isna(v)]
    if len(vals) < 2:
        return "düşük"
    spread = max(vals) - min(vals)
    return "yüksek" if spread < 0.05 else ("orta" if spread < 0.10 else "düşük")
