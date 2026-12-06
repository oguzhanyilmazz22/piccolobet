# Backtest Sonuçları — 06.12.2026

Dönem: 2023-08-04 → 2026-12-03 (walk-forward, geleceği görmeden) | Maç: 10.919

Model aylık yeniden eğitildi; Dixon-Coles haftalık, sadece o tarihten önceki maçlarla.

## Olasılık aralığına göre isabet (her maç × bahis türünde en olası seçenek)

| Model dedi | Tahmin sayısı | Ortalama tahmin | Gerçekleşen |
|---|---|---|---|
| <%50 | 5.256 | %42.6 | %42.7 |
| %50–60 | 20.351 | %54.7 | %54.4 |
| %60–70 | 12.211 | %64.8 | %64.8 |
| %70–80 | 16.946 | %74.6 | %74.5 |
| %80–90 | 8.736 | %83.8 | %83.7 |
| %90+ | 2.014 | %93.6 | %92.9 |

## Bahis türü bazında

| Bahis | Tahmin | Ortalama tahmin | Gerçekleşen | Brier (model) | Brier (yalnız oran) |
|---|---|---|---|---|---|
| Çifte Şans | 10.919 | %80.0 | %79.9 | 0.1917 | 0.1919 |
| Karşılıklı Gol | 10.919 | %55.7 | %55.4 | 0.2450 | 0.2452 |
| Maç Sonucu | 10.919 | %54.2 | %53.7 | 0.1917 | 0.1919 |
| 1.5 Gol | 10.919 | %76.8 | %77.5 | 0.1696 | 0.1696 |
| 2.5 Gol | 10.919 | %59.0 | %58.9 | 0.2385 | 0.2383 |
| 3.5 Gol | 10.919 | %69.2 | %68.8 | 0.2069 | 0.2068 |

## Bahis türü × olasılık aralığı

| Bahis | Aralık | n | Ort. tahmin | Gerçekleşen |
|---|---|---|---|---|
| Çifte Şans | %60–70 | 373 | %69.3 | %71.8 |
| Çifte Şans | %70–80 | 5665 | %74.2 | %74.2 |
| Çifte Şans | %80–90 | 3369 | %84.7 | %84.2 |
| Çifte Şans | %90+ | 1512 | %93.9 | %93.9 |
| Karşılıklı Gol | %50–60 | 9153 | %54.2 | %53.9 |
| Karşılıklı Gol | %60–70 | 1712 | %63.2 | %63.0 |
| Karşılıklı Gol | %70–80 | 32 | %72.5 | %62.5 |
| Maç Sonucu | <%50 | 5256 | %42.6 | %42.7 |
| Maç Sonucu | %50–60 | 2310 | %55.3 | %53.7 |
| Maç Sonucu | %60–70 | 1615 | %64.3 | %62.9 |
| Maç Sonucu | %70–80 | 1044 | %74.3 | %73.7 |
| Maç Sonucu | %80–90 | 589 | %84.0 | %84.9 |
| Maç Sonucu | %90+ | 105 | %92.8 | %86.7 |
| 1.5 Gol | %50–60 | 136 | %58.4 | %61.8 |
| 1.5 Gol | %60–70 | 1994 | %66.9 | %68.9 |
| 1.5 Gol | %70–80 | 4795 | %75.3 | %75.3 |
| 1.5 Gol | %80–90 | 3659 | %83.5 | %84.3 |
| 1.5 Gol | %90+ | 335 | %92.9 | %91.9 |
| 2.5 Gol | %50–60 | 7020 | %55.0 | %55.3 |
| 2.5 Gol | %60–70 | 3013 | %64.0 | %63.9 |
| 2.5 Gol | %70–80 | 826 | %73.5 | %70.3 |
| 2.5 Gol | %80–90 | 46 | %82.5 | %82.6 |
| 3.5 Gol | %50–60 | 1732 | %55.3 | %54.0 |
| 3.5 Gol | %60–70 | 3504 | %64.9 | %64.2 |
| 3.5 Gol | %70–80 | 4584 | %74.7 | %75.2 |
| 3.5 Gol | %80–90 | 1059 | %81.9 | %79.7 |
| 3.5 Gol | %90+ | 40 | %91.3 | %85.0 |

## Olasılık kalitesi (tüm seçenekler, düşük = iyi)

| Model | Brier | Log-loss |
|---|---|---|
| Ensemble (nihai) | 0.2050 | 0.5961 |
| Yalnız açılış oranı | 0.2051 | 0.5968 |
| Yalnız Dixon-Coles | 0.2102 | 0.6087 |
| Yalnız benzer oran | 0.2054 | 0.5972 |

## Teorik ROI (sabit 1 birim, açılış oranıyla)

KG, 1.5 ve 3.5 Gol için geçmiş oran verisi olmadığından ROI yalnızca MS, 2.5 Gol ve Çifte Şans (1X2 oranlarından türetilmiş yaklaşık oran) için hesaplandı.

| Grup | Bahis | n | ROI |
|---|---|---|---|
| tümü | toplam | 32.757 | −%2.8 |
| tümü | Çifte Şans | 10.919 | −%3.3 |
| tümü | Maç Sonucu | 10.919 | −%2.7 |
| tümü | 2.5 Gol | 10.919 | −%2.5 |
| pozitif_değer | toplam | 5.463 | −%0.8 |
| pozitif_değer | Çifte Şans | 695 | −%1.1 |
| pozitif_değer | Maç Sonucu | 3.428 | −%0.6 |
| pozitif_değer | 2.5 Gol | 1.340 | −%1.2 |

![Kalibrasyon](kalibrasyon.png)

## Ensemble ağırlıkları (lojistik regresyon katsayıları, logit ölçeği)

| Seçenek | Dixon-Coles | Açılış oranı | Benzer oran | Sabit |
|---|---|---|---|---|
| MS 1 | -0.162 | 1.355 | -0.149 | -0.034 |
| MS X | -0.154 | 0.968 | 0.104 | -0.039 |
| MS 2 | -0.169 | 1.275 | -0.026 | 0.039 |
| KG Var | 0.067 | 0.388 | 0.362 | 0.075 |
| O15 Üst | -0.157 | 1.049 | 0.15 | -0.061 |
| O25 Üst | -0.111 | 1.093 | 0.058 | 0.003 |
| O35 Üst | 0.058 | 0.013 | 0.881 | -0.025 |
