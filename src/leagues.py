"""Lig eşleme tablosu: config'teki lig adı -> veri kaynaklarındaki kodlar."""

LEAGUES = {
    "Süper Lig":      {"fd": "T1",  "api_football": 203, "odds_api": "soccer_turkey_super_league", "country": "Turkey"},
    "Premier League": {"fd": "E0",  "api_football": 39,  "odds_api": "soccer_epl", "country": "England"},
    "Championship":   {"fd": "E1",  "api_football": 40,  "odds_api": "soccer_efl_champ", "country": "England"},
    "La Liga":        {"fd": "SP1", "api_football": 140, "odds_api": "soccer_spain_la_liga", "country": "Spain"},
    "Serie A":        {"fd": "I1",  "api_football": 135, "odds_api": "soccer_italy_serie_a", "country": "Italy"},
    "Bundesliga":     {"fd": "D1",  "api_football": 78,  "odds_api": "soccer_germany_bundesliga", "country": "Germany"},
    "Ligue 1":        {"fd": "F1",  "api_football": 61,  "odds_api": "soccer_france_ligue_one", "country": "France"},
    "Eredivisie":     {"fd": "N1",  "api_football": 88,  "odds_api": "soccer_netherlands_eredivisie", "country": "Netherlands"},
    "Primeira Liga":  {"fd": "P1",  "api_football": 94,  "odds_api": "soccer_portugal_primeira_liga", "country": "Portugal"},
    # --- tam verili ek ligler (oran + korner + ilk yarı geçmişi var) ---
    "League One":     {"fd": "E2",  "api_football": 41,  "odds_api": "soccer_england_league1", "country": "England"},
    "League Two":     {"fd": "E3",  "api_football": 42,  "odds_api": "soccer_england_league2", "country": "England"},
    "La Liga 2":      {"fd": "SP2", "api_football": 141, "odds_api": "soccer_spain_segunda_division", "country": "Spain"},
    "Serie B":        {"fd": "I2",  "api_football": 136, "odds_api": "soccer_italy_serie_b", "country": "Italy"},
    "2. Bundesliga":  {"fd": "D2",  "api_football": 79,  "odds_api": "soccer_germany_bundesliga2", "country": "Germany"},
    "Ligue 2":        {"fd": "F2",  "api_football": 62,  "odds_api": "soccer_france_ligue_two", "country": "France"},
    "Belçika Pro Lig": {"fd": "B1", "api_football": 144, "odds_api": "soccer_belgium_first_div", "country": "Belgium"},
    "Yunanistan Süper Lig": {"fd": "G1", "api_football": 197, "odds_api": "soccer_greece_super_league", "country": "Greece"},
    "İskoçya Premiership": {"fd": "SC0", "api_football": 179, "odds_api": "soccer_spl", "country": "Scotland"},
    "İskoçya Championship": {"fd": "SC1", "api_football": 180, "odds_api": "", "country": "Scotland"},
    "İskoçya League One": {"fd": "SC2", "api_football": 183, "odds_api": "", "country": "Scotland"},
    "İskoçya League Two": {"fd": "SC3", "api_football": 184, "odds_api": "", "country": "Scotland"},
}

# Geçmiş verisi olmayan ligler: TAHMİN YAPILMAZ, yalnız veri toplanır (bülten + oran + sonuç).
# Yeterli veri birikince (config: veri_toplama.min_mac) normal liglere alınabilir.
COLLECT_LEAGUES = {
    "TFF 1. Lig":      {"country": "TR", "nesine": ["türkiye 1. lig"], "wiki": "{y}–{y2} TFF 1. Lig"},
    "TFF 2. Lig":      {"country": "TR", "nesine": ["türkiye 2. lig"], "wiki": "{y}–{y2} TFF 2. Lig"},
    "Suudi Pro Lig":   {"country": "SA", "nesine": ["suudi arabistan pro lig", "suudi arabistan premier lig",
                                                    "suudi arabistan lig"], "wiki": "{y}–{y2} Saudi Pro League"},
}

FD_TO_LEAGUE = {v["fd"]: k for k, v in LEAGUES.items()}
AF_TO_LEAGUE = {v["api_football"]: k for k, v in LEAGUES.items()}
ODDSAPI_TO_LEAGUE = {v["odds_api"]: k for k, v in LEAGUES.items()}


def active_leagues(cfg: dict) -> list[str]:
    """Tahmin yapılan ligler: config'tekiler + veri toplanıp yeterli veriye ulaşan ligler (otomatik)."""
    out = list(cfg["leagues"])
    try:
        from src.fetch.collect import progress
        for lg, p in progress().items():
            if p["hazir"] >= p["hedef"] and lg not in out:
                out.append(lg)
    except Exception:
        pass
    return out
