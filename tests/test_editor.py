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
