from src.fetch.editor import _split_teams, normalize_selection


def test_normalize_selection():
    assert normalize_selection("MS", "0") == "X" and normalize_selection("MS", "2") == "2"
    assert normalize_selection("CS", "1-0") == "1X" and normalize_selection("CS", "X2") == "X2"
    assert normalize_selection("KG", "KG Var") == "Var" and normalize_selection("KG", "yok") == "Yok"
    assert normalize_selection("O25", "üst") == "Üst" and normalize_selection("O35", "Alt") == "Alt"
    assert normalize_selection("KORNER", "Üst 9,5") == "Üst 9.5" and normalize_selection("KORNER", "alt 10") == "Alt 10.5"
    assert normalize_selection("IYMS", "1/0") == "1/X" and normalize_selection("IYMS", "2-1") == "2/1"


def test_split_teams():
    assert _split_teams("Galatasaray - Fenerbahçe") == ("Galatasaray", "Fenerbahçe")
    assert _split_teams("Real Madrid vs Barcelona") == ("Real Madrid", "Barcelona")


def test_infer_line():
    from src.fetch.editor import infer_line
    assert infer_line("Galatasaray - Fenerbahçe : KG Var") == ("Galatasaray - Fenerbahçe", "KG", "Var", "")
    assert infer_line("Arsenal - Real Madrid : 1 // evinde güçlü") == ("Arsenal - Real Madrid", "MS", "1", "evinde güçlü")
    assert infer_line("Barcelona - Man City : 2.5 Üst")[1:3] == ("O25", "Üst")
    assert infer_line("Liverpool - Porto : 1X")[1:3] == ("CS", "1X")
    assert infer_line("Napoli - Brugge : Korner Üst 9.5")[1:3] == ("KORNER", "Üst 9.5")
    assert infer_line("Bayern - Dortmund : İY/MS 1/0")[1:3] == ("IYMS", "1/X")
    assert infer_line("Bayern - Dortmund : 2/1")[1:3] == ("IYMS", "2/1")
    assert infer_line("Roma - Sporting : 0")[1:3] == ("MS", "X")
    assert infer_line("saçma satır") is None


def test_infer_line_kombine_ve_serbest_cizgi():
    from src.fetch.editor import infer_line, _legs_from_outcome, leg_hit
    # editörün gerçek girişleri (08.12.2026)
    assert infer_line("Roma-Sporting Lisbon :KG var")[1:3] == ("KG", "Var")
    assert infer_line("Barcelona-M.City:KG VAR 2.5 ÜST")[1:3] == ("KOMBI", "KG Var + 2.5 Üst")
    assert infer_line("Napoli-Club Brugge: 4.5 Alt ")[:3] == ("Napoli-Club Brugge", "GOL", "Alt 4.5")
    assert infer_line("Bayern Münih- Slavia Prag:1 ve 2.5 üst ")[1:3] == ("KOMBI", "MS 1 + 2.5 Üst")
    assert infer_line("Aek-Galatasaray: 2.5 üst ")[1:3] == ("O25", "Üst")
    assert infer_line("A - B : X2 & KG Yok")[1:3] == ("KOMBI", "ÇŞ X2 + KG Yok")
    assert infer_line("A - B : 1 2.5 üst saçma") is None
    legs = _legs_from_outcome("KOMBI", "MS 1 + 2.5 Üst")
    assert legs == [("MS", "1"), ("GOL", "Üst 2.5")]
    assert all(leg_hit(l, 3, 0) for l in legs) and not all(leg_hit(l, 2, 0) for l in legs)
    assert leg_hit(("GOL", "Alt 4.5"), 2, 2) and not leg_hit(("GOL", "Alt 4.5"), 3, 2)


def test_dis_mac_oran_olasilik_ve_sonuc():
    from src.fetch.editor import odds_and_prob, settle_score
    odds = {"MS": {"1": 1.80, "X": 3.60, "2": 4.50}, "O25": {"Üst": 1.70, "Alt": 2.10},
            "KG": {"Var": 1.75, "Yok": 2.00}, "GOL": {"Alt 4.5": 1.14, "Üst 4.5": 3.07}}
    o, p = odds_and_prob(odds, "KG", "Var")
    assert o == 1.75 and abs(p - (1 / 1.75) / (1 / 1.75 + 1 / 2.0)) < 1e-9
    o, p = odds_and_prob(odds, "GOL", "Alt 4.5")
    assert o == 1.14 and 0.72 < p < 0.74
    o, p = odds_and_prob(odds, "CS", "1X")
    assert o is None and 0.7 < p < 0.8
    o, p = odds_and_prob(odds, "KOMBI", "MS 1 + 2.5 Üst")
    assert o is None and 0.2 < p < 0.5
    assert settle_score("MS", "1", 2, 1) == 1 and settle_score("O25", "Üst", 1, 1) == 0
    assert settle_score("KOMBI", "KG Var + 2.5 Üst", 2, 1) == 1
    assert settle_score("IYMS", "X/1", 2, 1, 0, 0) == 1 and settle_score("IYMS", "X/1", 2, 1) is None
    assert settle_score("KORNER", "Üst 9.5", 2, 1) is None


def test_nesine_result(monkeypatch):
    from src.fetch import editor
    class R:
        def raise_for_status(self): pass
        def json(self):
            return {"d": [{"C": 123, "ST": "MS", "ES": [{"T": 1, "H": 3, "A": 1}, {"T": 2, "H": 1, "A": 1}]},
                          {"C": 456, "ST": "2Y", "ES": [{"T": 1, "H": 0, "A": 0}]}]}
    monkeypatch.setattr(editor.requests, "get", lambda *a, **k: R())
    editor._RESULTS.clear()
    assert editor.nesine_result("123", "2026-12-07") == (3, 1, 1, 1)
    assert editor.nesine_result("456", "2026-12-07") is None   # bitmedi
    editor._RESULTS.clear()
