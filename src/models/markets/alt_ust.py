"""Toplam gol Alt/Üst (1.5 / 2.5 / 3.5). Yeni çizgi eklemek için _make(çizgi, kod, mtid) yeterli."""
import numpy as np

from src.models.markets.base import Market, register


class AltUst(Market):
    line: float = 2.5
    nesine_outcomes = {1: "Alt", 2: "Üst"}

    def outcomes(self):
        return ["Alt", "Üst"]

    def prob_from_score_matrix(self, matrix):
        n = matrix.shape[0]
        tot = np.add.outer(np.arange(n), np.arange(n))
        alt = float(matrix[tot < self.line].sum())
        return {"Alt": alt, "Üst": 1.0 - alt}

    def settle(self, result):
        t = result[0] + result[1]
        return {"Alt": t < self.line, "Üst": t > self.line}


def _make(line: float, code: str, mtid: int):
    cls = type(f"AltUst{code}", (AltUst,), {"code": code, "line": line, "name": f"{line} Gol",
                                             "nesine_mtid": mtid})
    return register(cls)


_make(1.5, "O15", 11)
_make(2.5, "O25", 12)
_make(3.5, "O35", 13)
