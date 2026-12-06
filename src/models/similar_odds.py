"""Benzer oran geçmişi.

Aynı bahis seçeneğinde, marjsız (adil) açılış oranı ±window aralığında olan geçmiş maçların
gerçekleşme oranı. Örneklem küçükse pencere genişletilir ve sonuç piyasa olasılığına doğru
Bayesçi büzme ile çekilir: p = (isabet + m·p_piyasa) / (n + m).
Aynı ligde yeterli örnek (>= min_sample) varsa yalnızca o lig, yoksa tüm ligler kullanılır.
"""
from __future__ import annotations

import bisect
from collections import defaultdict

SHRINK_M = 50


class SimilarOddsIndex:
    def __init__(self, window: float = 0.03, min_sample: int = 200):
        self.window = window
        self.min_sample = min_sample
        # (market, outcome) -> sıralı oran listesi; ayrıca tutanlar listesi
        self.all = defaultdict(list)
        self.hit = defaultdict(list)
        self.lg_all = defaultdict(list)
        self.lg_hit = defaultdict(list)

    def add(self, league: str, market: str, outcome: str, fair_odds: float, won: bool):
        if not fair_odds or fair_odds <= 1.0:
            return
        k = (market, outcome)
        lk = (league, market, outcome)
        bisect.insort(self.all[k], fair_odds)
        bisect.insort(self.lg_all[lk], fair_odds)
        if won:
            bisect.insort(self.hit[k], fair_odds)
            bisect.insort(self.lg_hit[lk], fair_odds)

    @staticmethod
    def _count(arr, lo, hi):
        return bisect.bisect_right(arr, hi) - bisect.bisect_left(arr, lo)

    def query(self, league: str, market: str, outcome: str, fair_odds: float) -> tuple[float | None, int, float | None]:
        """(büzülmüş olasılık, örneklem n, ham isabet oranı)"""
        if not fair_odds or fair_odds <= 1.0:
            return None, 0, None
        prior = 1.0 / fair_odds
        k, lk = (market, outcome), (league, market, outcome)
        w = self.window
        for _ in range(5):  # örneklem yetersizse pencereyi 2 katına çıkar (en fazla ±0.48)
            lo, hi = fair_odds - w, fair_odds + w
            n_lg = self._count(self.lg_all[lk], lo, hi)
            if n_lg >= self.min_sample:
                n, h = n_lg, self._count(self.lg_hit[lk], lo, hi)
                break
            n = self._count(self.all[k], lo, hi)
            if n >= self.min_sample:
                h = self._count(self.hit[k], lo, hi)
                break
            w *= 2
        else:
            h = self._count(self.hit[k], lo, hi)
        if n == 0:
            return prior, 0, None
        raw = h / n
        return (h + SHRINK_M * prior) / (n + SHRINK_M), n, raw
