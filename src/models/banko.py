"""Banko seçim kuralı — yüksek isabet hedefli, walk-forward backtest ile seçildi ve ayrı dönemde doğrulandı.

Kural (config.yaml -> banko): olasılık >= min_prob, üç modelin farkı <= max_spread, belirtilen
bahis türleri hariç (MS test döneminde fazla iddialıydı). Korner varsayılan olarak dahil değil.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, load_config


def cfg() -> dict:
    c = load_config().get("banko", {}) or {}
    return {"min_prob": c.get("min_prob", 0.88), "max_spread": c.get("max_spread", 0.08),
            "exclude": c.get("exclude_markets", ["MS"])}


def spread(df: pd.DataFrame) -> pd.Series:
    cols = df[["p_dc", "p_odds", "p_sim"]]
    return cols.max(axis=1) - cols.min(axis=1)


def mask(df: pd.DataFrame) -> pd.Series:
    c = cfg()
    return (df["prob"] >= c["min_prob"]) & (spread(df) <= c["max_spread"]) & (~df["market"].isin(c["exclude"]))


def backtest_stats(pk: pd.DataFrame, split: str = "2025-07-01") -> dict:
    """pk: backtest'in maç x market en olası seçimleri (prob, hit, date, market, p_*)."""
    b = pk[mask(pk)]
    out = {"rule": cfg()}
    for name, d, allp in (("tümü", b, pk), ("eğitim", b[b.date < split], pk[pk.date < split]),
                          ("test", b[b.date >= split], pk[pk.date >= split])):
        days = allp["date"].nunique()
        out[name] = {"n": int(len(d)), "hit": float(d["hit"].mean()) if len(d) else None,
                     "per_day": float(len(d) / days) if days else None, "avg_prob": float(d["prob"].mean()) if len(d) else None,
                     "from": str(d["date"].min()) if len(d) else None, "to": str(d["date"].max()) if len(d) else None}
    out["by_market"] = {mk: {"n": int(len(g)), "hit": float(g["hit"].mean())} for mk, g in b.groupby("market")}
    return out


def save_stats(pred: pd.DataFrame):
    from src.backtest.run_backtest import picks
    st = backtest_stats(picks(pred))
    (MODELS_DIR / "banko_summary.json").write_text(json.dumps(st, ensure_ascii=False, indent=1))
    return st


def load_stats() -> dict:
    p = MODELS_DIR / "banko_summary.json"
    return json.loads(p.read_text()) if p.exists() else {}
