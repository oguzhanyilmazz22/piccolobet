# Günlük Futbol Tahmin Ajanı — Proje Talimatı

> Bu dosyayı Claude Code'a ver ve şunu söyle: **"Bu dokümana göre projeyi baştan sona kur, her aşamayı test et, sonunda günlük otomatik çalışır hale getir."**

---

## 1. Amaç

Her gün bahis bültenindeki futbol maçlarını otomatik olarak tarayan, geçmiş istatistikleri, **açılış oranlarını** ve **geçmişte aynı/benzer oranlarla oynanmış maçların sonuçlarını** analiz eden, her maç için her bahis türünde **en olası seçeneği ve tahmini olasılığını** hesaplayan, sonuçları olasılığa ve değere göre sıralayarak raporlayan bir ajan. Sabit bir olasılık eşiği yoktur; kullanıcı raporda tüm tahminleri görür ve kendisi seçer.

Kullanıcı hiçbir şey sormadan, ajan her sabah kendiliğinden çalışır ve günün listesini hazırlar.

### Desteklenen bahis türleri (ilk sürüm)

| Kod | Bahis | Seçenekler |
|---|---|---|
| `MS` | Maç Sonucu | 1 / X / 2 |
| `CS` | Çifte Şans | 1X / 12 / X2 |
| `KG` | Karşılıklı Gol | Var / Yok |
| `O15` | 1.5 Gol | Alt / Üst |
| `O25` | 2.5 Gol | Alt / Üst |
| `O35` | 3.5 Gol | Alt / Üst |

Mimari, yeni bahis türlerinin (İY/MS, handikap, korner vb.) sonradan **tek bir modül eklenerek** dahil edilebileceği şekilde tasarlanmalı.

---

## 2. Önemli Gerçeklik Notları (koda ve rapora yansıt)

1. **Olasılık bir garanti değildir.** Ajan "bu maç kesin" demez; "modelin tahmini olasılığı %X" der.
2. Yüksek olasılıklı bahisler doğal olarak **düşük oranlı** olur. Bu yüzden her tahminde **değer (value) kontrolü** yapılmalı:
   `beklenen_değer = model_olasılığı × oran − 1`
   Değeri pozitif olanlar ⭐ ile, negatif olanlar ⚠️ ile işaretlenmeli.
3. Modelin gerçekten kalibre olup olmadığı **geriye dönük test (backtest)** ve **canlı takip** ile ölçülür: model %70 dediğinde gerçekte ~%70, %80 dediğinde ~%80 tutmalı. Rapor bunu olasılık aralıklarına göre göstermeli.
4. Eşik `config.yaml`'da opsiyonel olarak bırakılır (varsayılan: kapalı). Kullanıcı ileride isterse tek satırla filtre açabilir.

---

## 3. Veri Kaynakları

Öncelik sırasıyla API kullan, kazıma (scraping) en son seçenek olsun ve ilgili sitenin kullanım koşullarına uygun olsun.

| İhtiyaç | Önerilen kaynak | Not |
|---|---|---|
| Günün bülteni / fikstür | **API-Football** (api-sports.io) | Ücretsiz katman günlük sınırlı istek sunar |
| Güncel ve açılış oranları | **The Odds API** veya API-Football `odds` uç noktası | Açılış oranını yakalamak için gün içinde birden fazla anlık görüntü (snapshot) al |
| Geçmiş maçlar + geçmiş açılış/kapanış oranları | **football-data.co.uk** CSV dosyaları | Avrupa ligleri için yıllar boyu sonuç + oran verisi, ücretsiz |
| Takım istatistikleri (xG, şut, form) | API-Football `statistics`, varsa FBref/Understat | xG yoksa gol ortalamalarıyla devam et |
| Türkiye bülteni eşleştirmesi (opsiyonel) | İddaa bülteninden maç listesi | Kullanım koşullarını kontrol et; yalnızca maç eşleştirme için kullan |

API anahtarları `.env` dosyasında tutulmalı, asla koda gömülmemeli:

