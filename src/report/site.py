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


def _mark(hit, score=None, status=None):
    """Sonuç işareti: yeşil ✓ tuttu, kırmızı ✗ tutmadı, gri ⏳ sonuç bekleniyor, ↷ ertelendi."""
    sc = f"<small>{E(score)}</small>" if score else ""
    if status == "ERT":
        return "<span class='mk pend' title='Maç ertelendi'>↷</span><small>ertelendi</small>"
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
    pk = pd.read_sql("SELECT p.*, f.time, f.fthg, f.ftag, f.status AS fstatus FROM predictions p JOIN fixtures f USING(fixture_id) "
                     "WHERE f.date=:d AND p.is_pick=1", eng, params={"d": day})
    sp = pd.read_sql("SELECT s.*, f.time, f.fthg, f.ftag, f.status AS fstatus FROM special_predictions s JOIN fixtures f USING(fixture_id) "
                     "WHERE f.date=:d", eng, params={"d": day})
    return pk, sp


def best_corner(sp: pd.DataFrame, need_odds=True) -> pd.DataFrame:
    c = sp[sp["kind"] == "KORNER"]
    if need_odds:
        c = c[c["odds"].notna()]
    if c.empty:
        return c
    return c.loc[c.groupby("fixture_id")["prob"].idxmax()]


