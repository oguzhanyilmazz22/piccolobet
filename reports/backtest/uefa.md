# UEFA Elo-gol modeli — sezon sezon test

Test: 2015–2025 sezonları. 1.280 maç (her sezon yalnız önceki sezonlarla eğitildi). Elo puanı olmayan takımların maçları dahil değil.

## Olasılık aralığına göre (her maç × bahis türünde en olası seçenek)

| Model dedi | n | Ort. tahmin | Gerçekleşen |
|---|---|---|---|
| <%50 | 593 | %43.0 | %44.4 |
| %50–60 | 2811 | %53.7 | %54.6 |
| %60–70 | 890 | %65.6 | %65.8 |
| %70–80 | 2538 | %74.5 | %74.9 |
| %80–90 | 709 | %84.0 | %84.2 |
| %90+ | 139 | %93.2 | %94.2 |

## Bahis türüne göre

| Bahis | n | Ort. tahmin | Gerçekleşen | Brier (model) | Brier (sabit oran) |
|---|---|---|---|---|---|
| Çifte Şans | 1280 | %79.1 | %80.2 | 0.1872 | 0.2106 |
| Karşılıklı Gol | 1280 | %54.0 | %53.8 | 0.2490 | 0.2488 |
| Maç Sonucu | 1280 | %53.8 | %56.1 | 0.1872 | 0.2106 |
| 1.5 Gol | 1280 | %78.3 | %79.7 | 0.1612 | 0.1619 |
| 2.5 Gol | 1280 | %54.8 | %56.7 | 0.2432 | 0.2434 |
| 3.5 Gol | 1280 | %67.9 | %65.3 | 0.2249 | 0.2280 |

Brier: düşük = iyi. 'Sabit oran' = her seçeneğe geçmiş ortalama sıklığı veren tahminsiz kıyas.