```env
API_FOOTBALL_KEY=
ODDS_API_KEY=
TELEGRAM_BOT_TOKEN=      # opsiyonel bildirim
TELEGRAM_CHAT_ID=        # opsiyonel bildirim
```

---

## 4. Proje Yapısı

```
futbol-ajan/
├── .env.example
├── README.md
├── requirements.txt
├── config.yaml                 # eşikler, ligler, bahis türleri
├── data/
│   ├── raw/                    # indirilen ham veri
│   ├── historical/             # football-data.co.uk CSV'leri
│   └── db.sqlite               # tüm maçlar, oranlar, tahminler, sonuçlar
├── src/
│   ├── fetch/
│   │   ├── fixtures.py         # günün bülteni
│   │   ├── odds.py             # açılış + güncel oran snapshot'ları
│   │   ├── history.py          # geçmiş veri indirme/güncelleme
│   │   └── results.py          # biten maçların skorları
│   ├── features/
│   │   ├── team_form.py        # son N maç formu, ev/deplasman ayrımı
│   │   ├── elo.py              # Elo puanları
│   │   └── odds_features.py    # açılış oranı, oran hareketi, marj temizleme
│   ├── models/
│   │   ├── poisson.py          # Dixon-Coles / Poisson gol modeli
│   │   ├── odds_implied.py     # orandan olasılık (marjı temizlenmiş)
│   │   ├── similar_odds.py     # geçmişte aynı oran aralığındaki sonuçlar
│   │   ├── ensemble.py         # modelleri birleştir + kalibrasyon
│   │   └── markets/            # her bahis türü ayrı modül
│   │       ├── base.py
│   │       ├── ms.py
│   │       ├── cifte_sans.py
│   │       ├── kg.py
│   │       └── alt_ust.py      # 1.5 / 2.5 / 3.5
│   ├── backtest/
│   │   └── run_backtest.py
│   ├── report/
│   │   ├── daily_report.py     # Markdown + HTML günlük rapor
│   │   └── notify.py           # Telegram / e-posta (opsiyonel)
│   └── agent.py                # günlük ana akış
├── reports/
│   └── YYYY-MM-DD.md
└── tests/
```

---

## 5. Modelleme Mantığı

Her maç × her bahis seçeneği için üç bağımsız olasılık hesaplanır, sonra birleştirilir.

### 5.1 İstatistiksel gol modeli (Dixon-Coles / Poisson)
- Her takım için hücum ve savunma gücü, ev sahibi avantajı.
- Son maçlara daha fazla ağırlık ver (zamanla üstel azalan ağırlık, yarı ömür ≈ 180 gün).
- Skor matrisi (0–10 × 0–10) üret; tüm bahis türleri bu matristen türetilir:
  - MS 1/X/2, Çifte Şans, KG Var/Yok, toplam gol 1.5/2.5/3.5 alt/üst.
- xG varsa gol yerine/yanında xG ile de bir versiyon eğit.

### 5.2 Açılış oranından olasılık
- Açılış oranlarını `1/oran` ile olasılığa çevir, **bahis şirketi marjını** (overround) temizle (power veya Shin yöntemi).
- **Oran hareketi** özelliği: açılış → güncel oran değişimi. Belirgin düşüş, piyasanın o tarafa güvendiğini gösterir.

### 5.3 Benzer oran geçmişi
- Geçmiş veritabanında **aynı bahis türünde, açılış oranı ±0.03 aralığında** olan maçları bul (ör. 2.5 Üst açılışı 1.45–1.51 olan tüm maçlar).
- Mümkünse aynı lig ve benzer sezon dönemiyle filtrele.
- Bu maçların gerçekleşme oranını hesapla. Örneklem < 200 ise güveni düşür (Bayesçi büzme / Wilson alt sınırı kullan).

### 5.4 Birleştirme ve kalibrasyon
- Üç olasılığı lojistik regresyon (stacking) ile birleştir; ağırlıkları backtest verisinden öğren.
- Sonuca **isotonic regression** ile kalibrasyon uygula.
- Nihai olasılık = kalibre edilmiş olasılık.
- Her tahmine bir **güven etiketi** ekle: üç model birbirine yakınsa (fark < 0.05) "yüksek uyum", çok ayrışıyorsa "düşük uyum". Tahmin yine listelenir, sadece etiketlenir.

