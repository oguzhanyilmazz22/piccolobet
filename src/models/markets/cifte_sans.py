from src.models.markets.base import Market, home_draw_away, register


@register
class CifteSans(Market):
    code = "CS"
    name = "Çifte Şans"
    nesine_mtid = 3
    nesine_outcomes = {1: "1X", 2: "12", 3: "X2"}

    def outcomes(self):
        return ["1X", "12", "X2"]

    def prob_from_score_matrix(self, matrix):
        h, d, a = home_draw_away(matrix)
        return {"1X": h + d, "12": h + a, "X2": d + a}

    def settle(self, result):
        g1, g2 = result
        return {"1X": g1 >= g2, "12": g1 != g2, "X2": g1 <= g2}
