from src.models.markets.base import Market, home_draw_away, register


@register
class MacSonucu(Market):
    code = "MS"
    name = "Maç Sonucu"
    nesine_mtid = 1
    nesine_outcomes = {1: "1", 2: "X", 3: "2"}

    def outcomes(self):
        return ["1", "X", "2"]

    def prob_from_score_matrix(self, matrix):
        h, d, a = home_draw_away(matrix)
        return {"1": h, "X": d, "2": a}

    def settle(self, result):
        g1, g2 = result
        return {"1": g1 > g2, "X": g1 == g2, "2": g1 < g2}
