# PiccoloBet — Günlük Futbol Tahmin Ajanı

**Sayfa:** https://piccolobet.github.io/ — 6 saatte bir (00:00, 06:00, 12:00, 18:00 İstanbul) güncellenir.

Her gün bültendeki maçları tarar; Dixon-Coles gol modeli, **açılış oranları** ve **geçmişte benzer
oranla oynanmış maçların sonuçları** ile her maç × her bahis türü için en olası seçeneği ve
olasılığını hesaplar, değer (value) kontrolü yapar ve `reports/YYYY-MM-DD.md` (+ `.html`) raporu üretir.

> Olasılık bir garanti değildir. Bu sistem istatistiksel bir tahmin aracıdır, kazanç garantisi vermez.

## Kurulum

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m src.fetch.history          # geçmiş veriyi indir (≈1 dk)
.venv/bin/python -m src.backtest.run_backtest  # walk-forward backtest + ensemble modelini eğit (≈5 dk)
.venv/bin/python -m src.agent                  # bugünün raporu
```

API anahtarı gerekmez. Telegram bildirimi istersen `.env.example` → `.env` kopyalayıp doldur.

## Veri kaynakları (hepsi ücretsiz, anahtarsız)

| İhtiyaç | Kaynak | Lisans / izin |
|---|---|---|
| Geçmiş maçlar + açılış 1X2 ve 2.5 Alt/Üst oranları (2000→) | [xgabora/Club-Football-Match-Data](https://github.com/xgabora/Club-Football-Match-Data-2000-2025) (football-data.co.uk derlemesi) | MIT |
| Güncel sezon fikstürü (tarih/saat) | [openfootball/football.json](https://github.com/openfootball/football.json) | CC0 |
| Güncel sezon skorları | Wikipedia sezon sayfalarındaki sonuç matrisi | CC BY-SA |
| Süper Lig güncel skorları (TFF) | [omercagatay/superlig-2026-27-simulator](https://github.com/omercagatay/superlig-2026-27-simulator) | MIT |
| Günün bülteni + iddaa oranları (MS, ÇŞ, KG, 1.5/2.5/3.5) | Nesine bülten servisi | `nesine.com/llms.txt` YZ kullanımına izin veriyor |

Notlar:
- football-data.co.uk Türkiye'den erişime kapalı olduğu için aynı verinin açık lisanslı GitHub derlemesi kullanılıyor.
- Mackolik/Sahadan, fixturedownload ve ESPN `robots.txt` ile YZ botlarını açıkça engellediği için **kullanılmıyor**.
- Wikipedia'ya günde ~10 istek atılır, 6 saatlik önbellek ve istekler arası bekleme vardır.

## Nasıl çalışır

Günlük akış (`src/agent.py`):
1. Geçmiş veriyi güncelle (yeni biten maçlar) → 2. önceki tahminleri sonuçlandır (tuttu/tutmadı)
3. Nesine bülteninden günün maçlarını ve oranlarını çek; **ilk görülen oran = açılış**, sonraki snapshot'lar = güncel
4. Her maç × bahis seçeneği için üç olasılık:
   - **Dixon-Coles**: lig bazında, hücum/savunma gücü + ev avantajı, zaman ağırlığı (yarı ömür 180 gün), düşük skor düzeltmesi (ρ). Skor matrisinden 6 bahis türü türetilir.
   - **Açılış oranı**: power yöntemiyle marjı temizlenmiş olasılık. Oranı olmayan türler için 1X2 + 2.5'e uyan "piyasa skor matrisi".
   - **Benzer oran geçmişi**: aynı seçenekte adil açılış oranı ±0.03 olan geçmiş maçların gerçekleşme oranı (önce aynı lig, örneklem < 200 ise tüm ligler; pencere gerekirse genişler; Bayesçi büzme).
5. **Ensemble**: seçenek başına lojistik regresyon (stacking) + izotonik kalibrasyon. MS normalize edilir, Çifte Şans MS'den, ikili türlerin karşı seçeneği 1−p'den türetilir.
6. Her maç × bahis türü için en olası seçenek; **değer = olasılık × güncel oran − 1** (⭐ pozitif, ⚠️ negatif); **uyum** = üç modelin farkı (<5 puan yüksek, 5–10 orta, >10 düşük).
7. Rapor + (opsiyonel) Telegram. Performans: dün / 7 / 30 gün / tüm zamanlar, olasılık aralığı ve bahis türü bazında.

Bir kaynak çökerse ajan durmaz; eldeki veriyle devam eder ve raporun başına not düşer. Loglar: `logs/agent.log`.

Komutlar:
```bash
.venv/bin/python -m src.agent                     # tam günlük çalışma
.venv/bin/python -m src.agent snapshot            # yalnız oran snapshot'ı (oran hareketi için)
.venv/bin/python -m src.agent --date 2026-12-07   # belirli gün
.venv/bin/python -m pytest -q tests               # birim testleri
```

## Otomatik çalışma (bulut — bilgisayar kapalıyken de)

GitHub Actions (`.github/workflows/`):

| İş akışı | Zaman (İstanbul) | Ne yapar |
|---|---|---|
| `daily.yml` | 00:00, 06:00, 12:00, 18:00 | tam güncelleme: sonuçlar, bülten, tahmin, özel bahisler, kuponlar, sayfa yayını |
| `retrain.yml` | Pazartesi 05:00 | geçmişi güncelle, iki backtest'i çalıştır, modelleri yeniden eğit |

Bulutta football-data.co.uk erişilebilir olduğu için güncel sezonun korner / ilk yarı verisi oradan gelir;
Nesine bülteni de bulutta açılıyor (açılmazsa football-data fikstürleri yedek). GitHub'ın zamanlanmış
işleri yoğunlukta 5–30 dk gecikebilir. Elle çalıştırma: Actions → "PiccoloBet günlük" → Run workflow.

`CALLMEBOT_APIKEY` secret'larını ekle. Yerel Mac zamanlayıcısı kaldırıldı (`scripts/` altında yedek olarak duruyor).

## Günün kuponları (🎟️ Kuponlar sekmesi)

| Kupon | Kural |
|---|---|
| 🛡️ 1.50 | 2–3 maç, toplam oran 1.50–1.65, tutma olasılığı en yüksek kombinasyon |
| 🎯 Karışık | toplam oran 8–10, maç sayısı serbest; olasılık çarpımını en büyükleyen tam arama (knapsack) |
| 🚩 Korner | 4 maç, her maçta en olası toplam korner seçeneği |
| 🎲 Sürpriz | 6 maç (6+ gol / İY-MS 1/2, 2/1 / iki yarıda KG), sistem 3-4-5-6 |

Yalnızca başlamamış maçlar kullanılır; kupondaki bir maç başlayınca kupon donar. Başlamış maçların tahminleri de
sonraki güncellemelerde değişmez (sonuç işaretleri maç öncesi tahmini gösterir).

## Spor Toto (🎯 Spor Toto sekmesi)

Haftalık program Nesine Spor Toto servisinden alınır (hafta sonu Süper Lig + 5 büyük lig, hafta içi UEFA kupaları).
Programdaki maçlar Nesine bülten koduyla tahminlerimize bağlanır ve son oynama tarihinden önce — maç günü
ileride olsa bile — tahmin edilir. Sekmede her maç için 1/0/2 olasılıklarımız, halkın oynama dağılımı, tek ve
önerilen kupon (en kararsız 4 maça çifte) ile tutma olasılıkları gösterilir. Verisi olmayan maça tahmin yapılmaz.

## UEFA kupaları (Şampiyonlar / Avrupa / Konferans Ligi)

Takımlar farklı liglerden geldiği için ligler arası güç ClubElo puanlarıyla ölçülür (xgabora derlemesi; son
anlık görüntüden sonrası 21 ligin ve UEFA'nın sonuçlarıyla ilerletilir). Elo-gol modeli 2011–2026 Şampiyonlar
Ligi ve ön eleme maçlarında sezon sezon test edildi (`reports/backtest/uefa.md`): kalibre ve maç sonucunda
tahminsiz kıyastan belirgin şekilde iyi; gol bahislerinde ise zayıf. Bu yüzden canlıda nihai olasılık test
edilmiş bileşenlerden (açılış oranı + benzer oran) gelir; Elo modeli uyum kontrolü olarak kullanılır (büyük
ayrışma → Banko/kupona girmez). Elo puanı olmayan (ClubElo kapsamı dışı ülke) takımların maçına tahmin yapılmaz.
Güncel sonuçlar Wikipedia lig aşaması sayfalarından; ilk yarı skoru gol dakikalarından hesaplanır.

## Özel bahisler

| Sekme | Yöntem | Backtest (2023-08 → 2026-12) |
|---|---|---|
| Korner | Takım bazlı korner kazanma/yeme eğilimi (zaman ağırlıklı Poisson) + negatif binom; izotonik kalibrasyon; en fazla %87 | %75 dediğinde %77, %81 → %80, %87 → %85 |
| İki yarıda KG | λ'lar ilk yarı payıyla bölünür, P(İY KG)×P(2Y KG); Platt kalibrasyonu | taban %5.7, en iyi %10'luk dilim %8.6 — zayıf ayırt etme |
| 6+ gol | Dixon-Coles + piyasa skor matrisi, P(toplam≥6); Platt | taban %6.6, günün en olası 5 maçı %9.7, ≥%15 denenler ~%17 |

Ayrıntı: `reports/backtest/ozel_bahisler.md`.

## Konfigürasyon (`config.yaml`)

`threshold: null` → filtre yok, tüm tahminler listelenir. `threshold: 0.70` yazarsan %70 altı gizlenir.
`sort_by: value` → maç içindeki satırlar değere göre sıralanır. Ligler ve bahis türleri listeden açılıp kapatılır.

## Yeni bahis türü eklemek

`src/models/markets/` altına `Market`'ten türeyen bir sınıf yaz ve `@register` ile işaretle:

```python
from src.models.markets.base import Market, register

