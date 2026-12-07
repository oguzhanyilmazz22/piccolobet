"""Takım adı eşleştirme: farklı kaynaklardaki adları football-data (xgabora) adlarına çevirir."""
from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path

import yaml

from src.config import DATA

ALIAS_FILE = DATA / "team_aliases.yaml"

_STOP = {"fc", "cf", "afc", "sc", "sk", "jk", "fk", "as", "ac", "ss", "us", "cd", "ud", "sd", "rc",
         "rcd", "ca", "club", "de", "the", "calcio", "sv", "vfb", "vfl", "tsg", "bv", "fsv", "1",
         "1.", "sl", "osc", "ogc", "stade", "real", "a.s.", "a.ş.", "spor", "kulubu", "hotspur",
         "albion", "and", "city", "united", "town", "county", "rovers", "wanderers", "athletic", "utd"}
# "city/united/real" gibi kelimeler kaldırılınca çakışma olmaması için önce tam ad denenir.

BUILTIN = {
    # Türkçe / Nesine / openfootball -> football-data adları
    "man united": "Man United", "manchester united": "Man United", "manchester utd": "Man United",
    "man utd": "Man United", "man city": "Man City", "manchester city": "Man City",
    "nottingham forest": "Nott'm Forest", "nottingham": "Nott'm Forest", "nott forest": "Nott'm Forest",
    "wolverhampton": "Wolves", "wolverhampton wanderers": "Wolves", "sheffield united": "Sheffield United",
    "sheffield utd": "Sheffield United", "sheffield wednesday": "Sheffield Weds", "sheff wed": "Sheffield Weds",
    "queens park rangers": "QPR", "west bromwich": "West Brom", "west bromwich albion": "West Brom",
    "brighton & hove albion": "Brighton", "brighton and hove albion": "Brighton",
    "tottenham": "Tottenham", "newcastle": "Newcastle", "leicester": "Leicester",
    "preston north end": "Preston", "oxford united": "Oxford", "ath bilbao": "Ath Bilbao",
    "athletic bilbao": "Ath Bilbao", "athletic club": "Ath Bilbao", "atl madrid": "Ath Madrid",
    "atletico madrid": "Ath Madrid", "atlético madrid": "Ath Madrid", "club atlético de madrid": "Ath Madrid",
    "real betis": "Betis", "real sociedad": "Sociedad", "celta vigo": "Celta", "rc celta": "Celta",
    "rayo vallecano": "Vallecano", "deportivo alaves": "Alaves", "deportivo alavés": "Alaves",
    "espanyol": "Espanol", "rcd espanyol": "Espanol", "real oviedo": "Oviedo", "real madrid": "Real Madrid",
    "inter": "Inter", "internazionale": "Inter", "inter milan": "Inter", "ac milan": "Milan",
    "as roma": "Roma", "hellas verona": "Verona", "bayern munich": "Bayern Munich",
    "bayern münchen": "Bayern Munich", "bayern munih": "Bayern Munich", "fc bayern münchen": "Bayern Munich",
    "borussia dortmund": "Dortmund", "b. dortmund": "Dortmund", "dortmund": "Dortmund",
    "borussia mönchengladbach": "M'gladbach", "b. mönchengladbach": "M'gladbach", "m.gladbach": "M'gladbach",
    "mönchengladbach": "M'gladbach", "monchengladbach": "M'gladbach", "bayer leverkusen": "Leverkusen",
    "eintracht frankfurt": "Ein Frankfurt", "e. frankfurt": "Ein Frankfurt", "fc köln": "FC Koln",
    "1. fc köln": "FC Koln", "koln": "FC Koln", "köln": "FC Koln", "fsv mainz 05": "Mainz", "mainz 05": "Mainz",
    "rb leipzig": "RB Leipzig", "union berlin": "Union Berlin", "1. fc union berlin": "Union Berlin",
    "werder bremen": "Werder Bremen", "vfl wolfsburg": "Wolfsburg", "tsg hoffenheim": "Hoffenheim",
    "1899 hoffenheim": "Hoffenheim", "st. pauli": "St Pauli", "fc st. pauli": "St Pauli", "hamburger sv": "Hamburg",
    "1. fc heidenheim": "Heidenheim", "fc augsburg": "Augsburg", "sc freiburg": "Freiburg", "vfb stuttgart": "Stuttgart",
    "paris saint-germain": "Paris SG", "paris sg": "Paris SG", "psg": "Paris SG", "olympique marseille": "Marseille",
    "olympique de marseille": "Marseille", "olympique lyon": "Lyon", "olympique lyonnais": "Lyon",
    "as monaco": "Monaco", "stade rennais": "Rennes", "stade brestois": "Brest", "rc lens": "Lens",
    "ogc nice": "Nice", "losc lille": "Lille", "rc strasbourg": "Strasbourg", "paris fc": "Paris FC",
    "saint-etienne": "St Etienne", "saint-étienne": "St Etienne", "as saint-étienne": "St Etienne",
    "psv eindhoven": "PSV Eindhoven", "psv": "PSV Eindhoven", "ajax": "Ajax", "afc ajax": "Ajax",
    "feyenoord": "Feyenoord", "az alkmaar": "AZ Alkmaar", "az": "AZ Alkmaar", "fc twente": "Twente",
    "fc utrecht": "Utrecht", "nec nijmegen": "Nijmegen", "nec": "Nijmegen", "go ahead eagles": "Go Ahead Eagles",
    "sparta rotterdam": "Sparta Rotterdam", "fortuna sittard": "For Sittard", "sc heerenveen": "Heerenveen",
    "fc groningen": "Groningen", "pec zwolle": "Zwolle", "heracles almelo": "Heracles", "nac breda": "NAC Breda",
    "willem ii": "Willem II", "fc volendam": "Volendam", "excelsior": "Excelsior", "telstar": "Telstar",
    "sporting cp": "Sp Lisbon", "sporting lisbon": "Sp Lisbon", "sporting": "Sp Lisbon", "fc porto": "Porto",
    "sl benfica": "Benfica", "sc braga": "Sp Braga", "braga": "Sp Braga", "vitoria guimaraes": "Guimaraes",
    "vitória guimarães": "Guimaraes", "v. guimaraes": "Guimaraes", "gil vicente": "Gil Vicente",
    "fc famalicao": "Famalicao", "famalicão": "Famalicao", "estoril praia": "Estoril", "casa pia": "Casa Pia",
    "rio ave": "Rio Ave", "cd nacional": "Nacional", "moreirense": "Moreirense", "santa clara": "Santa Clara",
    "fc arouca": "Arouca", "estrela amadora": "Estrela", "avs": "AVS", "afs": "AVS", "cd tondela": "Tondela",
    # Süper Lig
    "bayer 04 leverkusen": "Leverkusen", "preston north end": "Preston", "queens park rangers": "QPR",
    "feyenoord rotterdam": "Feyenoord", "sc cambuur leeuwarden": "Cambuur", "cambuur": "Cambuur",
    "willem ii tilburg": "Willem II", "celta de vigo": "Celta", "deportivo la coruna": "La Coruna",
    "deportivo": "La Coruna", "deportivo a coruna": "La Coruna", "vitoria de guimaraes": "Guimaraes", "vitoria sc": "Guimaraes", "espanyol de barcelona": "Espanol", "rayo vallecano de madrid": "Vallecano",
    "real betis balompie": "Betis", "real sociedad de futbol": "Sociedad", "paris saint germain": "Paris SG",
    "racing club de lens": "Lens", "stade brestois 29": "Brest", "stade brestois": "Brest", "stade rennais": "Rennes",
    "stade rennais fc 1901": "Rennes", "estrela da amadora": "Estrela", "gd estoril praia": "Estoril",
    "sport lisboa e benfica": "Benfica", "sporting clube de braga": "Sp Braga", "sporting clube de portugal": "Sp Lisbon",
    "como 1907": "Como", "como": "Como", "internazionale milano": "Inter", "genoa": "Genoa", "parma calcio 1913": "Parma",
    "parma": "Parma",
    # ek ligler (Wikipedia / Nesine -> football-data)
    "s wednesday": "Sheffield Weds", "sheffield w": "Sheffield Weds", "s united": "Sheffield United",
    "oh leuven": "Oud-Heverlee Leuven", "oud heverlee leuven": "Oud-Heverlee Leuven", "union sg": "St. Gilloise",
    "union saint gilloise": "St. Gilloise", "royale union saint gilloise": "St. Gilloise", "ofi": "OFI Crete",
    "ofi crete": "OFI Crete", "volos": "Volos NFC", "aek athens": "AEK", "aek atina": "AEK",
    "olympiacos": "Olympiakos", "olympiakos": "Olympiakos", "panathinaikos": "Panathinaikos",
    "inverness caledonian thistle": "Inverness C", "inverness ct": "Inverness C", "airdrieonians": "Airdrie Utd",
    "queen of the south": "Queen of Sth", "raith rovers": "Raith Rvs", "bristol rovers": "Bristol Rvs",
    "peterborough united": "Peterboro", "peterborough": "Peterboro", "mk dons": "Milton Keynes Dons",
    "milton keynes dons": "Milton Keynes Dons", "greuther furth": "Greuther Furth", "spvgg greuther furth": "Greuther Furth",
    "hertha bsc": "Hertha", "hertha berlin": "Hertha", "1 fc nurnberg": "Nurnberg", "nurnberg": "Nurnberg",
    "1 fc kaiserslautern": "Kaiserslautern", "karlsruher sc": "Karlsruhe", "fc magdeburg": "Magdeburg",
    "vfl osnabruck": "Osnabruck", "hannover 96": "Hannover", "sv darmstadt 98": "Darmstadt", "vfl bochum": "Bochum",
    "sint truiden": "St Truiden", "sint truidense": "St Truiden", "standard liege": "Standard",
    "royal antwerp": "Antwerp", "krc genk": "Genk", "kaa gent": "Gent", "kv mechelen": "Mechelen",
    "sporting charleroi": "Charleroi", "kv kortrijk": "Kortrijk", "raal la louviere": "RAAL La Louviere",
    "galatasaray": "Galatasaray", "fenerbahçe": "Fenerbahce", "fenerbahce": "Fenerbahce",
    "beşiktaş": "Besiktas", "besiktas": "Besiktas", "trabzonspor": "Trabzonspor",
    "başakşehir": "Buyuksehyr", "basaksehir": "Buyuksehyr", "istanbul başakşehir": "Buyuksehyr",
    "rams başakşehir": "Buyuksehyr", "kasımpaşa": "Kasimpasa", "kasimpasa": "Kasimpasa",
    "göztepe": "Goztep", "goztepe": "Goztep", "samsunspor": "Samsunspor", "eyüpspor": "Eyupspor",
    "eyupspor": "Eyupspor", "konyaspor": "Konyaspor", "kayserispor": "Kayserispor", "alanyaspor": "Alanyaspor",
    "antalyaspor": "Antalyaspor", "gaziantep": "Gaziantep", "gaziantep fk": "Gaziantep", "rizespor": "Rizespor",
    "çaykur rizespor": "Rizespor", "kocaelispor": "Kocaelispor", "gençlerbirliği": "Genclerbirligi",
    "genclerbirligi": "Genclerbirligi", "karagümrük": "Karagumruk", "fatih karagümrük": "Karagumruk",
    "erzurumspor": "Erzurum BB", "erzurum": "Erzurum BB", "amedspor": "Amedspor", "amed sfk": "Amedspor", "amed": "Amedspor", "çorum": "Corum",
    "çorum fk": "Corum", "corum": "Corum", "sivasspor": "Sivasspor", "hatayspor": "Hatayspor",
    "bodrum fk": "Bodrumspor", "bodrumspor": "Bodrumspor", "adana demirspor": "Ad. Demirspor",
    # UEFA (openfootball / Wikipedia / Nesine -> ClubElo)
    "malmo ff": "Malmoe", "malmo": "Malmoe", "bor monchengladbach": "M'gladbach", "lokomotiv moskva": "Lokomotiv",
    "bk hacken": "Haecken", "hacken": "Haecken", "kuopion ps": "Kuopio", "kups": "Kuopio", "brondby if": "Brondby",
    "brondby": "Brondby", "lazio roma": "Lazio", "wisla krakow": "Wisla", "djurgardens if": "Djurgarden",
    "djurgarden": "Djurgarden", "tromso il": "Tromso", "heart of midlothian": "Hearts", "vaasan ps": "Vaasa",
    "as monaco": "Monaco", "fc kobenhavn": "FC Kobenhavn", "fc copenhagen": "FC Kobenhavn", "kopenhag": "FC Kobenhavn",
    "copenhagen": "FC Kobenhavn", "agf": "Aarhus", "agf aarhus": "Aarhus", "mjallby aif": "Mjaellby", "mjallby": "Mjaellby",
    "bayern munih": "Bayern Munich", "fc bayern munchen": "Bayern Munich", "real madrid cf": "Real Madrid",
}


