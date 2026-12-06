from src.models.markets.base import Market, register


@register
class KarsilikliGol(Market):
    code = "KG"
    name = "Karşılıklı Gol"
    nesine_mtid = 38
    nesine_outcomes = {1: "Var", 2: "Yok"}

    def outcomes(self):
        return ["Var", "Yok"]

    def prob_from_score_matrix(self, matrix):
        yok = float(matrix[0, :].sum() + matrix[:, 0].sum() - matrix[0, 0])
        return {"Var": 1.0 - yok, "Yok": yok}

    def settle(self, result):
        g1, g2 = result
        var = g1 > 0 and g2 > 0
        return {"Var": var, "Yok": not var}
