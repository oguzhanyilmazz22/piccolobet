"""Basit web arayüzü: site/index.html (bugün) + site/arsiv/YYYY-MM-DD.html.

Statik, bağımlılıksız tek sayfa; GitHub Pages ile her gün yayınlanır.
"""
from __future__ import annotations

import html
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from src.config import MODELS_DIR, ROOT, load_config
from src.db import engine

SITE = ROOT / "site"
MK = {"MS": "Maç Sonucu", "CS": "Çifte Şans", "KG": "Karşılıklı Gol", "O15": "1.5 Gol", "O25": "2.5 Gol", "O35": "3.5 Gol",
      "KORNER": "Toplam Korner", "GOL6": "6+ Gol", "IKIYARI_KG": "İki Yarıda KG", "IYMS": "İY/MS"}
E = html.escape


def _p(x):
    return "—" if x is None or pd.isna(x) else f"%{100 * x:.0f}"


def _p1(x):
    return "—" if x is None or pd.isna(x) else f"%{100 * x:.1f}"


def _o(x):
    return "—" if x is None or pd.isna(x) else f"{x:.2f}"


def _v(x):
    if x is None or pd.isna(x):
        return "<span class='muted'>—</span>"
    cls = "pos" if x > 0 else "neg"
    return f"<span class='{cls}'>{100 * x:+.1f}%".replace("-", "−") + (" ⭐" if x > 0 else "") + "</span>"


def _bar(p, cap=1.0):
    w = 0 if p is None or pd.isna(p) else min(100, 100 * p / cap)
    tone = "hi" if p and p >= .8 else ("mid" if p and p >= .65 else "lo")
    return f"<div class='bar'><i class='{tone}' style='width:{w:.0f}%'></i><b>{_p(p)}</b></div>"


def _mark(hit, score=None):
    """Sonuç işareti: yeşil ✓ tuttu, kırmızı ✗ tutmadı, gri ⏳ sonuç bekleniyor."""
    sc = f"<small>{E(score)}</small>" if score else ""
    if hit is None or (isinstance(hit, float) and pd.isna(hit)):
        return f"<span class='mk pend' title='Sonuç bekleniyor'>⏳</span>{sc}"
    if int(hit) == 1:
        return f"<span class='mk hit' title='Tuttu'>✓</span>{sc}"
    return f"<span class='mk miss' title='Tutmadı'>✗</span>{sc}"


def _score(r):
    try:
        if pd.notna(r.fthg) and pd.notna(r.ftag):
            return f"{int(r.fthg)}-{int(r.ftag)}"
    except AttributeError:
        pass
    return None


def _table(head, rows, cls=""):
    if not rows:
        return "<p class='muted'>Bugün bu bölüm için uygun maç yok.</p>"
    th = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<div class='tw'><table class='{cls}'><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>"


def _match(r):
    return f"<b>{E(r.home)} – {E(r.away)}</b><br><small>{E(r.league)}</small>"


def load_day(day):
    eng = engine()
    pk = pd.read_sql("SELECT p.*, f.time, f.fthg, f.ftag FROM predictions p JOIN fixtures f USING(fixture_id) "
                     "WHERE p.run_date=:d AND p.is_pick=1", eng, params={"d": day})
    sp = pd.read_sql("SELECT s.*, f.time, f.fthg, f.ftag FROM special_predictions s JOIN fixtures f USING(fixture_id) "
                     "WHERE s.run_date=:d", eng, params={"d": day})
    return pk, sp


def best_corner(sp: pd.DataFrame, need_odds=True) -> pd.DataFrame:
    c = sp[sp["kind"] == "KORNER"]
    if need_odds:
        c = c[c["odds"].notna()]
    if c.empty:
        return c
    return c.loc[c.groupby("fixture_id")["prob"].idxmax()]


