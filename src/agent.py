"""Günlük ana akış.

    python -m src.agent              # tam günlük çalışma (09:00)
    python -m src.agent snapshot     # yalnız oran snapshot'ı (gün içi, oran hareketi için)
    python -m src.agent --date 2026-12-06

Bir kaynak çökerse ajan durmaz: eldeki veriyle devam eder ve raporda belirtir.
"""
from __future__ import annotations

import argparse
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from src.config import MODELS_DIR, get_logger, load_config
from src.db import engine, execute
from src.features.odds_features import movement
from src.features.team_form import form_summary
from src.fetch.history import load_matches, update_history
from src.models.base_preds import base_rows, historical_odds
from src.models.ensemble import Ensemble, agreement
from src.models.markets.base import get_markets
from src.models.poisson import DixonColes
from src.models.similar_odds import SimilarOddsIndex
from src.report import daily_report
from src.report.notify import send_telegram

log = get_logger("agent")


def build_sim_index(mt: pd.DataFrame, markets, cfg) -> SimilarOddsIndex:
    idx = SimilarOddsIndex(cfg["odds_window"], cfg["min_similar_odds_sample"])
    for r in mt[mt["o_h"].notna()].itertuples():
        for b in base_rows(r.league, r.home, r.away, historical_odds(r), markets, None, None):
            m = next(mm for mm in markets if mm.code == b["market"])
            idx.add(r.league, b["market"], b["outcome"], b["fair_odds"], m.settle((int(r.fthg), int(r.ftag)))[b["outcome"]])
    return idx


def reason_text(mt, r, mv) -> str:
    """Kısa gerekçe (form verileri kanonik adlarla aranır, metinde bültendeki adlar kullanılır)."""
    parts = []
    fh = form_summary(mt, r["home_fd"], "home", 10)
    fa = form_summary(mt, r["away_fd"], "away", 10)
    mk = r["market"]
    H, A = r["home"], r["away"]
    if fh and fa:
        if mk in ("O15", "O25"):
            key, lab = {"O15": ("over15", "2+"), "O25": ("over25", "3+")}[mk]
            parts.append(f"{lab} gol: {H} iç sahada {fh[key]}/{fh['n']}, {A} deplasmanda {fa[key]}/{fa['n']} maç")
        elif mk == "O35":
            parts.append(f"4+ gol: {H} iç sahada {fh['over35']}/{fh['n']}, {A} deplasmanda {fa['over35']}/{fa['n']} maç; "
                         f"gol ort. {fh['gf'] + fh['ga']:.1f} / {fa['gf'] + fa['ga']:.1f}")
        elif mk == "KG":
            parts.append(f"karşılıklı gol: {H} iç sahada {fh['btts']}/{fh['n']}, {A} deplasmanda {fa['btts']}/{fa['n']} maç")
        else:
            parts.append(f"{H} iç sahada son {fh['n']} maçta {fh['wins']} galibiyet, {A} deplasmanda son {fa['n']} "
                         f"maçta {fa['wins']} galibiyet")
    if mv is not None and abs(mv) >= 0.03:
        parts.append("açılıştan bu yana oran " + ("düştü" if mv < 0 else "yükseldi") + f" ({100 * (np.exp(mv) - 1):+.0f}%)")
    return "; ".join(parts)


