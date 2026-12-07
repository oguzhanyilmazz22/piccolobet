"""Güncel sezon sonuçları — Wikipedia sezon sayfalarındaki sonuç matrisi (CC BY-SA).

Matris `match_EVS_DEP = 2–1` biçimindedir ve tarih içermez; tarihler fikstür kaynağından
(openfootball / TFF) eşleştirilir. Bulunamazsa sayfanın `update=` tarihi kullanılır.
"""
from __future__ import annotations

import re
from datetime import datetime

import requests

from src.config import RAW, get_logger

log = get_logger("results_wiki")
API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "futbol-ajan/1.0 (personal non-commercial football stats; ~100 requests/day, cached) python-requests"}

PAGES = {
    "Premier League": "{y}–{y2} Premier League",
    "Championship": "{y}–{y2} EFL Championship",
    "La Liga": "{y}–{y2} La Liga",
    "Serie A": "{y}–{y2} Serie A",
    "Bundesliga": "{y}–{y2} Bundesliga",
    "Ligue 1": "{y}–{y2} Ligue 1",
    "Eredivisie": "{y}–{y2} Eredivisie",
    "Primeira Liga": "{y}–{y2} Primeira Liga",
    "Süper Lig": "{y}–{y2} Süper Lig",
    "League One": "{y}–{y2} EFL League One",
    "League Two": "{y}–{y2} EFL League Two",
    "La Liga 2": "{y}–{y2} Segunda División",
    "Serie B": "{y}–{y2} Serie B",
    "2. Bundesliga": "{y}–{y2} 2. Bundesliga",
    "Ligue 2": "{y}–{y2} Ligue 2",
    "Belçika Pro Lig": "{y}–{y2} Belgian Pro League",
    "Yunanistan Süper Lig": "{y}–{y2} Super League Greece",
    "İskoçya Premiership": "{y}–{y2} Scottish Premiership",
    "İskoçya Championship": "{y}–{y2} Scottish Championship",
    "İskoçya League One": "{y}–{y2} Scottish League One",
    "İskoçya League Two": "{y}–{y2} Scottish League Two",
}


def page_for(league: str) -> str | None:
    """Normal lig veya veri toplanan lig için Wikipedia sayfa şablonu."""
    if league in PAGES:
        return PAGES[league]
    from src.leagues import COLLECT_LEAGUES
    return COLLECT_LEAGUES.get(league, {}).get("wiki")

SCORE = re.compile(r"(\d+)\s*[–\-]\s*(\d+)")


_last_call = [0.0]


def _wikitext(title: str, max_age_hours: float = 6) -> str:
    """Sayfa wikitext'i; 6 saatlik önbellek + istekler arası bekleme (Wikimedia kuralları)."""
    import hashlib
    import json
    import time
    cache = RAW / "wiki" / (hashlib.md5(title.encode()).hexdigest() + ".json")
    cache.parent.mkdir(parents=True, exist_ok=True)
    if cache.exists() and time.time() - cache.stat().st_mtime < max_age_hours * 3600:
        return json.loads(cache.read_text())["w"]
    for attempt in range(3):
        wait = 3.0 - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        try:
            r = requests.get(API, params=dict(action="query", prop="revisions", rvprop="content", rvslots="main",
                                              titles=title, format="json", formatversion=2, redirects=1,
                                              maxlag=5), headers=UA, timeout=30)
            if r.status_code == 429 or "too many requests" in r.text[:200].lower():
                time.sleep(20 * (attempt + 1))
                continue
            pages = r.json().get("query", {}).get("pages", [])
            w = pages[0]["revisions"][0]["slots"]["main"]["content"] if pages and "revisions" in pages[0] else ""
            cache.write_text(json.dumps({"w": w}))
            return w
        except Exception as e:
            log.warning("Wikipedia okunamadı %s: %s", title, e)
    if cache.exists():
        return json.loads(cache.read_text())["w"]
    return ""


def _clean_name(v: str) -> str:
    v = re.sub(r"<ref[^>]*>.*?</ref>|<[^>]+/>", "", v)
    m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", v)
    if m:
        return (m.group(2) or m.group(1)).strip()
    return re.sub(r"\{\{[^}]*\}\}", "", v).strip()


def parse_matrix(w: str) -> tuple[list[tuple[str, str, int, int]], str | None]:
    names = {}
    for m in re.finditer(r"\|\s*name_([^\W_]+)\s*=\s*([^\n]*?)(?=\n|\|\s*\w+_|\s*$)", w):
        names.setdefault(m.group(1), _clean_name(m.group(2)))
    out = []
    for part in re.split(r"\|\s*match_", w)[1:]:
        m = re.match(r"([^\W_]+)_([^\W_]+)\s*=([^\n]*)", part)
        if not m:
            continue
        h, a, val = m.groups()
        val = re.split(r"\|\s*(?:match|name|update|result|col|text|note)_?", val)[0] if "[[" not in val else val
        val = re.sub(r"<ref.*?(</ref>|/>)", "", val)
        scores = SCORE.findall(val)
        if not scores or h not in names or a not in names:
            continue
        g1, g2 = scores[-1]
        out.append((names[h], names[a], int(g1), int(g2)))
    up = re.search(r"\|\s*update\s*=\s*([^\n|]+)", w)
    upd = None
    if up:
        for fmt in ("%d %B %Y", "%B %d, %Y"):
            try:
                upd = datetime.strptime(up.group(1).strip(), fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                pass
    return out, upd


def fetch_league(league: str, season_start: int) -> tuple[list[tuple[str, str, int, int]], str | None]:
    tpl = page_for(league)
    if not tpl:
        return [], None
    title = tpl.format(y=season_start, y2=f"{(season_start + 1) % 100:02d}")
    w = _wikitext(title)
    res, upd = parse_matrix(w)
    if not res:  # sonuçlar ayrı bir şablonda olabilir
        for t in dict.fromkeys(re.findall(r"\{\{\s*([^{}|\n]*?(?:results|table)[^{}|\n]*?)\s*[|}]", w)):
            for cand in (f"Template:{t}", t):
                r2, u2 = parse_matrix(_wikitext(cand))
                if r2:
                    res, upd = r2, u2 or upd
                    break
            if res:
                break
    log.info("Wikipedia %s: %d sonuç (güncelleme %s)", league, len(res), upd)
    return res, upd


def postponed(league: str, season_start: int) -> list[tuple[str, str]]:
    """Wikipedia matrisinde tarihi üstü çizili (<s>...</s>) maçlar = ertelendi."""
    tpl = page_for(league)
    if not tpl:
        return []
    title = tpl.format(y=season_start, y2=f"{(season_start + 1) % 100:02d}")
    texts = [_wikitext(title)]
    for t in dict.fromkeys(re.findall(r"\{\{\s*([^{}|\n]*?(?:results|table)[^{}|\n]*?)\s*[|}]", texts[0])):
        texts.append(_wikitext(f"Template:{t}"))
    out = []
    for w in texts:
        names = {}
        for m in re.finditer(r"\|\s*name_([^\W_]+)\s*=\s*([^\n]*?)(?=\n|\|\s*\w+_|\s*$)", w):
            names.setdefault(m.group(1), _clean_name(m.group(2)))
        for m in re.finditer(r"\|\s*match_([^\W_]+)_([^\W_]+)\s*=([^\n]*)", w):
            h, a, val = m.groups()
            if "<s>" in val and h in names and a in names:
                out.append((names[h], names[a]))
    return out
