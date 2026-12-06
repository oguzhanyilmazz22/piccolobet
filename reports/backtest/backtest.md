# Backtest Sonuçları — 06.12.2026

Dönem: 2023-08-04 → 2026-09-03 (walk-forward, geleceği görmeden) | Maç: 9.985

Model aylık yeniden eğitildi; Dixon-Coles haftalık, sadece o tarihten önceki maçlarla.

## Olasılık aralığına göre isabet (her maç × bahis türünde en olası seçenek)

| Model dedi | Tahmin sayısı | Ortalama tahmin | Gerçekleşen |
|---|---|---|---|
| <%50 | 4.815 | %42.6 | %42.5 |
| %50–60 | 18.728 | %54.7 | %54.3 |
| %60–70 | 11.120 | %64.8 | %65.1 |
| %70–80 | 15.554 | %74.6 | %74.5 |
| %80–90 | 7.909 | %83.8 | %84.0 |
| %90+ | 1.784 | %93.6 | %93.2 |

## Bahis türü bazında

| Bahis | Tahmin | Ortalama tahmin | Gerçekleşen | Brier (model) | Brier (yalnız oran) |
|---|---|---|---|---|---|
| Çifte Şans | 9.985 | %80.0 | %79.9 | 0.1917 | 0.1919 |
| Karşılıklı Gol | 9.985 | %55.5 | %55.2 | 0.2452 | 0.2454 |
| Maç Sonucu | 9.985 | %54.2 | %53.6 | 0.1917 | 0.1919 |
| 1.5 Gol | 9.985 | %76.5 | %77.4 | 0.1701 | 0.1700 |
| 2.5 Gol | 9.985 | %58.9 | %58.7 | 0.2388 | 0.2386 |
| 3.5 Gol | 9.985 | %69.5 | %69.3 | 0.2050 | 0.2049 |

## Bahis türü × olasılık aralığı

| Bahis | Aralık | n | Ort. tahmin | Gerçekleşen |
|---|---|---|---|---|
| Çifte Şans | %60–70 | 354 | %69.3 | %71.8 |
| Çifte Şans | %70–80 | 5163 | %74.2 | %73.9 |
| Çifte Şans | %80–90 | 3097 | %84.7 | %84.7 |
| Çifte Şans | %90+ | 1371 | %93.9 | %93.9 |
| Karşılıklı Gol | %50–60 | 8499 | %54.1 | %53.8 |
| Karşılıklı Gol | %60–70 | 1441 | %63.1 | %63.5 |
| Karşılıklı Gol | %70–80 | 30 | %72.7 | %60.0 |
| Maç Sonucu | <%50 | 4815 | %42.6 | %42.5 |
| Maç Sonucu | %50–60 | 2099 | %55.3 | %53.9 |
| Maç Sonucu | %60–70 | 1483 | %64.3 | %63.0 |
| Maç Sonucu | %70–80 | 961 | %74.3 | %73.4 |
| Maç Sonucu | %80–90 | 530 | %84.0 | %85.5 |
| Maç Sonucu | %90+ | 97 | %92.7 | %86.6 |
| 1.5 Gol | %50–60 | 133 | %58.4 | %60.9 |
| 1.5 Gol | %60–70 | 1923 | %66.8 | %69.0 |
| 1.5 Gol | %70–80 | 4460 | %75.3 | %75.4 |
| 1.5 Gol | %80–90 | 3198 | %83.4 | %84.5 |
| 1.5 Gol | %90+ | 271 | %92.7 | %92.6 |
| 2.5 Gol | %50–60 | 6507 | %55.0 | %55.1 |
| 2.5 Gol | %60–70 | 2732 | %64.0 | %63.8 |
| 2.5 Gol | %70–80 | 704 | %73.6 | %70.7 |
| 2.5 Gol | %80–90 | 34 | %82.2 | %79.4 |
| 3.5 Gol | %50–60 | 1490 | %55.4 | %54.4 |
| 3.5 Gol | %60–70 | 3187 | %65.0 | %64.7 |
| 3.5 Gol | %70–80 | 4236 | %74.7 | %75.4 |
| 3.5 Gol | %80–90 | 1037 | %81.9 | %79.7 |
| 3.5 Gol | %90+ | 35 | %91.3 | %88.6 |

## Olasılık kalitesi (tüm seçenekler, düşük = iyi)

| Model | Brier | Log-loss |
|---|---|---|
| Ensemble (nihai) | 0.2049 | 0.5957 |
| Yalnız açılış oranı | 0.2049 | 0.5961 |
| Yalnız Dixon-Coles | 0.2100 | 0.6081 |
| Yalnız benzer oran | 0.2053 | 0.5967 |

## Teorik ROI (sabit 1 birim, açılış oranıyla)

KG, 1.5 ve 3.5 Gol için geçmiş oran verisi olmadığından ROI yalnızca MS, 2.5 Gol ve Çifte Şans (1X2 oranlarından türetilmiş yaklaşık oran) için hesaplandı.

| Grup | Bahis | n | ROI |
|---|---|---|---|
| tümü | toplam | 29.955 | −%2.9 |
| tümü | Çifte Şans | 9.985 | −%3.2 |
| tümü | Maç Sonucu | 9.985 | −%2.7 |
| tümü | 2.5 Gol | 9.985 | −%2.7 |
| pozitif_değer | toplam | 5.103 | −%0.3 |
| pozitif_değer | Çifte Şans | 657 | −%0.8 |
| pozitif_değer | Maç Sonucu | 3.225 | %0.1 |
| pozitif_değer | 2.5 Gol | 1.221 | −%0.8 |

![Kalibrasyon](kalibrasyon.png)

## Ensemble ağırlıkları (lojistik regresyon katsayıları, logit ölçeği)

| Seçenek | Dixon-Coles | Açılış oranı | Benzer oran | Sabit |
|---|---|---|---|---|
| MS 1 | -0.177 | 1.463 | -0.236 | -0.034 |
| MS X | -0.16 | 0.938 | 0.137 | -0.038 |
| MS 2 | -0.199 | 1.288 | -0.004 | 0.037 |
| KG Var | 0.047 | 0.439 | 0.354 | 0.075 |
| O15 Üst | -0.171 | 1.082 | 0.161 | -0.092 |
| O25 Üst | -0.114 | 1.165 | -0.0 | -0.001 |
| O35 Üst | 0.021 | 0.768 | 0.204 | -0.026 |