def predict_day(day: str, notes: list[str]) -> tuple[pd.DataFrame, int]:
    cfg = load_config()
    markets = get_markets(cfg["markets"])
    from src.fetch.sportoto import program_codes
    codes = program_codes()   # Spor Toto programındaki maçlar, tarihleri ileride olsa da önceden tahmin edilir
    fx = pd.read_sql("SELECT * FROM fixtures WHERE date=:d OR ext_id IN (%s)" % (",".join(f"'{c}'" for c in codes) or "''"),
                     engine(), params={"d": day})
    # Başlamış maçların tahminleri dondurulur: yalnız henüz başlamamış maçlar yeniden hesaplanır
    now_utc = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    started = fx["kickoff_utc"].fillna("") <= now_utc
    if started.any():
        log.info("Başlamış %d maçın tahmini donduruldu", int(started.sum()))
    from src.leagues import active_leagues
    from src.uefa import COMPS as UEFA_COMPS
    fx = fx[~started & fx["league"].isin(active_leagues(cfg) + list(UEFA_COMPS))]   # yeterli veriye ulaşmamış toplanan ligler girmez
    if fx.empty:
        return pd.DataFrame(), 0
    from src.fetch.odds import odds_for
    open_o, cur_o = odds_for(fx["fixture_id"].tolist())
    mt = load_matches(played_only=True)
    mt = mt[mt["date"] < day]
    # --- "veri yoksa tahmin yok": iki takımın da bu ligde son 365 günde yeterli maçı olmalı ---
    vy = cfg.get("veri_yeterlilik", {}) or {}
    min_n = vy.get("min_takim_maci", 8)
    recent = mt[mt["date"] >= (pd.Timestamp(day) - pd.Timedelta(days=365)).strftime("%Y-%m-%d")]
    cnt = pd.concat([recent[["league", "home"]].rename(columns={"home": "t"}),
                     recent[["league", "away"]].rename(columns={"away": "t"})]).value_counts()
    ok = []
    uefa_model = None
    if fx["league"].isin(UEFA_COMPS).any():
        from src.uefa import live_model
        uefa_model = live_model(day, load_matches(played_only=True))
    for f in fx.itertuples():
        if f.league in UEFA_COMPS:   # UEFA: iki takımın da güncel Elo puanı olmalı
            kh, ka = uefa_model.knows(f.home_fd), uefa_model.knows(f.away_fd)
            if not (kh and ka):
                miss = ", ".join(n for n, k in ((f.home, kh), (f.away, ka)) if not k)
                execute("UPDATE fixtures SET veri_notu=:w WHERE fixture_id=:f",
                        {"w": f"yetersiz veri: güncel Elo puanı yok ({miss})", "f": f.fixture_id})
                log.info("Tahmin yapılmadı — %s – %s: Elo yok (%s)", f.home, f.away, miss)
            else:
                execute("UPDATE fixtures SET veri_notu=NULL WHERE fixture_id=:f", {"f": f.fixture_id})
                ok.append(f.fixture_id)
            continue
        nh, na = int(cnt.get((f.league, f.home_fd), 0)), int(cnt.get((f.league, f.away_fd), 0))
        if nh < min_n or na < min_n:
            why = f"yetersiz veri: {f.home} {nh} maç, {f.away} {na} maç (en az {min_n} gerekli)"
            execute("UPDATE fixtures SET veri_notu=:w WHERE fixture_id=:f", {"w": why, "f": f.fixture_id})
            log.info("Tahmin yapılmadı — %s – %s: %s", f.home, f.away, why)
        else:
            execute("UPDATE fixtures SET veri_notu=NULL WHERE fixture_id=:f", {"f": f.fixture_id})
            ok.append(f.fixture_id)
    fx = fx[fx["fixture_id"].isin(ok)]
    if fx.empty:
        return pd.DataFrame(), 0
    ens_path = MODELS_DIR / "ensemble.pkl"
    ens = Ensemble.load(ens_path) if ens_path.exists() else None
    if ens is None:
        notes.append("Ensemble modeli bulunamadı (backtest çalıştırılmamış); yalnız piyasa olasılığı kullanıldı.")
    log.info("Benzer-oran indeksi kuruluyor...")
    sim = build_sim_index(mt, markets, cfg)
    lo = (pd.Timestamp(day) - pd.Timedelta(days=cfg["train_window_days"])).strftime("%Y-%m-%d")
    dcs = {lg: DixonColes(cfg["half_life_days"]).fit(g[g["date"] >= lo], day) for lg, g in mt.groupby("league")
           if lg in set(fx["league"]) and lg not in UEFA_COMPS and (g["date"] >= lo).sum() >= 150}   # ligde yeterli geçmiş yoksa model yok
    for comp in set(fx["league"]) & set(UEFA_COMPS):   # UEFA: ligler arası Elo-gol modeli
        dcs[comp] = uefa_model
    rows = []
    for f in fx.itertuples():
        if f.league not in dcs:   # veri yoksa tahmin yok
            execute("UPDATE fixtures SET veri_notu=:w WHERE fixture_id=:f",
                    {"w": "yetersiz veri: ligin son dönem maç geçmişi yetersiz", "f": f.fixture_id})
            continue
        od = open_o.get(f.fixture_id, {})
        if "MS" not in od:
            notes.append(f"{f.home} – {f.away}: maç sonucu oranı yok, atlandı.")
            continue
        dc = dcs.get(f.league)
        for side in (f.home_fd, f.away_fd):
            if dc is not None and not dc.knows(side):
                notes.append(f"{side}: geçmiş verisi yok, Dixon-Coles'ta ortalama altı varsayıldı.")
        for b in base_rows(f.league, f.home_fd, f.away_fd, od, markets, dc, sim):
            cur = cur_o.get(f.fixture_id, {}).get(b["market"], {}).get(b["outcome"])
            rows.append({"match_id": f.fixture_id, "fixture_id": f.fixture_id, "league": f.league, "time": f.time,
                         "home": f.home, "away": f.away, "home_fd": f.home_fd, "away_fd": f.away_fd, **b,
                         "open_odds": od.get(b["market"], {}).get(b["outcome"]), "cur_odds": cur})
    df = pd.DataFrame(rows)
    if df.empty:
        return df, len(fx)
    # UEFA: birleştirme ağırlıkları yurt içi Dixon-Coles için öğrenildi; Elo modeliyle test edilmedi.
    # Bu yüzden UEFA'da ensemble'a Elo yerine piyasa olasılığı verilir (nötr); Elo yalnız uyum/Banko kontrolünde kalır.
    is_uefa = df["league"].isin(UEFA_COMPS)
    ens_in = df.copy()
    ens_in.loc[is_uefa, "p_dc"] = ens_in.loc[is_uefa, "p_odds"]
    df["prob"] = ens.predict(ens_in).to_numpy() if ens is not None else df["p_odds"]
    df["cur_odds"] = df["cur_odds"].fillna(df["open_odds"])
    df["value"] = df["prob"] * df["cur_odds"] - 1
    df["agreement"] = [agreement(a, b, c) for a, b, c in zip(df["p_dc"], df["p_odds"], df["p_sim"])]
    try:
        from src.models import specials_live
        df.attrs["specials"] = specials_live.compute(fx, mt, open_o, cur_o, dcs, cfg)
    except Exception as e:
        log.error("Özel bahisler hesaplanamadı: %s\n%s", e, traceback.format_exc())
        notes.append("Özel bahisler (korner / iki yarı KG / 6+ gol) hesaplanamadı.")
        df.attrs["specials"] = pd.DataFrame()
    i = df.groupby(["fixture_id", "market"])["prob"].idxmax()
    df["is_pick"] = 0
    df.loc[i, "is_pick"] = 1
    df["reason"] = ""
    for j in df.index[df["is_pick"] == 1]:
        r = df.loc[j]
        df.at[j, "reason"] = reason_text(mt, r, movement(r["open_odds"], r["cur_odds"]))
    return df, len(fx)