---

## 6. Konfigürasyon (`config.yaml`)

```yaml
threshold: null               # null = filtre yok, tüm tahminler listelenir (ör. 0.70 yazılırsa altı gizlenir)
min_similar_odds_sample: 200
odds_window: 0.03
leagues:                       # başlangıç için veri kalitesi yüksek ligler
  - Süper Lig
  - Premier League
  - Championship
  - La Liga
  - Serie A
  - Bundesliga
  - Ligue 1
  - Eredivisie
  - Primeira Liga
markets: [MS, CS, KG, O15, O25, O35]
run_time: "09:00"              # Europe/Istanbul
timezone: Europe/Istanbul
sort_by: probability           # probability | value
```

---

## 7. Günlük Akış (`agent.py`)

Her gün saat 09:00 (İstanbul) çalışır:

1. **Dünün sonuçlarını çek** → önceki tahminlerin tutup tutmadığını veritabanına yaz.
2. **Geçmiş veriyi güncelle** (yeni biten maçlar eklenir).
3. **Günün bültenini çek** (bugün oynanacak maçlar, config'teki ligler).
4. **Oranları çek** — açılış oranı yoksa ilk görülen oran açılış olarak kaydedilir. Maçtan ~2 saat öncesine kadar her 3 saatte bir ek snapshot al (oran hareketi için).
5. **Her maç × her bahis seçeneği için olasılık hesapla.**
6. **Sırala**: her maç × bahis türü için en olası seçeneği al, olasılığa (veya config'e göre değere) göre sırala. Eşik tanımlıysa altını gizle.
7. **Rapor üret** → `reports/YYYY-MM-DD.md` (+ istenirse HTML ve Telegram mesajı).
8. **Performans özetini güncelle** (son 7 / 30 / tüm zamanlar).

Hatalar loglanmalı; bir API çökerse ajan durmamalı, eldeki veriyle devam edip raporda belirtmeli.

---

## 8. Rapor Formatı

```markdown
# Günün Tahminleri — 06.12.2026

Taranan maç: 142 | Üretilen tahmin: 852 (142 maç × 6 bahis türü)

## Öne çıkanlar
- En yüksek olasılıklı 10 tahmin
- Pozitif değerli (⭐) tahminler

## Tüm tahminler (maç bazında)

| Saat | Lig | Maç | Bahis | Seçim | Olasılık | Açılış | Güncel | Benzer oran geçmişi | Değer | Uyum |
|---|---|---|---|---|---|---|---|---|---|---|
| 19:00 | Süper Lig | A – B | 1.5 Gol | Üst | %89 | 1.18 | 1.14 | %88 (n=1.240) | +1.5% ⭐ | yüksek |
| 19:00 | Süper Lig | A – B | KG | Var | %61 | 1.70 | 1.65 | %59 (n=980) | +0.7% ⭐ | yüksek |
| 19:00 | Süper Lig | A – B | MS | 1 | %52 | 1.95 | 1.88 | %50 (n=1.410) | −2.2% ⚠️ | düşük |
| 21:45 | Premier League | C – D | Çifte Şans | 1X | %87 | 1.20 | 1.17 | %86 (n=860) | −1.8% ⚠️ | yüksek |

⭐ = pozitif değer  ⚠️ = oran olasılığa göre düşük

## Performans
- Dün ve son 30 gün: olasılık aralığına göre isabet
  | Model dedi | Tahmin sayısı | Gerçekleşen |
  |---|---|---|
  | %50–60 | 412 | %55.8 |
  | %60–70 | 298 | %64.1 |
  | %70–80 | 187 | %74.3 |
  | %80–90 | 96 | %83.9 |
  | %90+ | 21 | %90.5 |
- Bahis türü bazında isabet
```

Her satırda kısa gerekçe de olabilir (ör. "A son 10 iç saha maçının 9'unda 2+ gol, açılıştan bu yana oran düştü").

---

## 9. Backtest (kuruluşta zorunlu)

- Son 3 sezon üzerinde **zaman sıralı (walk-forward)** test: model sadece o tarihten önceki veriyle eğitilip ertesi günü tahmin etmeli (geleceği görmek yasak).
- Rapor çıktıları:
  - Olasılık aralıklarına göre (%50–60, %60–70 … %90+) tahmin sayısı ve isabet oranı
  - Bahis türü bazında isabet
  - Kalibrasyon grafiği (tahmin edilen vs gerçekleşen)
  - Sabit birim bahisle teorik ROI (tümü ve yalnızca pozitif değerliler için ayrı ayrı)
- Kalibrasyon sapması büyükse (ör. %80 dediği yerde %70 tutuyorsa) kalibrasyon katmanını yeniden eğit ve sonucu README'ye yaz.

---

## 10. Otomatik Çalıştırma

İki seçenek kur, kullanıcı hangisini isterse:

**A) GitHub Actions (bilgisayar kapalıyken de çalışır)**
```yaml
# .github/workflows/daily.yml
on:
  schedule:
    - cron: "0 6 * * *"   # 06:00 UTC = 09:00 İstanbul
  workflow_dispatch:
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r requirements.txt
      - run: python -m src.agent
        env:
          API_FOOTBALL_KEY: ${{ secrets.API_FOOTBALL_KEY }}
          ODDS_API_KEY: ${{ secrets.ODDS_API_KEY }}
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
      - run: |
          git config user.name "futbol-ajan"
          git config user.email "ajan@users.noreply.github.com"
          git add reports data/db.sqlite
          git commit -m "Günlük rapor $(date +%F)" || true
          git push
```

**B) Yerel cron (Mac/Linux)**
```
0 9 * * * cd /yol/futbol-ajan && /usr/bin/python3 -m src.agent >> logs/agent.log 2>&1
```

