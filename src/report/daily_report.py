"""Günlük rapor: Markdown (+ HTML) ve kısa Telegram özeti."""
from __future__ import annotations

import html
import json
from datetime import datetime

import pandas as pd

from src.config import MODELS_DIR, REPORTS, load_config
from src.db import engine

MARKET_TR = {"MS": "MS", "CS": "Çifte Şans", "KG": "KG", "O15": "1.5 Gol", "O25": "2.5 Gol", "O35": "3.5 Gol"}
BINS = [0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]
LABELS = ["<%50", "%50–60", "%60–70", "%70–80", "%80–90", "%90+"]


def _p(x):
    return "—" if x is None or pd.isna(x) else f"%{100 * x:.0f}"


def _o(x):
    return "—" if x is None or pd.isna(x) else f"{x:.2f}"


def _v(x):
    if x is None or pd.isna(x):
        return "—"
    s = f"{100 * x:+.1f}%".replace("-", "−")
    return s + (" ⭐" if x > 0 else " ⚠️")


def _sim(p, n):
    if p is None or pd.isna(p):
        return "—"
    return f"%{100 * p:.0f} (n={int(n):,})".replace(",", ".")


def performance_tables(days: int | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    q = "SELECT * FROM predictions WHERE is_pick=1 AND hit IS NOT NULL"
    df = pd.read_sql(q, engine())
    if days is not None and not df.empty:
        cut = (pd.Timestamp.today().normalize() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
        df = df[df["run_date"] >= cut]
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()
    df["bin"] = pd.cut(df["prob"], BINS, labels=LABELS, right=False)
    b = df.groupby("bin", observed=False).agg(n=("hit", "size"), hit=("hit", "mean"))
    m = df.groupby("market").agg(n=("hit", "size"), hit=("hit", "mean"), p=("prob", "mean"))
    return b[b["n"] > 0], m


def build(picks: pd.DataFrame, n_matches: int, notes: list[str], run_date: str) -> tuple[str, str]:
    cfg = load_config()
    d = datetime.strptime(run_date, "%Y-%m-%d")
    L = [f"# Günün Tahminleri — {d:%d.%m.%Y}", "",
         f"Taranan maç: {n_matches} | Üretilen tahmin: {len(picks)} ({n_matches} maç × {len(cfg['markets'])} bahis türü)", ""]
    if cfg.get("threshold"):
        L += [f"Filtre: yalnızca olasılığı ≥ %{100 * cfg['threshold']:.0f} olanlar gösteriliyor.", ""]
    for n in notes:
        L.append(f"> ⚠️ {n}")
    if notes:
        L.append("")
    L += ["> Olasılık bir garanti değildir: \"%X\" modelin tahmini olasılığıdır. "
          "Değer = olasılık × güncel oran − 1.", ""]

    def row(r):
        return (f"| {r.time} | {r.league} | {r.home} – {r.away} | {MARKET_TR[r.market]} | {r.outcome} | {_p(r.prob)} | "
                f"{_o(r.open_odds)} | {_o(r.cur_odds)} | {_sim(r.sim_raw, r.sim_n)} | {_v(r.value)} | {r.agreement} |")

    head = ["| Saat | Lig | Maç | Bahis | Seçim | Olasılık | Açılış | Güncel | Benzer oran geçmişi | Değer | Uyum |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    if picks.empty:
        L += ["Bugün config'teki liglerde bültende maç bulunamadı.", ""]
    else:
        L += ["## Öne çıkanlar", "", "### En yüksek olasılıklı 10 tahmin", ""] + head
        L += [row(r) for r in picks.sort_values("prob", ascending=False).head(10).itertuples()]
        pos = picks[picks["value"] > 0].sort_values("value", ascending=False)
        L += ["", f"### Pozitif değerli (⭐) tahminler — {len(pos)} adet", ""]
        L += (head + [row(r) for r in pos.head(25).itertuples()]) if len(pos) else ["Bugün pozitif değerli tahmin yok."]
        L += ["", "## Tüm tahminler (maç bazında)", ""] + head
        key = "value" if cfg.get("sort_by") == "value" else "prob"
        for _, g in picks.sort_values(["time", "league", "home"]).groupby(["time", "league", "home"], sort=False):
            L += [row(r) for r in g.sort_values(key, ascending=False).itertuples()]
        L += ["", "⭐ = pozitif değer  ⚠️ = oran olasılığa göre düşük  |  — = bültende oran yok/kapalı  |  Uyum: üç modelin (Dixon-Coles, açılış oranı, "
              "benzer oran geçmişi) farkı <5 puan = yüksek, 5–10 = orta, >10 = düşük", ""]
        gx = picks[picks["reason"].fillna("") != ""].sort_values("prob", ascending=False).head(15)
        if len(gx):
            L += ["### Kısa gerekçeler (en olası 15 tahmin)", ""]
            L += [f"- **{r.home} – {r.away}, {MARKET_TR[r.market]} {r.outcome} ({_p(r.prob)})**: {r.reason}" for r in gx.itertuples()]
            L.append("")

    L += ["## Performans (canlı takip)", ""]
    any_perf = False
    for days, lab in ((1, "Dün"), (7, "Son 7 gün"), (30, "Son 30 gün"), (None, "Tüm zamanlar")):
        b, m = performance_tables(days)
        if b.empty:
            continue
        any_perf = True
        L += [f"**{lab}**", "", "| Model dedi | Tahmin sayısı | Gerçekleşen |", "|---|---|---|"]
        L += [f"| {i} | {int(r.n)} | {_p(r.hit)} |" for i, r in b.iterrows()]
        L += ["", "| Bahis türü | Tahmin | Ort. olasılık | Gerçekleşen |", "|---|---|---|---|"]
        L += [f"| {MARKET_TR.get(i, i)} | {int(r.n)} | {_p(r.p)} | {_p(r.hit)} |" for i, r in m.iterrows()]
        L.append("")
    if not any_perf:
        L += ["Henüz sonuçlanmış canlı tahmin yok (ilk sonuçlar yarın işlenecek).", ""]
    bs = MODELS_DIR / "backtest_summary.json"
    if bs.exists():
        s = json.loads(bs.read_text())
        nm = f"{s['n_matches']:,}".replace(",", ".")
        L += [f"**Backtest referansı** ({s['period'][0]} → {s['period'][1]}, {nm} maç)", "",
              "| Model dedi | Tahmin sayısı | Gerçekleşen |", "|---|---|---|"]
        for r in s["by_bin"]:
            if r["n"] not in ("0", 0):
                L.append(f"| {r['bin']} | {int(float(r['n'])):,} | %{100 * float(r['hit']):.1f} |".replace(",", "."))
        L.append("")
    L += ["---", "_Bu rapor istatistiksel bir tahmin aracıdır, kazanç garantisi vermez. Bahis yalnızca yasal "
          "platformlarda ve kaybetmeyi göze alabileceğin miktarla oynanmalı._", "",
          "_Veri: football-data.co.uk (xgabora derlemesi, MIT), openfootball, Wikipedia (CC BY-SA), TFF, Nesine bülteni._"]
    md = "\n".join(L) + "\n"
    return md, to_html(md, f"Günün Tahminleri — {d:%d.%m.%Y}")


def to_html(md: str, title: str) -> str:
    """Bağımlılıksız basit Markdown -> HTML (tablolar, başlıklar, listeler)."""
    out, in_table = [], False
    for line in md.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            if not in_table:
                out.append("<table>"); in_table = True
                out.append("<tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in cells) + "</tr>")
            else:
                out.append("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>"); in_table = False
        esc = html.escape(line)
        esc = __import__("re").sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = __import__("re").sub(r"_(.+?)_$", r"<i>\1</i>", esc)
        if line.startswith("# "):
            out.append(f"<h1>{esc[2:]}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("### "):
            out.append(f"<h3>{esc[4:]}</h3>")
        elif line.startswith("&gt; "):
            out.append(f"<blockquote>{esc[5:]}</blockquote>")
        elif line.startswith("- "):
            out.append(f"<li>{esc[2:]}</li>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{esc}</p>")
    if in_table:
        out.append("</table>")
    css = ("body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:1200px;margin:24px auto;padding:0 16px;color:#1f2328}"
           "table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 18px}th,td{border-bottom:1px solid #e5e7eb;"
           "padding:5px 8px;text-align:left;white-space:nowrap}th{background:#f6f8fa;position:sticky;top:0}"
           "tr:hover td{background:#f9fafb}blockquote{margin:6px 0;padding:6px 12px;background:#fff8e6;border-left:3px solid #e3a008}"
           "h2{margin-top:28px;border-bottom:1px solid #eee;padding-bottom:4px}")
    return (f"<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{css}</style></head><body>{''.join(out)}</body></html>")


def telegram_summary(picks: pd.DataFrame, run_date: str, n_matches: int) -> str:
    L = [f"⚽ Günün Tahminleri {run_date} — {n_matches} maç"]
    for r in picks.sort_values("prob", ascending=False).head(10).itertuples():
        L.append(f"{r.time} {r.home}–{r.away} | {MARKET_TR[r.market]} {r.outcome} {_p(r.prob)} @{_o(r.cur_odds)} {_v(r.value)}")
    pos = picks[picks["value"] > 0].sort_values("value", ascending=False).head(5)
    if len(pos):
        L.append("⭐ Değerli:")
        L += [f"{r.home}–{r.away} | {MARKET_TR[r.market]} {r.outcome} {_p(r.prob)} @{_o(r.cur_odds)} {_v(r.value)}" for r in pos.itertuples()]
    L.append("Garanti değildir; sorumlu oynayın.")
    return "\n".join(L)


def write(md: str, htm: str, run_date: str):
    (REPORTS / f"{run_date}.md").write_text(md, encoding="utf-8")
    if load_config().get("html_report", True):
        (REPORTS / f"{run_date}.html").write_text(htm, encoding="utf-8")
