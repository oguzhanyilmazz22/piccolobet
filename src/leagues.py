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
}

FD_TO_LEAGUE = {v["fd"]: k for k, v in LEAGUES.items()}
AF_TO_LEAGUE = {v["api_football"]: k for k, v in LEAGUES.items()}
ODDSAPI_TO_LEAGUE = {v["odds_api"]: k for k, v in LEAGUES.items()}
