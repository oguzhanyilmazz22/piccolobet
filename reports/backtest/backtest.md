# Backtest Sonuçları — 07.12.2026

Dönem: 2023-07-28 → 2026-12-03 (walk-forward, geleceği görmeden) | Maç: 21.289

Model aylık yeniden eğitildi; Dixon-Coles haftalık, sadece o tarihten önceki maçlarla.

## Olasılık aralığına göre isabet (her maç × bahis türünde en olası seçenek)

| Model dedi | Tahmin sayısı | Ortalama tahmin | Gerçekleşen |
|---|---|---|---|
| <%50 | 11.555 | %42.5 | %42.0 |
| %50–60 | 41.638 | %54.5 | %54.3 |
| %60–70 | 21.604 | %65.1 | %65.1 |
| %70–80 | 35.471 | %74.5 | %74.2 |
| %80–90 | 14.924 | %83.4 | %83.2 |
| %90+ | 2.542 | %93.2 | %92.6 |

## Bahis türü bazında

| Bahis | Tahmin | Ortalama tahmin | Gerçekleşen | Brier (model) | Brier (yalnız oran) |
|---|---|---|---|---|---|
| Çifte Şans | 21.289 | %78.5 | %78.2 | 0.1983 | 0.1983 |
| Karşılıklı Gol | 21.289 | %55.3 | %55.3 | 0.2457 | 0.2459 |
| Maç Sonucu | 21.289 | %51.7 | %51.0 | 0.1983 | 0.1983 |
| 1.5 Gol | 21.289 | %75.6 | %76.0 | 0.1780 | 0.1780 |
| 2.5 Gol | 21.289 | %57.8 | %57.2 | 0.2416 | 0.2415 |
| 3.5 Gol | 21.289 | %70.6 | %70.5 | 0.2021 | 0.2021 |

## Bahis türü × olasılık aralığı

| Bahis | Aralık | n | Ort. tahmin | Gerçekleşen |
|---|---|---|---|---|
| Çifte Şans | %60–70 | 1102 | %69.1 | %71.2 |
| Çifte Şans | %70–80 | 12377 | %74.3 | %73.9 |
| Çifte Şans | %80–90 | 5808 | %84.0 | %83.3 |
| Çifte Şans | %90+ | 2002 | %93.5 | %93.9 |
| Karşılıklı Gol | %50–60 | 18695 | %54.1 | %54.2 |
| Karşılıklı Gol | %60–70 | 2522 | %63.3 | %62.7 |
| Karşılıklı Gol | %70–80 | 57 | %72.6 | %64.9 |
| Maç Sonucu | <%50 | 11555 | %42.5 | %42.0 |
| Maç Sonucu | %50–60 | 4872 | %55.1 | %54.0 |
| Maç Sonucu | %60–70 | 2684 | %63.9 | %63.1 |
| Maç Sonucu | %70–80 | 1356 | %74.6 | %73.8 |
| Maç Sonucu | %80–90 | 711 | %83.8 | %83.1 |
| Maç Sonucu | %90+ | 111 | %91.7 | %89.2 |
| 1.5 Gol | %50–60 | 395 | %57.8 | %62.0 |
| 1.5 Gol | %60–70 | 4261 | %66.9 | %67.9 |
| 1.5 Gol | %70–80 | 10261 | %74.9 | %74.9 |
| 1.5 Gol | %80–90 | 5985 | %83.1 | %83.7 |
| 1.5 Gol | %90+ | 387 | %92.2 | %88.9 |
| 2.5 Gol | %50–60 | 15036 | %54.5 | %54.2 |
| 2.5 Gol | %60–70 | 5201 | %64.0 | %63.0 |
| 2.5 Gol | %70–80 | 1003 | %72.8 | %71.4 |
| 2.5 Gol | %80–90 | 33 | %83.6 | %87.9 |
| 3.5 Gol | %50–60 | 2640 | %55.7 | %55.6 |
| 3.5 Gol | %60–70 | 5834 | %65.4 | %65.9 |
| 3.5 Gol | %70–80 | 10417 | %74.4 | %74.3 |
| 3.5 Gol | %80–90 | 2379 | %82.8 | %82.0 |

## Olasılık kalitesi (tüm seçenekler, düşük = iyi)

| Model | Brier | Log-loss |
|---|---|---|
| Ensemble (nihai) | 0.2089 | 0.6054 |
| Yalnız açılış oranı | 0.2089 | 0.6056 |
| Yalnız Dixon-Coles | 0.2137 | 0.6167 |
| Yalnız benzer oran | 0.2091 | 0.6060 |

## Teorik ROI (sabit 1 birim, açılış oranıyla)

KG, 1.5 ve 3.5 Gol için geçmiş oran verisi olmadığından ROI yalnızca MS, 2.5 Gol ve Çifte Şans (1X2 oranlarından türetilmiş yaklaşık oran) için hesaplandı.

| Grup | Bahis | n | ROI |
|---|---|---|---|
| tümü | toplam | 63.867 | −%4.6 |
| tümü | Çifte Şans | 21.289 | −%4.9 |
| tümü | Maç Sonucu | 21.289 | −%4.5 |
| tümü | 2.5 Gol | 21.289 | −%4.5 |
| pozitif_değer | toplam | 4.295 | −%1.7 |
| pozitif_değer | Çifte Şans | 116 | %6.4 |
| pozitif_değer | Maç Sonucu | 3.209 | −%1.9 |
| pozitif_değer | 2.5 Gol | 970 | −%2.0 |

![Kalibrasyon](kalibrasyon.png)

## Ensemble ağırlıkları (lojistik regresyon katsayıları, logit ölçeği)

| Seçenek | Dixon-Coles | Açılış oranı | Benzer oran | Sabit |
|---|---|---|---|---|
| MS 1 | -0.128 | 1.155 | 0.014 | -0.006 |
| MS X | -0.118 | 1.057 | 0.038 | 0.018 |
| MS 2 | -0.107 | 1.265 | -0.099 | 0.011 |
| KG Var | 0.061 | 0.438 | 0.373 | 0.049 |
| O15 Üst | -0.111 | 1.125 | 0.029 | -0.065 |
| O25 Üst | -0.101 | 1.181 | -0.062 | 0.009 |
| O35 Üst | 0.051 | 0.271 | 0.626 | -0.046 |
