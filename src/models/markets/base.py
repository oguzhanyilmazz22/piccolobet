"""Bahis türü (market) temel sınıfı ve kayıt defteri.

Yeni bahis türü eklemek için: bu klasöre Market'ten türeyen bir sınıf yaz, @register ile
işaretle ve config.yaml -> markets listesine kodunu ekle.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

REGISTRY: dict[str, "Market"] = {}


def register(cls):
    inst = cls()
    REGISTRY[inst.code] = inst
    return cls


class Market(ABC):
    code: str          # "MS", "KG", "O25" ...
    name: str          # Rapor için Türkçe ad
    # Nesine bülten kodu (MTID) ve sonuç sırası -> outcome eşlemesi (canlı oranlar için)
    nesine_mtid: int | None = None
    nesine_outcomes: dict[int, str] = {}

    @abstractmethod
    def outcomes(self) -> list[str]: ...

    @abstractmethod
    def prob_from_score_matrix(self, matrix: np.ndarray) -> dict[str, float]: ...

    @abstractmethod
    def settle(self, result: tuple[int, int]) -> dict[str, bool]: ...
    # result = (ev_gol, dep_gol) -> her seçenek için tuttu/tutmadı


def get_markets(codes: list[str]) -> list[Market]:
    # modülleri yükle ki @register çalışsın
    from src.models.markets import alt_ust, cifte_sans, kg, ms  # noqa: F401
    return [REGISTRY[c] for c in codes if c in REGISTRY]


def home_draw_away(m: np.ndarray) -> tuple[float, float, float]:
    return float(np.tril(m, -1).sum()), float(np.trace(m)), float(np.triu(m, 1).sum())
