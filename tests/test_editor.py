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