def save_predictions(df: pd.DataFrame, day: str, kickoff: dict):
    for r in df.to_dict("records"):
        execute("""INSERT INTO predictions (run_date, fixture_id, league, kickoff, home, away, market, outcome, is_pick,
                   prob, p_dc, p_odds, p_sim, sim_n, open_odds, cur_odds, value, agreement)
                   VALUES (:run_date,:fixture_id,:league,:kickoff,:home,:away,:market,:outcome,:is_pick,:prob,:p_dc,
                   :p_odds,:p_sim,:sim_n,:open_odds,:cur_odds,:value,:agreement)
                   ON CONFLICT(fixture_id, market, outcome) DO UPDATE SET run_date=excluded.run_date, prob=excluded.prob,
                   is_pick=excluded.is_pick,
                   cur_odds=excluded.cur_odds, value=excluded.value, agreement=excluded.agreement,
                   p_dc=excluded.p_dc, p_sim=excluded.p_sim, sim_n=excluded.sim_n""",
                {**{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()},
                 "run_date": day, "kickoff": kickoff.get(r["fixture_id"])})


def save_specials(sp: pd.DataFrame, day: str):
    if sp is None or sp.empty:
        return
    for fid in sp["fixture_id"].unique():   # yalnız yeniden hesaplanan (başlamamış) maçlar
        execute("DELETE FROM special_predictions WHERE fixture_id=:f AND hit IS NULL", {"f": fid})
    for r in sp.to_dict("records"):
        execute("""INSERT OR REPLACE INTO special_predictions (run_date, fixture_id, league, kickoff, home, away, kind,
                   selection, prob, odds, value, extra) VALUES (:run_date,:fixture_id,:league,:time,:home,:away,:kind,
                   :selection,:prob,:odds,:value,:extra)""",
                {**{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()}, "run_date": day})


def os_env_force() -> bool:
    import os
    return os.getenv("FORCE_NOTIFY", "") == "1"