def perf_html() -> str:
    """Sade performans özeti: kartlar + gün gün tablo; ayrıntılar katlanır bölümde."""
    from src import coupons as C
    from src.models import banko as BK
    eng = engine()
    pk = pd.read_sql("SELECT f.date AS run_date, p.market, p.prob, p.p_dc, p.p_odds, p.p_sim, p.hit FROM predictions p "
                     "JOIN fixtures f USING(fixture_id) WHERE p.is_pick=1 AND p.hit IS NOT NULL", eng)
    cut30 = (pd.Timestamp.today().normalize() - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    try:
        cps = pd.read_sql("SELECT * FROM coupons WHERE date >= :d ORDER BY date", eng, params={"d": cut30})
    except Exception:
        cps = pd.DataFrame()

    def rate(d):
        return (int(d["hit"].sum()), len(d)) if len(d) else (0, 0)

    def card(title, won, n, note=""):
        pct = f"%{100 * won / n:.0f}" if n else "—"
        return (f"<div style='min-width:180px;flex:1'><small class='muted'>{title}</small><br>"
                f"<span style='font-size:26px;font-weight:700'>{pct}</span><br><small>{won} / {n} tuttu{note}</small></div>")

    p30 = pk[pk["run_date"] >= cut30]
    bk = p30[BK.mask(p30)] if len(p30) else p30
    hi = p30[p30["prob"] >= .75]
    cst = [(r.date, r.type, C.status(json.loads(r.legs), r.type)[0]) for r in cps.itertuples()] if len(cps) else []
    cdone = [x for x in cst if x[2] != "açık"]
    out = ["<p class='lead'>Son 30 günün canlı sonuçları (maç öncesi verilen tahminler, gerçek skorlarla).</p><div class='sum'>",
           card("✅ Banko seçimler", *rate(bk)), card("🛡️ Olasılığı %75+ seçimler", *rate(hi)),
           card("🎟️ Kuponlar", sum(x[2] == "kazandı" for x in cdone), len(cdone)), card("📋 Tüm seçimler", *rate(p30)), "</div>"]

    # Gün gün (son 7 gün)
    days = sorted(set(pk["run_date"]) | {x[0] for x in cst}, reverse=True)[:7]
    rows = []
    icon = {"kazandı": "<span class='mk hit'>✓</span>", "kaybetti": "<span class='mk miss'>✗</span>", "açık": "⏳"}
    for d in days:
        a = pk[pk["run_date"] == d]
        b = a[BK.mask(a)] if len(a) else a
        h = a[a["prob"] >= .75]
        f = lambda x: f"{int(x['hit'].sum())}/{len(x)}" if len(x) else "—"
        kup = " ".join(f"{icon[st]}<small>{C.TYPES.get(t, t).split()[0]}</small>" for dd, t, st in cst if dd == d) or "—"
        rows.append([pd.Timestamp(d).strftime("%d.%m"), f(b), f(h), f(a), kup])
    if rows:
        out.append("<h4>Gün gün</h4>" + _table(["Gün", "✅ Banko", "🛡️ %75+", "📋 Tümü", "🎟️ Kuponlar"], rows))
    else:
        out.append("<p class='muted'>Henüz sonuçlanmış tahmin yok; ilk sonuçlar ertesi gün işlenir.</p>")

    # Geçmiş test özeti (tek cümle)
    bst = BK.load_stats()
    if bst.get("tümü", {}).get("hit"):
        out.append(f"<p class='muted'>Geçmiş testte (2023–2026, geleceği görmeden): Banko seçimlerin <b>{_p1(bst['tümü']['hit'])}</b>'i tuttu. "
                   "Model \"%X\" dediğinde gerçekleşen oran genelde %X'e çok yakın (aşağıdaki ayrıntıda).</p>")

    # Ayrıntılar (katlanır)
    det = []
    if len(pk):
        pk2 = pk.assign(bin=pd.cut(pk["prob"], [0, .5, .6, .7, .8, .9, 1.01], right=False,
                                   labels=["<%50", "%50–60", "%60–70", "%70–80", "%80–90", "%90+"]))
        g = pk2.groupby("bin", observed=False).agg(n=("hit", "size"), h=("hit", "mean"))
        det.append("<h4>Canlı: model dedi → gerçekleşen</h4>" + _table(["Model dedi", "n", "Gerçekleşen"],
                   [[i, int(r.n), _p1(r.h)] for i, r in g.iterrows() if r.n]))
    bs = MODELS_DIR / "backtest_summary.json"
    if bs.exists():
        s2 = json.loads(bs.read_text())
        det.append("<h4>Geçmiş test: model dedi → gerçekleşen</h4>" + _table(["Model dedi", "Tahmin", "Gerçekleşen"],
                   [[r["bin"], f"{int(float(r['n'])):,}".replace(",", "."), _p1(float(r["hit"]))] for r in s2["by_bin"] if float(r["n"]) > 0]))
    if det:
        out.append("<details><summary><b>Ayrıntılı kalibrasyon tabloları</b></summary>" + "".join(det) + "</details>")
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
        rows.append([E(r.time), _match(r), MK[r.market], f"<b>{E(r.outcome)}</b>", _p(r.prob), _o(r.cur_odds), _mark(r.hit, _score(r), getattr(r, 'fstatus', None))])
    for r in (bc.itertuples() if len(bc) else []):
        rows.append([E(r.time), _match(r), MK["KORNER"], f"<b>{E(r.selection)}</b>", _p(r.prob), _o(r.odds), _mark(r.hit)])
    return (head + sumh + "<h4>Dünün kuponları</h4>" + coupons_html(prev, compact=True)
            + "<h4>Dünün tahminleri</h4>" + _table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Sonuç"], rows))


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


def ticker_html(day: str) -> str:
    """Üstte soldan sağa akan ince skor şeridi: saat/skor, maç, en güvenilen tahmin ve ✓/✗."""
    eng = engine()
    now_utc = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    pk = pd.read_sql("""SELECT p.fixture_id, p.market, p.outcome, p.prob, p.hit, f.time, f.kickoff_utc, f.home, f.away,
                        f.fthg, f.ftag, f.status FROM predictions p JOIN fixtures f USING(fixture_id)
                        WHERE f.date=:d AND p.is_pick=1""", eng, params={"d": day})
    if pk.empty:
        return ""
    best = pk.loc[pk.groupby("fixture_id")["prob"].idxmax()].sort_values(["time", "home"])
    items = []
    for r in best.itertuples():
        if r.status == "ERT":
            state = "<span class='tk-st'>ERT</span>"
        elif pd.notna(r.fthg):
            state = f"<span class='tk-sc'>{int(r.fthg)}-{int(r.ftag)}</span>"
        elif r.kickoff_utc and r.kickoff_utc <= now_utc:
            state = "<span class='tk-live'>● oynanıyor</span>"
        else:
            state = f"<span class='tk-t'>{E(r.time)}</span>"
        mark = "" if pd.isna(r.hit) else (" <b class='tk-ok'>✓</b>" if r.hit == 1 else " <b class='tk-no'>✗</b>")
        oc = r.outcome.replace("X", "0") if r.market == "IYMS" else r.outcome
        items.append(f"<span class='tk-i'>{state} {E(r.home)} – {E(r.away)} <span class='tk-p'>· {MK.get(r.market, r.market)} "
                     f"{E(oc)} {_p(r.prob)}{mark}</span></span>")
    track = "<span class='tk-sep'>│</span>".join(items)
    secs = max(25, 7 * len(items))
    return (f"<div class='tk' title='Skorlar maç saatlerinde saatte bir güncellenir'><div class='tk-track' style='animation-duration:{secs}s'>"
            f"<span class='tk-half'>{track}<span class='tk-sep'>│</span></span><span class='tk-half' aria-hidden='true'>{track}"
            f"<span class='tk-sep'>│</span></span></div></div>")


def editor_html() -> str:
    """Editör köşesi: editörün seçimleri + aynı seçim için oran, model olasılığı, değer ve sonuç."""
    from src.fetch.editor import _cfg, load
    c = _cfg()
    d = load(30)
    head = (f"<p class='lead'><b>{E(c['name'])}</b> — editörün kendi seçimleri. Yanında aynı seçim için Nesine oranı, "
            "modelimizin olasılığı ve değer (olasılık × oran − 1) gösterilir; maç bitince ✓/✗ işlenir. Bizim liglerimizde "
            "olmayan maçlar da eklenir; onlarda olasılık Nesine oranlarından hesaplanır <small>(piyasa)</small>.</p>")
    foto = (load_config().get("editor", {}) or {}).get("foto") or "img/editor.jpg"
    if (SITE / foto).exists():   # editörün fotoğrafı (küçük, yuvarlak)
        head = f"<div class='edhead'><img src='/{E(foto)}' alt='{E(c['name'])}'>{head}</div>"
    if d.empty:
        return head + "<p class='muted'>Henüz seçim girilmedi.</p>"
    done = d[d["hit"].notna()]
    m = done[done["model_prob"].notna()]
    exp = m["model_prob"].mean() if len(m) else None
    summ = (f"<div class='sum'><div>Editör (son 30 gün)<br><b>{int(done['hit'].sum())}/{len(done)}</b> tuttu"
            f"{' (' + _p(done['hit'].mean()) + ')' if len(done) else ''}</div>"
            f"<div>Bu seçimler için beklenen (model/piyasa)<br><b>{_p(exp) if exp is not None else '—'}</b></div></div>")
    # her form gönderimi bir kupon: aynı gün gönderilenler Kupon 1, Kupon 2, ... (gönderim sırasına göre)
    d = d.assign(_ts=pd.to_datetime(d["submitted"], dayfirst=True, errors="coerce"))
    d["_day"] = d["_ts"].dt.normalize()
    order = d.drop_duplicates("submitted").sort_values("_ts")
    order["_no"] = order.groupby("_day").cumcount() + 1
    no = dict(zip(order["submitted"], order["_no"]))
    blocks, n_cp, n_cp_hit = [], 0, 0
    for sub in order.sort_values("_ts", ascending=False)["submitted"]:
        g = d[d["submitted"] == sub].sort_values(["match_date", "time"])
        hits = g["hit"]
        if (hits == 0).any():
            st, n_cp = "<span class='neg'>✗ yattı</span>", n_cp + 1
        elif hits.notna().all():
            st, n_cp, n_cp_hit = "<span class='pos'>✓ tuttu</span>", n_cp + 1, n_cp_hit + 1
        else:
            st = "⏳ sürüyor"
        tot_o = g["odds"].prod() if g["odds"].notna().all() else None
        tot_p = g["model_prob"].prod() if g["model_prob"].notna().all() else None
        ts = g["_ts"].iloc[0]
        info = [f"{len(g)} maç"]
        if len(g) > 1 and tot_o:
            info.append(f"toplam oran <b>{tot_o:.2f}</b>")
        if len(g) > 1 and tot_p:
            info.append(f"hepsinin tutma olasılığı <b>{_p(tot_p)}</b>")
        title = (f"<h4>📋 {ts.strftime('%d.%m') if pd.notna(ts) else ''} · Kupon {no[sub]} "
                 f"<small class='muted'>({ts.strftime('%H:%M') if pd.notna(ts) else ''})</small> — {st}</h4>"
                 f"<p class='muted' style='margin:0 0 6px'>{' · '.join(info)}</p>")
        note = next((x for x in g["note"] if isinstance(x, str) and x), "")
        if note:
            title += f"<p style='margin:0 0 6px'><i>“{E(note)}”</i></p>"
        rows = []
        for r in g.itertuples():
            mt = f"<b>{E(r.home)} – {E(r.away)}</b><br><small>{E(r.league)}</small>" if r.home else f"<b>{E(r.match_text)}</b><br><small class='muted'>bültende bulunamadı</small>"
            val = r.model_prob * r.odds - 1 if pd.notna(r.model_prob) and pd.notna(r.odds) else None
            when = f"{E(pd.Timestamp(r.match_date).strftime('%d.%m') if r.match_date else '')} {E(r.time or '')}"
            rows.append([when, mt, E(r.market_label), f"<b>{E(r.outcome or r.selection)}</b>", _o(r.odds),
                         (_p(r.model_prob) + (" <small class='muted'>(piyasa)</small>" if r.src == "M" else ""))
                         if pd.notna(r.model_prob) else "—", _v(val), _mark(r.hit, _score(r)),
                         f"<small>{E(r.comment or '')}</small>"])
        blocks.append(title + _table(["Tarih", "Maç", "Bahis", "Seçim", "Oran", "Olasılık", "Değer", "Sonuç", "Yorum"], rows))
    if n_cp:
        summ = summ[:-len("</div>")] + f"<div>Kuponlar<br><b>{n_cp_hit}/{n_cp}</b> tuttu</div></div>"
    return head + summ + "".join(blocks)


def sportoto_html() -> str:
    """Güncel Spor Toto programı: bizim 1/0/2 olasılıklarımız, halkın oynama yüzdesi, tek ve çifte önerisi."""
    from src.fetch.sportoto import load_program
    p = load_program()
    if p.empty:
        return "<p class='muted'>Spor Toto programı henüz alınamadı.</p>"
    lab = {"1": "1", "X": "0", "2": "2"}
    has = p["p1"].notna()
    # en belirsiz 4 maça çifte (en olası iki sonuç), diğerlerine tek
    p["pmax"] = p[["p1", "pX", "p2"]].max(axis=1)
    doubles = set(p[has].nsmallest(4, "pmax")["match_no"])
    rows, single_prob, combo_prob = [], 1.0, 1.0
    for r in p.itertuples():
        if pd.isna(r.p1):
            why = "veri yok" if r.fixture_id is None or pd.isna(r.fixture_id) else (r.veri_notu or "tahmin yok").replace("yetersiz veri: ", "")
            rows.append([r.match_no, f"<b>{E(r.name)}</b><br><small>{E(r.date or '')} {E(r.time or '')}</small>", "—", "—", "—",
                         f"{r.pct1:.0f} / {r.pct0:.0f} / {r.pct2:.0f}", f"<small class='muted'>{E(why)}</small>", "—", "⏳"])
            continue
        probs = {"1": r.p1, "X": r.pX, "2": r.p2}
        order = sorted(probs, key=probs.get, reverse=True)
        single = order[0]
        single_prob *= probs[single]
        pick2 = order[:2] if r.match_no in doubles else [single]
        combo_prob *= sum(probs[o] for o in pick2)
        res = None
        if pd.notna(r.fthg):
            res = "1" if r.fthg > r.ftag else ("X" if r.fthg == r.ftag else "2")
        mark = _mark(None) if res is None else _mark(int(res == single), f"{int(r.fthg)}-{int(r.ftag)}")
        cells = [f"<b>{_p(probs[o])}</b>" if o == single else _p(probs[o]) for o in ("1", "X", "2")]
        rows.append([r.match_no, f"<b>{E(r.name)}</b><br><small>{E(r.date or '')} {E(r.time or '')}</small>", *cells,
                     f"{r.pct1:.0f} / {r.pct0:.0f} / {r.pct2:.0f}", f"<b>{lab[single]}</b>",
                     "<b>" + "-".join(lab[o] for o in pick2) + "</b>" + (" <small>(çifte)</small>" if len(pick2) > 1 else ""), mark])
    n_pred = int(has.sum())
    head = (f"<p class='lead'>Program {int(p['pno'].iloc[0])} · son oynama {E(str(p['last_play'].iloc[0]))}. "
            "Olasılıklar bizim modelimizden (0 = beraberlik); <b>Halk %</b> Nesine'de oynayanların dağılımı. "
            f"{n_pred}/15 maça tahmin var; veri olmayan maçlara tahmin yapılmaz.</p>")
    summ = (f"<div class='sum'><div>Tek kolon (her maçta en olası sonuç)<br><b>tutma olasılığı {_p1(single_prob) if single_prob >= .001 else '%0.1’den az'}</b>"
            f" <small>({n_pred} maç)</small></div><div>Önerilen kupon: {len(doubles)} çifte + {n_pred - len(doubles)} tek = "
            f"<b>{2 ** len(doubles)} kolon</b><br><b>tutma olasılığı {_p1(combo_prob)}</b></div></div>")
    return head + summ + _table(["No", "Maç", "1", "0", "2", "Halk % (1/0/2)", "Tek", "Önerilen", "Sonuç"], rows) + \
        "<p class='muted'><small>Spor Toto'da 15 maçın hepsini bilmek gerekir; tek tek olasılıklar yüksek olsa bile toplam tutma ihtimali düşüktür. " \
        "Çifte, modelin en kararsız olduğu 4 maça konur.</small></p>"


def no_data_html(day: str) -> str:
    """Tahmin yapılmayan maçlar: (1) takip edilen ligde yetersiz takım verisi, (2) veri toplanan ligler.
    Bu maçlar için olasılık / seçim verilmez; yalnız bülten bilgisi ve veri birikimi gösterilir."""
    from src.fetch.collect import progress
    from src.leagues import COLLECT_LEAGUES
    eng = engine()
    out = ["<p class='lead'><b>Veri yoksa tahmin yok.</b> Bu sekmedeki maçlar için tahmin yapılmaz ve kuponlara girmez. "
           "Yeterli veri biriktiğinde otomatik olarak normal analize alınırlar.</p>"]
    f = pd.read_sql("SELECT time, league, home, away, veri_notu FROM fixtures WHERE date=:d AND veri_notu IS NOT NULL "
                    "ORDER BY time", eng, params={"d": day})
    out.append("<h4>Takip edilen liglerde yetersiz veri</h4>")
    if f.empty:
        out.append("<p class='muted'>Bugün yok — takip edilen liglerdeki tüm maçlar için yeterli veri var.</p>")
    else:
        out.append(_table(["Saat", "Maç", "Neden tahmin yok"],
                          [[E(r.time), f"<b>{E(r.home)} – {E(r.away)}</b><br><small>{E(r.league)}</small>", E(r.veri_notu)]
                           for r in f.itertuples()]))
    c = pd.read_sql("""SELECT f.fixture_id, f.time, f.league, f.home, f.away, f.status, f.fthg, f.ftag FROM fixtures f
                       WHERE f.date=:d AND f.league IN (%s) ORDER BY f.time""" % ",".join(f"'{k}'" for k in COLLECT_LEAGUES),
                    eng, params={"d": day})
    out.append("<h4>Veri toplanan ligler (TFF 1. Lig, TFF 2. Lig, Suudi Pro Lig)</h4>")
    pr = progress()
    bars = []
    for lg, p in pr.items():
        w = min(100, 100 * p["hazir"] / max(p["hedef"], 1))
        bars.append(f"<div style='min-width:200px;flex:1'><b>{E(lg)}</b><br><div class='bar' style='width:100%'>"
                    f"<i class='mid' style='width:{w:.0f}%'></i><b>{p['hazir']} / {p['hedef']}</b></div>"
                    f"<small class='muted'>sonuçlu ve oranlı maç (toplanan: {p['toplanan']})</small></div>")
    out.append("<div class='sum'>" + "".join(bars) + "</div>")
    if c.empty:
        out.append("<p class='muted'>Bugün bu liglerde bültende maç yok.</p>")
    else:
        from src.fetch.odds import odds_for
        _, cur = odds_for(c["fixture_id"].tolist())
        rows = []
        for r in c.itertuples():
            ms = cur.get(r.fixture_id, {}).get("MS", {})
            odds = " · ".join(f"{k}: {_o(ms.get(k))}" for k in ("1", "X", "2")) if ms else "—"
            sc = f"<b>{int(r.fthg)}-{int(r.ftag)}</b>" if pd.notna(r.fthg) else "⏳"
            rows.append([E(r.time), f"<b>{E(r.home)} – {E(r.away)}</b><br><small>{E(r.league)}</small>", odds, sc])
        out.append(_table(["Saat", "Maç", "Nesine oranı (1 · X · 2)", "Skor"], rows))
    return "".join(out)


def coupons_html(day: str, compact: bool = False) -> str:
    from src import coupons as C
    df = C.load(day)
    if df.empty:
        return "<p class='muted'>Bu gün için kupon yok (uygun maç / oran bulunamadı).</p>"
    out = []
    if not compact:
        out.append("<p class='lead'>Modelin en güvendiği tahminlerden kurulan günün kuponları. Yalnızca başlamamış maçlar kullanılır; "
                   "kupondaki bir maç başlayınca kupon donar ve sonraki güncellemelerde değişmez. Tahmini tutma = maç olasılıklarının "
                   "çarpımı. Oranlar Nesine bülteninden.</p>")
    for r in df.itertuples():
        legs = json.loads(r.legs)
        st, hits = C.status(legs, r.type)
        badge = {"kazandı": "<span class='mk hit'>✓</span> tuttu", "kaybetti": "<span class='mk miss'>✗</span> yattı",
                 "açık": "⏳ devam ediyor"}[st]
        p = r.est_prob
        ptxt = _p(p) if p >= 0.1 else _p1(p)
        title = C.TYPES.get(r.type, r.type)
        if r.type == "surpriz" and len(legs) < 6:
            title = f"🎲 Sürpriz {len(legs)} Maç — sistem 3-{len(legs)} <small class='muted'>(bugün yeterli maç yok)</small>"
        if r.type == "surpriz":
            info = f"en az 3 maçın tutma olasılığı <b>{_p1(p) if p >= .001 else '%0.1’den az'}</b>"
        else:
            info = f"toplam oran <b>{_tl(r.total_odds)}</b> · tahmini tutma <b>{ptxt}</b>"
        out.append(f"<div class='cp'><div class='cph'><b>{title}</b> · {len(legs)} maç · {info} · {badge}</div>")
        rows = []
        for l, h in zip(legs, hits):
            oc = l["outcome"].replace("X", "0") if l["market"] == "IYMS" else l["outcome"]
            rows.append([E(l["time"]), f"<b>{E(l['home'])} – {E(l['away'])}</b><br><small>{E(l['league'])}</small>",
                         MK.get(l["market"], l["market"]), f"<b>{E(oc)}</b>", _p(l["prob"]) if l["prob"] >= .1 else _p1(l["prob"]),
                         _o(l["odds"]), _mark(None if h == "E" else h, None, "ERT" if h == "E" else None)])
        out.append(_table(["Saat", "Maç", "Bahis", "Seçim", "Olasılık", "Oran", "Sonuç"], rows) + "</div>")
    if not compact:
        out.append("<p class='muted'><small>🛡️ 1.50: 2–3 maç, oran 1.50–1.65 · 🎯 Karışık: oran 8–10, maç sayısı serbest, tutma olasılığı "
                   "en yüksek kombinasyon · 🚩 Korner: 4 maçta en olası korner seçeneği · 🎲 Sürpriz: 6+ gol / İY-MS 1/2, 2/1 / iki yarıda "
                   "KG seçeneklerinden 6 maç. Kuponlar garanti değildir; maç sayısı arttıkça tutma olasılığı hızla düşer.</small></p>")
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
    safe_rows = [[E(r.time), _match(r), MK[r.market], f"<b>{E(r.sel)}</b>", _bar(r.prob), _o(r.odds), _v(r.value), _mark(r.hit, _score(r), getattr(r, 'fstatus', None))]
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
                                           _bar(top["prob"]), _o(top["odds"]), _v(top["value"]), _mark(top["hit"], None, top.get("fstatus")),
                                           f"<small>{more}</small>"]))
        crn_rows = [r for _, r in sorted(crn_rows, key=lambda x: -x[0])]

    # 3) İki yarıda KG ve 4) 6+ gol
    def special_rows(kind):
        d = sp[sp["kind"] == kind].sort_values("prob", ascending=False) if not sp.empty else pd.DataFrame()
        return [[E(r.time), _match(r), f"{json.loads(r.extra).get('xg', '—')}", _bar(r.prob, cap=.3), _o(r.odds), _v(r.value),
                 _mark(r.hit, _score(r), getattr(r, 'fstatus', None))] for r in d.head(20).itertuples()] if not d.empty else []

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
    bk_rows = [[E(r.time), _match(r), MK[r.market], f"<b>{E(r.outcome)}</b>", _bar(r.prob), _o(r.cur_odds), _mark(r.hit, _score(r), getattr(r, 'fstatus', None))]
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
        ("kupon", "🎟️ Kuponlar", coupons_html(day)),
        ("toto", "🎯 Spor Toto", sportoto_html()),
        ("editor", "✍️ " + E((load_config().get("editor", {}) or {}).get("ad", "Editör")), editor_html()),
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
        ("dun", "🕘 Dün", yesterday_html(day)),
        ("perf", "📊 Performans", perf_html()),
    ]
    tabs = "".join(f"<a href='#{k}' data-t='{k}'>{t}</a>" for k, t, _ in sections)
    body = "".join(f"<section id='{k}'><h2>{t}</h2>{c}</section>" for k, t, c in sections)
    arch = sorted([p.stem for p in (SITE / "arsiv").glob("*.html")] + [day], reverse=True) if (SITE / "arsiv").exists() else [day]
    arch_links = " ".join(f"<a href='arsiv/{a}.html'>{datetime.strptime(a, '%Y-%m-%d'):%d.%m}</a>" for a in dict.fromkeys(arch[:14]))
    page = f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>PiccoloBet — {dd}</title><style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1d2433;--muted:#6b7280;--line:#e6e8ec;--acc:#1f6feb;--pos:#0f8a4b;--neg:#b54708}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1218;--card:#171b23;--ink:#e6e9ef;--muted:#9aa3b2;--line:#262c38;--acc:#5b9bff;--pos:#3ccf7e;--neg:#f0a35e}}}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}}