@register
class IlkYariMacSonucu(Market):          # örnek iskelet
    code = "IYMS"
    name = "İY/MS"
    nesine_mtid = 5                      # Nesine bültenindeki market kodu (oranlar için)
    nesine_outcomes = {1: "1/1", ...}
    def outcomes(self): ...
    def prob_from_score_matrix(self, matrix): ...
    def settle(self, result): ...        # (ev_gol, dep_gol) -> {seçenek: tuttu mu}
```

Sonra `src/models/markets/base.py` → `get_markets` içindeki import satırına modülü ekle ve
`config.yaml` → `markets` listesine kodu yaz. Toplam gol çizgisi eklemek tek satır:
`alt_ust.py` içinde `_make(4.5, "O45", 155)`.
Yeni tür ensemble'da kendi modeli eğitilene kadar piyasa + Dixon-Coles olasılığıyla raporlanır;
kalıcı olması için `ensemble.py` → `BASE_KEYS`'e ekleyip backtest'i yeniden çalıştır.

## Backtest sonuçları

Walk-forward: Dixon-Coles haftalık, ensemble aylık yeniden eğitildi; her tahmin yalnızca o tarihten
önceki veriyle yapıldı. Dönem **2023-08-04 → 2026-09-03**, 9 lig, **9.985 maç**, 59.910 tahmin
(maç × 6 bahis türü, en olası seçenek). Ayrıntı: [`reports/backtest/backtest.md`](reports/backtest/backtest.md),
grafik: [`reports/backtest/kalibrasyon.png`](reports/backtest/kalibrasyon.png).

| Model dedi | Tahmin sayısı | Ortalama tahmin | Gerçekleşen |
|---|---|---|---|
| <%50 (yalnız MS) | 4.815 | %42.6 | %42.5 |
| %50–60 | 18.728 | %54.7 | %54.3 |
| %60–70 | 11.120 | %64.8 | %65.1 |
| %70–80 | 15.554 | %74.6 | %74.5 |
| %80–90 | 7.909 | %83.8 | %84.0 |
| %90+ | 1.784 | %93.6 | %93.2 |

| Bahis | Ort. tahmin | Gerçekleşen |
|---|---|---|
| Maç Sonucu | %54.2 | %53.6 |
| Çifte Şans | %80.0 | %79.9 |
| Karşılıklı Gol | %55.5 | %55.2 |
| 1.5 Gol | %76.5 | %77.4 |
| 2.5 Gol | %58.9 | %58.7 |
| 3.5 Gol | %69.5 | %69.3 |

**Kalibrasyon**: tüm aralıklarda sapma ≤ 1 puan; kalibrasyon katmanının yeniden eğitilmesine gerek
görülmedi. Küçük örneklemli iki istisna: MS %90+ (n=97, %92.7 dedi → %86.6) ve KG %70–80 (n=30).

**Dürüst not — değer**: Ensemble'ın Brier skoru açılış oranından yalnızca çok az iyi (0.2049 vs 0.2049,
log-loss 0.5957 vs 0.5961): piyasa oldukça verimli. Sabit birim teorik ROI tüm tahminlerde **−%2.9**,
yalnızca pozitif değerlilerde **−%0.3** (MS'de +%0.1). Yani model olasılıkları *doğru* söylüyor ama
bahisçi marjını tek başına yenmiyor. İddaa oranlarının marjı football-data ortalama oranlarından
yüksek olduğu için canlıda ⭐ sayısı az olacaktır.

Sınırlamalar: KG, 1.5 ve 3.5 Gol için geçmiş oran verisi yok (piyasa skor matrisinden türetiliyor,
ROI hesaplanamıyor); 2026-27'nin 3 Eylül sonrası maçlarında oran yok (Dixon-Coles eğitiminde kullanılıyor);
xG verisi kullanılmıyor; gerçek "açılış" oranı geçmiş veride football-data'nın maç öncesi topladığı orandır.