def run(day: str | None = None):
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    day = day or datetime.now(tz).strftime("%Y-%m-%d")
    notes: list[str] = []
    log.info("=== Günlük çalışma: %s ===", day)

    def step(name, fn):
        try:
            return fn()
        except Exception as e:
            log.error("%s başarısız: %s\n%s", name, e, traceback.format_exc())
            notes.append(f"{name} adımı başarısız oldu ({e.__class__.__name__}); eldeki veriyle devam edildi.")
            return None

    from src.fetch.fixtures import fetch_today
    from src.fetch.results import settle_predictions
    step("Geçmiş veri güncelleme", update_history)                 # 2) (1. adımın skorları da buradan gelir)
    step("Dünün sonuçlarını işleme", settle_predictions)            # 1)
    from src.fetch.collect import settle_collect
    step("Veri toplanan liglerin sonuçları", settle_collect)
    res = step("Bülten ve oranlar", lambda: fetch_today(day))      # 3) + 4)
    if res is not None and res[0].empty:
        notes.append("Bültende bugün için henüz başlamamış maç kalmadı ya da maç bulunamadı; liste günün daha önceki verisiyle gösteriliyor.")
    out = step("Tahmin", lambda: predict_day(day, notes))          # 5)
    df, n = out if out is not None else (pd.DataFrame(), 0)
    picks = pd.DataFrame()
    if not df.empty:
        fx = pd.read_sql("SELECT fixture_id, kickoff_utc FROM fixtures WHERE date=:d", engine(), params={"d": day})
        step("Tahminleri kaydetme", lambda: save_predictions(df, day, dict(zip(fx.fixture_id, fx.kickoff_utc))))
        step("Özel bahisleri kaydetme", lambda: save_specials(df.attrs.get("specials"), day))
        picks = df[df["is_pick"] == 1].copy()                       # 6)
        if cfg.get("threshold"):
            picks = picks[picks["prob"] >= cfg["threshold"]]
        n = df["fixture_id"].nunique()
    from src import coupons
    step("Kuponlar", lambda: coupons.build(day))
    from src.fetch import editor
    step("Editör seçimleri", editor.sync)
    md, htm = daily_report.build(picks, n, list(dict.fromkeys(notes)), day)   # 7) + 8)
    daily_report.write(md, htm, day)
    from src.report import site

    def _site():
        for k in range(7, 0, -1):  # son 7 günün arşiv sayfalarını sonuç işaretleriyle yenile
            d = (pd.Timestamp(day) - pd.Timedelta(days=k)).strftime("%Y-%m-%d")
            if not pd.read_sql("SELECT 1 FROM predictions WHERE run_date=:d LIMIT 1", engine(), params={"d": d}).empty:
                site.build(d, write_index=False)
        site.build(day, notes)
    step("Web sayfası", _site)
    # Opsiyonel Telegram özeti günde bir kez (öğlen çalışması)
    send_hour = load_config().get("bildirim_saati", 12)
    if (send_hour <= datetime.now(tz).hour < send_hour + 3 or os_env_force()) and not picks.empty:
        send_telegram(daily_report.telegram_summary(picks, day, n))
    log.info("Rapor yazıldı: reports/%s.md (%d tahmin)", day, len(picks))
    return md


def refresh(day: str | None = None):
    """Hafif saatlik yenileme: yeni tahmin YOK; yalnız sonuçları işle ve sayfayı (şerit dahil) yeniden üret."""
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    day = day or datetime.now(tz).strftime("%Y-%m-%d")
    from src.fetch.collect import settle_collect
    from src.fetch.results import settle_predictions
    from src.report import site
    from src.fetch import editor
    for name, fn in (("Geçmiş veri", update_history), ("Sonuçlar", settle_predictions), ("Veri toplama", settle_collect),
                     ("Editör seçimleri", editor.sync)):
        try:
            fn()
        except Exception as e:
            log.error("Yenileme adımı başarısız (%s): %s", name, e)
    prev = (pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    if not pd.read_sql("SELECT 1 FROM predictions WHERE run_date=:d LIMIT 1", engine(), params={"d": prev}).empty:
        site.build(prev, write_index=False)
    site.build(day)
    log.info("Saatlik yenileme tamam: %s", day)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run", choices=["run", "snapshot", "refresh"])
    ap.add_argument("--date")
    a = ap.parse_args()
    if a.mode == "refresh":
        refresh(a.date)
        return
    if a.mode == "snapshot":
        from src.fetch.fixtures import fetch_today
        n = pd.read_sql("SELECT COUNT(*) n FROM matches", engine())["n"].iloc[0]
        if n == 0:  # bulutta veritabanı sıkıştırılmış olabilir: takım listeleri için geçmişi yükle
            update_history()
        fetch_today(a.date)
    else:
        run(a.date)


if __name__ == "__main__":
    main()
