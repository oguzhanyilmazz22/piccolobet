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