header{{padding:18px 16px 8px;max-width:1100px;margin:auto}}h1{{margin:0;font-size:24px;letter-spacing:.2px}}.day{{font-weight:600;margin-top:2px}}.sub{{color:var(--muted);font-size:13px}}
nav{{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);overflow-x:auto;white-space:nowrap}}
nav div{{max-width:1100px;margin:auto;padding:0 10px}}nav a{{display:inline-block;padding:11px 10px;color:var(--muted);text-decoration:none;font-weight:600;border-bottom:2px solid transparent}}
nav a.on{{color:var(--acc);border-color:var(--acc)}}main{{max-width:1100px;margin:auto;padding:8px 12px 40px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:14px 0;display:none}}section.on{{display:block}}
h2{{margin:2px 0 6px;font-size:18px}}h4{{margin:16px 0 6px}}.lead{{color:var(--muted);margin:4px 0 12px;font-size:14px}}.edhead{{display:flex;align-items:center;gap:12px}}.edhead img{{width:56px;height:56px;border-radius:50%;object-fit:cover;flex:none;border:2px solid var(--line, #ddd)}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}th{{text-align:left;color:var(--muted);font-weight:600;font-size:12px;border-bottom:1px solid var(--line);padding:6px 8px;white-space:nowrap}}
td{{border-bottom:1px solid var(--line);padding:8px;vertical-align:middle}}td small{{color:var(--muted)}}
.bar{{position:relative;width:110px;height:20px;background:var(--line);border-radius:5px;overflow:hidden}}.bar i{{position:absolute;inset:0 auto 0 0}}
.bar i.hi{{background:#2da44e55}}.bar i.mid{{background:#d4a72c55}}.bar i.lo{{background:#8c959f44}}.bar b{{position:relative;padding-left:7px;font-size:13px;line-height:20px}}
.pos{{color:var(--pos);font-weight:600}}.neg{{color:var(--neg)}}.muted{{color:var(--muted)}}
.mk{{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;font-weight:700;font-size:13px;margin-right:5px;color:#fff}}
.mk.hit{{background:#1f9d55}}.mk.miss{{background:#d64545}}.mk.pend{{background:transparent;color:var(--muted);width:auto}}
.chip.hitc{{border-color:#1f9d55;background:#1f9d5518}}.chip.missc{{border-color:#d64545;background:#d6454518}}
.sum{{display:flex;gap:10px;flex-wrap:wrap;margin:6px 0 12px}}.sum div{{border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:14px}}
details{{margin-top:14px}}summary{{cursor:pointer;color:var(--acc)}}
.cp{{border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:12px 0}}.cph{{margin-bottom:6px;font-size:14.5px}}
.chip{{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:2px 9px;margin:2px;font-size:12.5px;white-space:nowrap}}
.note{{background:#fff4d6;color:#7a4b00;border-radius:8px;padding:8px 10px;margin:8px 0;font-size:13px}}
footer{{color:var(--muted);font-size:12px;max-width:1100px;margin:auto;padding:0 16px 30px}}footer a{{color:var(--muted)}}
.tk{{overflow:hidden;white-space:nowrap;background:var(--card);border-bottom:1px solid var(--line);font-size:13px;height:30px;line-height:30px}}
.tk-track{{display:inline-flex;animation-name:tkmove;animation-timing-function:linear;animation-iteration-count:infinite}}
.tk:hover .tk-track,.tk:active .tk-track{{animation-play-state:paused}}
@keyframes tkmove{{from{{transform:translateX(-50%)}}to{{transform:translateX(0)}}}}
.tk-half{{display:inline-flex;align-items:center}}.tk-i{{padding:0 12px}}.tk-sep{{color:var(--line)}}
.tk-t{{color:var(--muted);font-weight:600}}.tk-sc{{font-weight:700;background:var(--line);border-radius:4px;padding:1px 6px}}
.tk-live{{color:#d64545;font-weight:600}}.tk-st{{color:var(--muted)}}.tk-p{{color:var(--muted)}}.tk-ok{{color:#1f9d55}}.tk-no{{color:#d64545}}
@media (prefers-reduced-motion:reduce){{.tk-track{{animation:none}}.tk{{overflow-x:auto}}}}
</style></head><body>
{ticker_html(day)}
<header><h1>⚽ PiccoloBet</h1><div class="day">Günün tahminleri — {dd}</div><div class="sub">{n_match} maç · güncellendi {now} (İstanbul) · olasılıklar garanti değildir</div>{note_html}</header>
<nav><div>{tabs}</div></nav><main>{body}</main>
<footer><span class='mk hit'>✓</span> tuttu · <span class='mk miss'>✗</span> tutmadı · ⏳ sonuç bekleniyor · ↷ ertelendi. Skorlar ve üstteki şerit maç saatlerinde (13:30–01:30) saatte bir güncellenir;
korner, İY/MS ve iki yarı KG sonuçları ilk yarı/korner verisi gerektirdiği için maçtan 1–3 gün sonra işlenir.<br>Değer = olasılık × oran − 1 (⭐ pozitif). Oranlar Nesine bülteninden; "—" = bültende oran yok/kapalı.<br>
Geçmiş günler: {arch_links}<br>Bu sayfa istatistiksel bir tahmin aracıdır, kazanç garantisi vermez. Bahis yalnızca yasal platformlarda ve kaybetmeyi göze alabileceğin miktarla oynanmalı.</footer>
<script>
const show=k=>{{document.querySelectorAll('section').forEach(s=>s.classList.toggle('on',s.id===k));
document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on',a.dataset.t===k));}};
addEventListener('hashchange',()=>show(location.hash.slice(1)||'kupon'));show(location.hash.slice(1)||'kupon');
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