Bildirim: rapor hazır olunca Telegram botuna özet gönder (opsiyonel, `.env` doluysa).

---

## 11. Genişletilebilirlik

Yeni bahis türü eklemek için yalnızca `src/models/markets/` altına yeni bir sınıf eklenmeli:

```python
class Market(ABC):
    code: str                       # "IYMS", "KORNER_9_5" vb.
    def outcomes(self) -> list[str]: ...
    def prob_from_score_matrix(self, matrix) -> dict[str, float]: ...
    def settle(self, result) -> dict[str, bool]: ...   # sonuç geldiğinde tuttu/tutmadı
```

`config.yaml` → `markets` listesine kodu eklemek yeterli olmalı.

---

## 12. Claude Code İçin Uygulama Sırası

1. Proje iskeletini ve `requirements.txt`'i oluştur (pandas, numpy, scipy, scikit-learn, requests, pyyaml, python-dotenv, sqlalchemy).
2. `.env.example` oluştur, benden API anahtarlarını iste.
3. football-data.co.uk'den config'teki liglerin son 5 sezonunu indir, SQLite'a yükle.
4. Poisson/Dixon-Coles modelini ve 6 bahis türü modülünü yaz, birim testleri ekle.
5. Açılış oranı ve benzer-oran modüllerini yaz.
6. Ensemble + kalibrasyonu yaz, **backtest'i çalıştır ve sonuçları bana göster.**
7. Günlük akışı (`agent.py`) ve rapor üretimini yaz; bugünün maçlarıyla bir kez elle çalıştır.
8. GitHub Actions veya cron kurulumunu yap.
9. README'ye: nasıl çalışır, nasıl yeni bahis eklenir, backtest sonuçları.

Her adımdan sonra çalıştığını doğrula; bir adım başarısızsa sonrakine geçme.

---

> **Not:** Bu sistem istatistiksel bir tahmin aracıdır, kazanç garantisi vermez. Bahis yalnızca yasal platformlarda ve kaybetmeyi göze alabileceğin miktarla oynanmalı.
