"""WhatsApp bildirimi — CallMeBot (ücretsiz, kişisel kullanım).

Kurulum (bir kez, telefonundan):
  1. callmebot.com'daki güncel bot numarasını rehbere ekle.
  2. O numaraya WhatsApp'tan "I allow callmebot to send me messages" yaz.
  3. Gelen API anahtarını .env'ye yaz: WHATSAPP_PHONE=+905xxxxxxxxx, CALLMEBOT_APIKEY=...
Test:  python -m src.report.whatsapp --test      Önizleme: python -m src.report.whatsapp --dry-run
"""
from __future__ import annotations

import argparse
import time

import pandas as pd
import requests

from src.config import env, get_logger, load_config

log = get_logger("whatsapp")
URL = "https://api.callmebot.com/whatsapp.php"
CHUNK = 1400
MARKET_TR = {"MS": "MS", "CS": "ÇŞ", "KG": "KG", "O15": "1.5", "O25": "2.5", "O35": "3.5"}


def _cfg() -> dict:
    c = load_config().get("whatsapp", {}) or {}
    return {"enabled": c.get("enabled", True), "top_n": c.get("top_n", 10),
            "oneri_min_prob": c.get("oneri_min_prob", 0.80), "oneri_max": c.get("oneri_max", 5),
            "oneri_exclude_low_agreement": c.get("oneri_exclude_low_agreement", True)}


def oneriler(picks: pd.DataFrame) -> pd.DataFrame:
    """Öneri listesi: olasılık eşiği üstü, oranı bültende açık, (isteğe bağlı) düşük uyumlu olmayan;
    önce pozitif değerliler, sonra olasılığa göre."""
    c = _cfg()
    d = picks[(picks["prob"] >= c["oneri_min_prob"]) & picks["cur_odds"].notna()]
    if c["oneri_exclude_low_agreement"]:
        d = d[d["agreement"] != "düşük"]
    d = d.assign(_pos=(d["value"] > 0).astype(int)).sort_values(["_pos", "prob"], ascending=False)
    return d.head(c["oneri_max"])


def _line(r) -> str:
    v = f"{100 * r.value:+.1f}%".replace("-", "−") if pd.notna(r.value) else ""
    star = " ⭐" if pd.notna(r.value) and r.value > 0 else ""
    odds = f" @{r.cur_odds:.2f}" if pd.notna(r.cur_odds) else ""
    return f"{r.time} {r.home}–{r.away} | {MARKET_TR[r.market]} {r.outcome} %{100 * r.prob:.0f}{odds} {v}{star}".rstrip()


def build_message(picks: pd.DataFrame, run_date: str, n_matches: int) -> str:
    from src.report.daily_report import performance_tables
    c = _cfg()
    d = pd.Timestamp(run_date)
    L = [f"⚽ *PıccoloBet — {d:%d.%m.%Y}* — {n_matches} maç"]
    if picks.empty:
        L.append("Bugün takip edilen liglerde maç yok.")
    else:
        on = oneriler(picks)
        L += ["", f"🎯 *Öneriler* (olasılık ≥%{100 * c['oneri_min_prob']:.0f}, oran açık" +
              (", uyum düşük değil)" if c["oneri_exclude_low_agreement"] else ")")]
        L += [_line(r) for r in on.itertuples()] or ["Bugün kriterlere uyan öneri yok."]
        L += ["", f"📈 *En olası {c['top_n']}*"]
        L += [_line(r) for r in picks.sort_values("prob", ascending=False).head(c["top_n"]).itertuples()]
        pos = picks[picks["value"] > 0].sort_values("value", ascending=False).head(5)
        if len(pos):
            L += ["", "⭐ *Pozitif değerli*"] + [_line(r) for r in pos.itertuples()]
    b, _ = performance_tables(1)
    if not b.empty:
        tot, hit = int(b["n"].sum()), float((b["n"] * b["hit"]).sum())
        L += ["", f"📊 Dün: {tot} tahminden {hit:.0f} tuttu (%{100 * hit / tot:.0f})"]
    url = load_config().get("site_url")
    L += ["", f"Tüm analiz: {url}" if url else f"Tam rapor: reports/{run_date}.html", "Olasılık garanti değildir; sorumlu oyna."]
    return "\n".join(L)


def send_whatsapp(text: str) -> bool:
    phone, key = env("WHATSAPP_PHONE"), env("CALLMEBOT_APIKEY")
    if not phone or not key or not _cfg()["enabled"]:
        log.info("WhatsApp ayarlı değil (.env: WHATSAPP_PHONE, CALLMEBOT_APIKEY) — atlandı")
        return False
    parts, cur = [], ""
    for line in text.split("\n"):  # satır bölmeden parçala
        if len(cur) + len(line) + 1 > CHUNK:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    parts.append(cur)
    ok = True
    for i, p in enumerate(parts):
        for attempt in range(3):
            try:
                r = requests.get(URL, params={"phone": phone, "text": p.strip(), "apikey": key}, timeout=30)
                if r.status_code in (200, 201) and "error" not in r.text.lower()[:500]:
                    break
                log.warning("CallMeBot yanıtı (%s): %s", r.status_code, r.text[:200])
            except Exception as e:
                log.warning("WhatsApp gönderim hatası: %s", e)
            time.sleep(10)
        else:
            ok = False
        if i < len(parts) - 1:
            time.sleep(4)  # ücretsiz servis: mesajlar arası bekleme
    (log.info if ok else log.error)("WhatsApp %s (%d parça)", "gönderildi" if ok else "GÖNDERİLEMEDİ", len(parts))
    return ok


def _today_picks(day: str) -> tuple[pd.DataFrame, int]:
    from src.db import engine
    df = pd.read_sql("SELECT p.*, f.time FROM predictions p JOIN fixtures f ON f.fixture_id=p.fixture_id "
                     "WHERE p.run_date=:d AND p.is_pick=1", engine(), params={"d": day})
    return df, df["fixture_id"].nunique() if not df.empty else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="kısa test mesajı gönder")
    ap.add_argument("--dry-run", action="store_true", help="bugünün mesajını yalnız ekrana yaz")
    ap.add_argument("--date", default=pd.Timestamp.today().strftime("%Y-%m-%d"))
    a = ap.parse_args()
    if a.test:
        print("Gönderildi" if send_whatsapp("✅ Futbol ajanı WhatsApp testi başarılı.") else "Gönderilemedi (logs/agent.log)")
    else:
        msg = build_message(*_today_picks(a.date)[:1], a.date, _today_picks(a.date)[1])
        print(msg) if a.dry_run else send_whatsapp(msg)