def norm(name: str) -> str:
    s = name.lower().strip()
    s = s.replace("ı", "i").replace("İ", "i")
    for a, b in (("ø", "o"), ("æ", "ae"), ("ß", "ss"), ("ł", "l"), ("đ", "d"), ("þ", "th")):
        s = s.replace(a, b)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _core(name: str) -> str:
    toks = [t for t in norm(name).split() if t not in _STOP]
    return " ".join(toks) or norm(name)


_AFFIX = {"fc", "cfc", "cf", "afc", "sc", "sk", "fk", "jk", "ac", "as", "cd", "rc", "rcd", "ud", "sd", "ss", "us", "1", "a s"}


def _strip_affix(n: str) -> str:
    toks = n.split()
    while toks and (toks[-1] in _AFFIX or toks[-1].isdigit()):
        toks.pop()
    while toks and (toks[0] in _AFFIX or toks[0].isdigit()):
        toks.pop(0)
    return " ".join(toks) or n


def load_aliases() -> dict:
    al = {norm(k): v for k, v in BUILTIN.items()}
    if ALIAS_FILE.exists():
        user = yaml.safe_load(ALIAS_FILE.read_text(encoding="utf-8")) or {}
        al.update({norm(k): v for k, v in user.items()})
    return al


class TeamMatcher:
    """Bir ligdeki bilinen takım adlarına (kanonik) en iyi eşleşmeyi bulur."""

    def __init__(self, known_by_league: dict[str, list[str]]):
        self.known = {lg: sorted(set(v)) for lg, v in known_by_league.items()}
        self.aliases = load_aliases()
        self.unmatched: set[tuple[str, str]] = set()

    def match(self, league: str, name: str, cutoff: float = 0.72, add_new: bool = False,
              strict: bool = False) -> str | None:
        """Kanonik adı döndürür. add_new=True ise eşleşmeyen takım (ör. ligе yeni çıkan) kendi
        adıyla bilinenler listesine eklenir ve döndürülür. strict=True: yalnız birebir / takma ad /
        çekirdek ad eşleşmesi (benzerlik tahmini yok) — aynı ülkeden birden çok lig varken kullanılır."""
        cands = self.known.setdefault(league, [])
        n = norm(name)
        n2 = _strip_affix(n)
        for c in cands:
            if norm(c) in (n, n2):
                return c
        for key in (n, n2):
            if key in self.aliases and (self.aliases[key] in cands or (not cands and not strict)):
                return self.aliases[key]
        core = _core(name)
        core_map = {}
        for c in cands:
            core_map.setdefault(_core(c), c)
        if core in core_map:
            return core_map[core]
        if strict:
            return None
        # Kısa ad uzun adın içinde: "Bielefeld" ⊂ "Arminia Bielefeld", "Inverness C" ⊂ "Inverness Caledonian ..."
        toks = core.split()
        sub = [c for cc, c in core_map.items()
               if cc and all(any(t == x or (len(x) >= 1 and t.startswith(x)) for t in toks) for x in cc.split())
               and any(t == x for t in toks for x in cc.split() if len(x) > 2)]
        if len(set(sub)) == 1:
            return sub[0]
        best = difflib.get_close_matches(core, list(core_map), n=1, cutoff=cutoff)
        if best:
            return core_map[best[0]]
        best = difflib.get_close_matches(n, [norm(c) for c in cands], n=1, cutoff=cutoff)
        if best:
            return next(c for c in cands if norm(c) == best[0])
        for key in (n, n2):  # takma ad hedefi henüz listede yoksa yine de kullan
            if key in self.aliases:
                return self.aliases[key]
        if add_new:
            cands.append(name)
            return name
        self.unmatched.add((league, name))
        return None