def perf_html() -> str:
    eng = engine()
    out = []
    pk = pd.read_sql("SELECT run_date, market, prob, p_dc, p_odds, p_sim, hit FROM predictions WHERE is_pick=1 AND hit IS NOT NULL", eng)
    sp = pd.read_sql("SELECT run_date, kind, selection, prob, odds, hit FROM special_predictions WHERE hit IS NOT NULL", eng)
    if pk.empty and sp.empty:
        out.append("<p class='muted'>Henüz sonuçlanmış canlı tahmin yok. İlk sonuçlar ertesi sabah işlenir.</p>")
    else:
        rows = []
        for days, lab in ((1, "Dün"), (7, "Son 7 gün"), (30, "Son 30 gün"), (3650, "Tümü")):
            cut = (pd.Timestamp.today().normalize() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
            a = pk[pk["run_date"] >= cut]
            g = a[a["prob"] >= .75]
            from src.models import banko as BK
            bb = a[BK.mask(a)] if len(a) else a
            c = sp[(sp["run_date"] >= cut) & (sp["kind"] == "KORNER")]
            c = c.loc[c.groupby(["run_date", "selection"])["prob"].idxmax()] if False else c
            rows.append([lab, f"{len(bb)} / {_p(bb['hit'].mean()) if len(bb) else '—'}",
                         f"{len(g)} / {_p(g['hit'].mean()) if len(g) else '—'}",
                         f"{len(a)} / {_p(a['hit'].mean()) if len(a) else '—'}"])
        out.append(_table(["Dönem", "✅ Banko (n / tuttu)", "Olasılık ≥%75 (n / tuttu)", "Tüm seçimler (n / tuttu)"], rows))
        if not pk.empty:
            pk["bin"] = pd.cut(pk["prob"], [0, .5, .6, .7, .8, .9, 1.01], right=False,
                               labels=["<%50", "%50–60", "%60–70", "%70–80", "%80–90", "%90+"])
            b = pk.groupby("bin", observed=False).agg(n=("hit", "size"), h=("hit", "mean"))
            out.append("<h4>Canlı kalibrasyon (model dedi → gerçekleşen)</h4>")
            out.append(_table(["Model dedi", "n", "Gerçekleşen"], [[i, int(r.n), _p1(r.h)] for i, r in b.iterrows() if r.n]))
        if not sp.empty:
            g = sp.groupby("kind").agg(n=("hit", "size"), p=("prob", "mean"), h=("hit", "mean"))
            out.append("<h4>Özel bahisler (tüm kayıtlı seçenekler)</h4>")
            out.append(_table(["Tür", "n", "Ort. tahmin", "Gerçekleşen"], [[MK.get(i, i), int(r.n), _p1(r.p), _p1(r.h)] for i, r in g.iterrows()]))
    bs = MODELS_DIR / "backtest_summary.json"
    if bs.exists():
        s = json.loads(bs.read_text())
        out.append(f"<h4>Backtest (geçmiş test, {s['period'][0]} → {s['period'][1]}, {s['n_matches']:,} maç)</h4>".replace(",", "."))
        out.append(_table(["Model dedi", "Tahmin", "Gerçekleşen"],
                          [[r["bin"], f"{int(float(r['n'])):,}".replace(",", "."), _p1(float(r["hit"]))] for r in s["by_bin"] if float(r["n"]) > 0]))
    ss = MODELS_DIR / "specials_summary.json"
    if ss.exists():
        s = json.loads(ss.read_text())
        rows = [[f"Korner {r['bin']}", r["n"], _p1(float(r["p"])) if r["p"] != "nan" else "—", _p1(float(r["hit"])) if r["hit"] != "nan" else "—"]
                for r in s.get("corner_bins", []) if r["n"] not in ("0",)]
        out.append("<h4>Backtest — korner (en olası seçenek)</h4>")
        out.append(_table(["Model dedi", "n", "Ort. tahmin", "Gerçekleşen"], rows))
    return "".join(out)


def yesterday_html(day: str) -> str:
    """Bir önceki günün tahminleri: sonuç işaretleri ve özet."""
    prev = (pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    pk, sp = load_day(prev)
    if pk.empty and sp.empty:
        return "<p class='muted'>Dün için kayıtlı tahmin yok.</p>"
    head = f"<p class='lead'>{pd.Timestamp(prev):%d.%m.%Y} tahminleri ve sonuçları.</p>"

    def box(lab, d):
        d = d[d["hit"].notna()]
        return f"<div>{lab}: <b>{int(d['hit'].sum())}/{len(d)}</b> tuttu</div>" if len(d) else f"<div>{lab}: ⏳</div>"
    safe = pk[(pk["prob"] >= .75) & pk["cur_odds"].notna()]
    bc = best_corner(sp) if not sp.empty else pd.DataFrame()
    from src.models import banko as BK
    sumh = "<div class='sum'>" + box("✅ Banko", pk[BK.mask(pk)]) + box("Güvenli (≥%75)", safe) + box("Tüm seçimler", pk) + (box("Korner", bc) if len(bc) else "") + "</div>"
    rows = []
    for r in pk.sort_values("prob", ascending=False).itertuples():
        rows.append([E(r.time), _match(r), MK[r.market], f"<b>{E(r.outcome)}</b>", _p(r.prob), _o(r.cur_odds), _mark(r.hit, _score(r))])
    for r in (bc.itertuples() if len(bc) else []):
        rows.append([E(r.time), _match(r), MK["KORNER"], f"<b>{E(r.selection)}</b>", _p(r.prob), _o(r.odds), _mark(r.hit)])
    return head + sumh + _table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Sonuç"], rows)


def _tl(x) -> str:
    """Türkçe sayı biçimi: 1.234,56"""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _spark(hist, start=1000.0):
    if len(hist) < 2:
        return ""
    ys = [start] + [h[2] for h in hist]
    lo, hi = min(ys + [0]), max(ys)
    w, h = 320, 70
    pts = " ".join(f"{i * w / (len(ys) - 1):.1f},{h - (y - lo) / ((hi - lo) or 1) * (h - 6) - 3:.1f}" for i, y in enumerate(ys))
    base = h - (start - lo) / ((hi - lo) or 1) * (h - 6) - 3
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' height='{h}' preserveAspectRatio='none'>"
            f"<line x1='0' x2='{w}' y1='{base:.1f}' y2='{base:.1f}' stroke='currentColor' stroke-opacity='.25' stroke-dasharray='4 4'/>"
            f"<polyline points='{pts}' fill='none' stroke='#1f6feb' stroke-width='2'/></svg>")


def kasa_html(day: str) -> str:
    from src.virtual import kasa as K
    try:
        sm = K.summary()
        cps = pd.read_sql("SELECT * FROM v_coupons ORDER BY date DESC, kasa, seq", engine())
    except Exception:
        return "<p class='muted'>Sanal kasa henüz başlamadı.</p>"
    start = K._cfg()["start"]
    out = ["<p class='lead'><b>Gerçek para yok.</b> Bot her gün kuponları kendisi kurar ve oynamış gibi yapar; "
           "sonuçlar gerçek maçlardan, oranlar Nesine bülteninden.</p><div class='sum'>"]
    for k, lab, desc in (("seans", "💼 Kasa 1 — Seans kuponu", "toplam oran ≥1.50, 1–3 maç, kasanın tamamı bir sonraki seansa devreder"),
                         ("sistem", "🎲 Kasa 2 — Sürpriz sistem", "6 maç · 6+ gol / İY-MS 1/2, 2/1 / iki yarıda KG · sistem 3-4-5-6")):
        x = sm.get(k, {})
        chg = x.get("bank", start) - start
        cls = "pos" if chg >= 0 else "neg"
        out.append(f"<div style='min-width:260px;flex:1'><b>{lab}</b><br><small class='muted'>{desc}</small><br>"
                   f"<span style='font-size:24px;font-weight:700'>{_tl(x.get('bank', start))} TL</span> "
                   f"<span class='{cls}'>({'+' if chg >= 0 else '−'}{_tl(abs(chg))})</span><br><small>Sonuçlanan kupon: {x.get('n', 0)} · kazanan: {x.get('won', 0)}"
                   f" · açık: {x.get('open', 0)} · kasa sıfırlama: {x.get('resets', 0)}</small>{_spark(x.get('history', []), start)}</div>")
    out.append("</div>")

    def legs_table(legs):
        rows = []
        for l in legs:
            h = K._leg_hit(l)
            rows.append([E(l["time"]), f"<b>{E(l['home'])} – {E(l['away'])}</b><br><small>{E(l['league'])}</small>",
                         MK.get(l["market"], l["market"]),
                         f"<b>{E(l['outcome'].replace('X', '0') if l['market'] == 'IYMS' else l['outcome'])}</b>",
                         _p(l["prob"]) if l["prob"] >= 0.1 else _p1(l["prob"]), _o(l["odds"]), _mark(h)])
        return _table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Sonuç"], rows)

    today = cps[cps["date"] == day]
    if today.empty:
        out.append("<p class='muted'>Bugün için sanal kupon yok (uygun oran/maç bulunamadı).</p>")
    for r in today.itertuples():
        legs = json.loads(r.legs)
        st = {"açık": "⏳ açık", "kazandı": "<span class='mk hit'>✓</span> kazandı", "kaybetti": "<span class='mk miss'>✗</span> kaybetti"}.get(r.status, r.status)
        if r.kasa == "seans":
            stake = f"{_tl(r.stake)} TL" if pd.notna(r.stake) else "kasanın tamamı (önceki seans bitince belli olur)"
            head = f"💼 Seans {r.seq} · {r.start_time}–{r.end_time} · toplam oran <b>{r.total_odds:.2f}</b> · tahmini tutma %{100 * r.est_prob:.0f} · yatırılan: {stake} · {st}"
        else:
            head = (f"🎲 Sistem 3-4-5-6 · 42 kombinasyon × {r.unit:g} TL = <b>{42 * r.unit:g} TL</b> · 6'lı oran {r.total_odds:,.0f} · {st}"
                    + (f" · ödeme {_tl(r.payout)} TL" if pd.notna(r.payout) else ""))
        if pd.notna(r.bank_after):
            head += f" · kasa → <b>{_tl(r.bank_after)} TL</b>"
        out.append(f"<h4>{head}</h4>" + legs_table(legs))
    past = cps[(cps["date"] < day) & cps["status"].isin(["kazandı", "kaybetti"])].head(20)
    if len(past):
        rows = [[E(r.date), "Seans " + str(r.seq) if r.kasa == "seans" else "Sistem", f"{r.total_odds:.2f}",
                 _tl(r.stake), _mark(1 if r.status == "kazandı" else 0), _tl(r.payout), f"<b>{_tl(r.bank_after)}</b>"]
                for r in past.itertuples()]
        out.append("<h4>Geçmiş kuponlar</h4>" + _table(["Tarih", "Kupon", "Oran", "Yatırılan", "Sonuç", "Ödeme", "Kasa"], rows))
    out.append("<p class='muted'><small>Seans kuponunda tüm kasa yatırıldığı için tek bir kayıp kasayı sıfırlar; o durumda 1.000 TL ile "
               "yeniden başlanır ve 'kasa sıfırlama' sayılır. Bu bir test aracıdır, gerçek bahis tavsiyesi değildir.</small></p>")
    return "".join(out)


def build(day: str | None = None, notes: list[str] | None = None, write_index: bool = True) -> str:
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    day = day or datetime.now(tz).strftime("%Y-%m-%d")
    pk, sp = load_day(day)
    ss = json.loads((MODELS_DIR / "specials_summary.json").read_text()) if (MODELS_DIR / "specials_summary.json").exists() else {}
    n_match = pk["fixture_id"].nunique() if not pk.empty else 0

    # 1) Güvenli seçimler: tüm bahis türleri + korner, oranı açık, olasılık >= %75
    safe = pk[["fixture_id", "time", "league", "home", "away", "market", "outcome", "prob", "cur_odds", "value", "hit", "fthg", "ftag"]].rename(
        columns={"cur_odds": "odds", "outcome": "sel"}) if not pk.empty else pd.DataFrame()
    bc = best_corner(sp) if not sp.empty else pd.DataFrame()
    if not bc.empty:
        safe = pd.concat([safe, bc.rename(columns={"selection": "sel", "kind": "market"})[safe.columns]], ignore_index=True)
    if not safe.empty:
        safe = safe[(safe["prob"] >= .75) & safe["odds"].notna()].sort_values("prob", ascending=False)
    safe_rows = [[E(r.time), _match(r), MK[r.market], f"<b>{E(r.sel)}</b>", _bar(r.prob), _o(r.odds), _v(r.value), _mark(r.hit, _score(r))]
                 for r in safe.head(30).itertuples()] if not safe.empty else []

    # 2) Korner
    crn_rows = []
    if not sp.empty:
        allc = sp[sp["kind"] == "KORNER"]
        for fid, g in allc.groupby("fixture_id"):
            r0 = g.iloc[0]
            exp = json.loads(r0["extra"]).get("beklenen_korner")
            wo = g[g["odds"].notna()]
            b = (wo if len(wo) else g).sort_values("prob", ascending=False)
            top = b.iloc[0]
            alt = b.iloc[1:3]
            more = ", ".join(f"{E(x.selection)} {_p(x.prob)} @{_o(x.odds)}" for x in alt.itertuples())
            crn_rows.append((top["prob"], [E(r0["time"]), _match(r0), f"{exp}", f"<b>{E(top['selection'])}</b>",
                                           _bar(top["prob"]), _o(top["odds"]), _v(top["value"]), _mark(top["hit"]),
                                           f"<small>{more}</small>"]))
        crn_rows = [r for _, r in sorted(crn_rows, key=lambda x: -x[0])]

    # 3) İki yarıda KG ve 4) 6+ gol
    def special_rows(kind):
        d = sp[sp["kind"] == kind].sort_values("prob", ascending=False) if not sp.empty else pd.DataFrame()
        return [[E(r.time), _match(r), f"{json.loads(r.extra).get('xg', '—')}", _bar(r.prob, cap=.3), _o(r.odds), _v(r.value),
                 _mark(r.hit, _score(r))] for r in d.head(20).itertuples()] if not d.empty else []

    # İY/MS: her maç için 1/2, 2/1, 1/0, 2/0, 0/0
    hf_rows = []
    if not sp.empty and (sp["kind"] == "IYMS").any():
        for fid, g in sp[sp["kind"] == "IYMS"].groupby("fixture_id"):
            r0 = g.iloc[0]
            cells = []
            for k in ("1/2", "2/1", "1/X", "2/X", "X/X"):
                x = g[g["selection"] == k]
                if x.empty:
                    cells.append("—"); continue
                x = x.iloc[0]
                mk = "" if pd.isna(x["hit"]) else (" <span class='mk hit'>✓</span>" if x["hit"] == 1 else "")
                cells.append(f"{_p1(x['prob'])}<br><small>@{_o(x['odds'])}</small>{mk}")
            dn = g[g["selection"].isin(["1/2", "2/1"])]["prob"].max()
            ht_ft = "" if pd.isna(r0["fthg"]) else f"<b>{_score(r0)}</b>"
            hf_rows.append((dn, [E(r0["time"]), _match(r0)] + cells + [ht_ft or _mark(None)]))
        hf_rows = [r for _, r in sorted(hf_rows, key=lambda x: -x[0])]

    # 5) Tüm maçlar
    all_rows = []
    if not pk.empty:
        for (t, h, a), g in pk.sort_values(["time", "home"]).groupby(["time", "home", "away"], sort=False):
            chip = lambda r: ("hitc" if r.hit == 1 else "missc") if pd.notna(r.hit) else ""
            cells = " ".join(f"<span class='chip {chip(r)}'>{MK[r.market]}: <b>{E(r.outcome)}</b> {_p(r.prob)}"
                             f"{' @' + _o(r.cur_odds) if pd.notna(r.cur_odds) else ''}"
                             f"{' ✓' if r.hit == 1 else (' ✗' if r.hit == 0 else '')}</span>"
                             for r in g.sort_values("prob", ascending=False).itertuples())
            all_rows.append([E(t), _match(g.iloc[0]), _mark(None) if _score(g.iloc[0]) is None else f"<b>{_score(g.iloc[0])}</b>", cells])

    bh, six = ss.get("bh", {}), ss.get("six", {})
    now = datetime.now(tz).strftime("%d.%m.%Y %H:%M")
    dd = datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m.%Y")
    note_html = "".join(f"<div class='note'>⚠️ {E(n)}</div>" for n in (notes or []))
    from src.models import banko as BK
    bst = BK.load_stats()
    bk = pk[BK.mask(pk)].sort_values("prob", ascending=False) if not pk.empty else pk
    bk_rows = [[E(r.time), _match(r), MK[r.market], f"<b>{E(r.outcome)}</b>", _bar(r.prob), _o(r.cur_odds), _mark(r.hit, _score(r))]
               for r in bk.itertuples()] if len(bk) else []
    te, al = bst.get("test", {}), bst.get("tümü", {})
    rule = bst.get("rule", BK.cfg())
    bk_lead = ("<p class='lead'><b>En yüksek isabet hedefli liste.</b> Kural: olasılık ≥%{:.0f}, üç model birbirine yakın "
               "(fark ≤{:.0f} puan), maç sonucu (1/X/2) hariç. ").format(100 * rule["min_prob"], 100 * rule["max_spread"])
    if te.get("hit"):
        bk_lead += (f"Geçmiş testte bu kurala uyan <b>{al['n']:,}</b> seçimin <b>{_p1(al['hit'])}</b>'i tuttu; kuralın hiç "
                    f"görmediği dönemde (2025-26) {te['n']:,} seçimde <b>{_p1(te['hit'])}</b>. Günde ortalama {al['per_day']:.1f} seçim. "
                    "Oranlar düşüktür (çoğu 1.05–1.20); bazı çifte şans seçeneklerinin oranı bültende kapalı olabilir.</p>").replace(",", ".")
    sections = [
        ("banko", "✅ Banko", bk_lead + _table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Sonuç"], bk_rows)),
        ("guvenli", "🛡️ Güvenli Seçimler",
         "<p class='lead'>Riski en düşük, tutma olasılığı en yüksek seçimler (tüm bahis türleri + korner). "
         "Olasılık ≥%75 ve bültende oranı açık olanlar, olasılığa göre sıralı.</p>"
         + _table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Değer", "Sonuç"], safe_rows)),
        ("korner", "🚩 Korner",
         "<p class='lead'>Her maç için en olası toplam korner seçeneği (bültendeki çizgilerden). Beklenen korner = modelin tahmini toplam. "
         "Model korner için en fazla %80 der: geçmiş testte %75–80 aralığı her sezon tutarlıydı, daha yüksek iddialar tutmadı.</p>"
         + _table(["Saat", "Maç", "Beklenen", "Seçim", "Olasılık", "Oran", "Değer", "Sonuç", "Diğer seçenekler"], crn_rows)),
        ("ikiyari", "🔁 İki Yarıda KG",
         f"<p class='lead'>Her iki yarıda da iki takımın gol atması. <b>Nadir bir olay</b>: geçmişte maçların "
         f"{_p1(bh.get('base'))}'inde oldu. Model en olası maçları bulmakta zorlanıyor (en iyi %10'luk dilimde gerçekleşen ~%8.6). "
         f"Liste en olası maçları gösterir; olasılıklar düşüktür.</p>"
         + _table(["Saat", "Maç", "Beklenen gol", "Olasılık", "Oran", "Değer", "Sonuç"], special_rows("IKIYARI_KG"))),
        ("gol6", "⚽ 6+ Gol",
         f"<p class='lead'>Maçta toplam 6 veya daha fazla gol (5.5 Üst). Taban oran {_p1(six.get('base'))}. "
         f"Geçmiş testte her gün en olası 5 maçta gerçekleşen {_p1(six.get('top5'))}, olasılığı ≥%15 olanlarda ~%17. "
         f"Yüksek oranlı, düşük olasılıklı bir bahistir.</p>"
         + _table(["Saat", "Maç", "Beklenen gol", "Olasılık", "Oran (5.5 Üst)", "Değer", "Sonuç"], special_rows("GOL6"))),
        ("iyms", "🔄 İY/MS",
         "<p class='lead'>İlk Yarı / Maç Sonu (0 = beraberlik). <b>1/2</b>: ilk yarı ev sahibi önde, maç deplasmanın · <b>2/1</b>: "
         "ilk yarı deplasman önde, maç ev sahibinin · <b>1/0</b>, <b>2/0</b>: ilk yarı önde olan takım maçı kazanamaz, berabere biter · "
         "<b>0/0</b>: ilk yarı da maç da berabere. Dönüşler (1/2, 2/1) çok nadirdir: geçmişte maçların ~%2.5–3'ünde oldu; "
         "en olası %10'luk dilimde ~%4. Liste dönüş olasılığına göre sıralı.</p>"
         + _table(["Saat", "Maç", "1/2", "2/1", "1/0", "2/0", "0/0", "Skor"], hf_rows)),
        ("tum", "📋 Tüm Maçlar", _table(["Saat", "Maç", "Skor", "Her bahis türünde en olası seçim"], all_rows, "wide")),
        ("kasa", "💰 Sanal Kasa", kasa_html(day)),
        ("dun", "🕘 Dün", yesterday_html(day)),
        ("perf", "📊 Performans", perf_html()),
    ]
    tabs = "".join(f"<a href='#{k}' data-t='{k}'>{t}</a>" for k, t, _ in sections)
    body = "".join(f"<section id='{k}'><h2>{t}</h2>{c}</section>" for k, t, c in sections)
    arch = sorted([p.stem for p in (SITE / "arsiv").glob("*.html")] + [day], reverse=True) if (SITE / "arsiv").exists() else [day]
    arch_links = " ".join(f"<a href='arsiv/{a}.html'>{datetime.strptime(a, '%Y-%m-%d'):%d.%m}</a>" for a in dict.fromkeys(arch[:14]))
    page = f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>PıccoloBet — {dd}</title><style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1d2433;--muted:#6b7280;--line:#e6e8ec;--acc:#1f6feb;--pos:#0f8a4b;--neg:#b54708}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1218;--card:#171b23;--ink:#e6e9ef;--muted:#9aa3b2;--line:#262c38;--acc:#5b9bff;--pos:#3ccf7e;--neg:#f0a35e}}}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}}
header{{padding:18px 16px 8px;max-width:1100px;margin:auto}}h1{{margin:0;font-size:24px;letter-spacing:.2px}}.day{{font-weight:600;margin-top:2px}}.sub{{color:var(--muted);font-size:13px}}
nav{{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);overflow-x:auto;white-space:nowrap}}
nav div{{max-width:1100px;margin:auto;padding:0 10px}}nav a{{display:inline-block;padding:11px 10px;color:var(--muted);text-decoration:none;font-weight:600;border-bottom:2px solid transparent}}
nav a.on{{color:var(--acc);border-color:var(--acc)}}main{{max-width:1100px;margin:auto;padding:8px 12px 40px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:14px 0;display:none}}section.on{{display:block}}
h2{{margin:2px 0 6px;font-size:18px}}h4{{margin:16px 0 6px}}.lead{{color:var(--muted);margin:4px 0 12px;font-size:14px}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}th{{text-align:left;color:var(--muted);font-weight:600;font-size:12px;border-bottom:1px solid var(--line);padding:6px 8px;white-space:nowrap}}
td{{border-bottom:1px solid var(--line);padding:8px;vertical-align:middle}}td small{{color:var(--muted)}}
.bar{{position:relative;width:110px;height:20px;background:var(--line);border-radius:5px;overflow:hidden}}.bar i{{position:absolute;inset:0 auto 0 0}}
.bar i.hi{{background:#2da44e55}}.bar i.mid{{background:#d4a72c55}}.bar i.lo{{background:#8c959f44}}.bar b{{position:relative;padding-left:7px;font-size:13px;line-height:20px}}
.pos{{color:var(--pos);font-weight:600}}.neg{{color:var(--neg)}}.muted{{color:var(--muted)}}
.mk{{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;font-weight:700;font-size:13px;margin-right:5px;color:#fff}}
.mk.hit{{background:#1f9d55}}.mk.miss{{background:#d64545}}.mk.pend{{background:transparent;color:var(--muted);width:auto}}
.chip.hitc{{border-color:#1f9d55;background:#1f9d5518}}.chip.missc{{border-color:#d64545;background:#d6454518}}
.sum{{display:flex;gap:10px;flex-wrap:wrap;margin:6px 0 12px}}.sum div{{border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:14px}}
.chip{{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:2px 9px;margin:2px;font-size:12.5px;white-space:nowrap}}
.note{{background:#fff4d6;color:#7a4b00;border-radius:8px;padding:8px 10px;margin:8px 0;font-size:13px}}
footer{{color:var(--muted);font-size:12px;max-width:1100px;margin:auto;padding:0 16px 30px}}footer a{{color:var(--muted)}}
</style></head><body>
<header><h1>⚽ PıccoloBet</h1><div class="day">Günün tahminleri — {dd}</div><div class="sub">{n_match} maç · güncellendi {now} (İstanbul) · olasılıklar garanti değildir</div>{note_html}</header>
<nav><div>{tabs}</div></nav><main>{body}</main>
<footer><span class='mk hit'>✓</span> tuttu · <span class='mk miss'>✗</span> tutmadı · ⏳ sonuç bekleniyor (sonuçlar ertesi gün işlenir).<br>Değer = olasılık × oran − 1 (⭐ pozitif). Oranlar Nesine bülteninden; "—" = bültende oran yok/kapalı.<br>
Geçmiş günler: {arch_links}<br>Bu sayfa istatistiksel bir tahmin aracıdır, kazanç garantisi vermez. Bahis yalnızca yasal platformlarda ve kaybetmeyi göze alabileceğin miktarla oynanmalı.</footer>
<script>
const show=k=>{{document.querySelectorAll('section').forEach(s=>s.classList.toggle('on',s.id===k));
document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on',a.dataset.t===k));}};
addEventListener('hashchange',()=>show(location.hash.slice(1)||'banko'));show(location.hash.slice(1)||'banko');
</script></body></html>"""
    SITE.mkdir(exist_ok=True)
    (SITE / "arsiv").mkdir(exist_ok=True)
    if write_index:
        (SITE / "index.html").write_text(page, encoding="utf-8")
    (SITE / "arsiv" / f"{day}.html").write_text(page.replace("href='arsiv/", "href='"), encoding="utf-8")
    (SITE / ".nojekyll").write_text("")
    return str(SITE / "index.html")


if __name__ == "__main__":
    import sys
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
