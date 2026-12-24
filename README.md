# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

Yazılım Geliştirme - I dersi 2. proje ödevi.

Bu projede gerçek bir kent ağından (OpenStreetMap) alınan birbirine bağlı üç sinyalize kavşağı SUMO ile simüle ediyoruz. Simülasyondan gelen veriyi Kafka ve Spark ile gerçek zamanlı işliyoruz. Ayrı bir karar servisi, hesaplanan yoğunluğa göre trafik ışıklarının planını eşik kurallarıyla değiştiriyor. Makine öğrenmesi kullanılmadı. Sonra aynı senaryoları sabit zamanlı kontrolle de çalıştırıp iki yöntemi karşılaştırıyoruz.

## Mimari

```
OpenStreetMap ──netconvert──> SUMO ağı (.net.xml)
                                  │
                         ┌────────┴─────────┐
                         │  SUMO (TraCI)     │◄──────── plan değiştir (setProgram) ───────┐
                         └────────┬─────────┘                                             │
                                  │ her adım, her şerit                                    │
                          Python Producer ──> Kafka [trafik.ham_veri]                     │
                                                   │                                       │
                                     Spark Structured Streaming                            │
                                  (6 sn pencere, kavşak bazlı metrik)                      │
                                     │                         │                           │
                     Kafka [trafik.kavsak_metrikleri]      ClickHouse <── Grafana           │
                                     │                         ▲                           │
                                     └──> Karar Servisi ───────┴── karar logları ──────────┘
                                          (eşik + hysteresis + ardışık pencere)
```

- **Spark sadece hesaplıyor**: kuyruk uzunluğu, ortalama bekleme, ortalama hız, doluluk.
- **Karar servisi karar veriyor**: DÜŞÜK / ORTA / YÜKSEK yoğunluk → `dusuk` / `orta` / `yuksek` sinyal planı.
- SUMO, producer konteynerinin içinde çalışıyor ve iki TraCI istemcisine izin veriyor. Birinci istemci producer (veri okuyor), ikinci istemci karar servisi (plan değiştiriyor).

## Klasör yapısı

```
adaptif-trafik-sinyal/
├── docker-compose.yml        # tüm servisler
├── .env                      # portlar, host adları, şifreler
├── config.yaml               # eşikler, pencere süreleri, topic adları, senaryolar
├── requirements.txt          # bilgisayarda çalışan betikler için
├── harita/
│   ├── harita_hazirla.py     # OSM indir + netconvert
│   ├── test_agi_olustur.py   # hızlı deneme için 3 kavşaklı yapay ağ
│   ├── kavsaklari_listele.py # bağlantılı 3 kavşak öner
│   ├── plan_uret.py          # dusuk/orta/yuksek sinyal planları (tlLogic)
│   ├── rota_uret.py          # senaryo + seed'e göre trafik talebi
│   ├── gorunum_hazirla.py    # haritaya bina, park ve kavşak adı ekler
│   ├── izmit.sumocfg         # haritayı sumo-gui ile açmak için
│   ├── gorunum/              # renkler, binalar, kavşak adları (sadece görsel)
│   ├── ag.net.xml, planlar.add.xml, rotalar/   (üretilen dosyalar)
│   └── osm/
├── producer/                 # SUMO + TraCI -> Kafka
├── spark/                    # pencereli metrik hesabı
├── decision_service/         # eşik tabanlı karar + TraCI ile plan değişimi
├── clickhouse/init.sql       # tablo şemaları
├── grafana/provisioning/     # ClickHouse veri kaynağı ve canlı izleme panosu (otomatik)
└── experiments/
    ├── run_experiments.py    # 3 senaryo x 2 mod x 3 seed otomasyonu
    ├── esik_oner.py          # eşik kalibrasyonu
    └── sonuclar/             # CSV, markdown tablo, grafikler
```

## Gereksinimler

Docker Desktop, Git, Python 3.11+ ve SUMO 1.21+ kurulu olmalı.

Bilgisayarda çalışan betikler için:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## Hızlı başlangıç

Depoda İzmit merkezden alınmış gerçek ağ, sinyal planları ve rotalar hazır geliyor. Sistemin çalıştığını görmek için:

```bash
docker compose up -d --build
```

İlk açılış imajlar indirildiği için birkaç dakika sürebilir. Sonra:

```bash
docker compose logs -f producer decision_service   # koşuyu izle
```

- Grafana: http://localhost:3000 (admin / admin) → Dashboards → **Adaptif Trafik - Canlı İzleme**
- Spark arayüzü: http://localhost:4040

Producer bir koşuyu (varsayılan: `normal`, `adaptif`, seed 1) bitirince kapanıyor, diğer servisler açık kalıyor.

## Canlı izleme panosu

Grafana açılınca pano hazır geliyor, elle veri kaynağı veya panel eklemek gerekmiyor. Üç kavşağın anlık kuyruğu, bekleme süresi, doluluğu, hızı, aktif sinyal planının zaman çizelgesi, plan değişiklikleri ve karar gecikmesi görünüyor.

- Soldaki **Koşu** listesi `son` iken en yeni koşuyu gösteriyor. Eski bir koşuyu seçince sağ üstten o saatleri de seçmek gerekiyor.
- Bilgisayarın belleği azsa deneyler sırasında panoyu kapalı tutmak daha iyi, gecikmeyi artırabiliyor.
- Kavşak adları panodaki gizli `kavsak_adi` değişkeninde yazılı. Harita değişirse orası da güncellenmeli (yazılmazsa kavşağın id'si görünür).

## Harita ve kavşaklar

Üç kavşak kullanıyoruz: Cumhuriyet Bulvarı - Hafız Binbaşı Caddesi, Şehit Rafet Karacan Bulvarı ve Turan Güneş Caddesi - Gazanfer Bilge Bulvarı. Aynı güzergah üzerinde art arda geliyorlar.

Ağı baştan üretmek veya başka bir bölge denemek için:

1. `config.yaml` içindeki `harita.bbox` değerini seçtiğiniz bölgeye göre ayarlayın (openstreetmap.org → Dışa Aktar ekranındaki koordinatlar).
2. Haritayı indirip SUMO ağına çevirin (`.osm` dosyası zaten varsa sonuna `--indirme` ekleyin, tekrar indirmez):
   ```bash
   python harita/harita_hazirla.py
   ```
3. Bağlantılı üç kavşağı bulun ve çıkan listeyi `config.yaml` → `kavsaklar` alanına yazın:
   ```bash
   python harita/kavsaklari_listele.py
   ```
4. Sinyal planlarını ve rotaları üretin:
   ```bash
   python harita/plan_uret.py
   python harita/rota_uret.py
   ```
5. Ağı görsel olarak kontrol etmek isterseniz:
   ```bash
   python harita/gorunum_hazirla.py     # binalar, parklar ve kavşak adları (harita değişmediyse gerek yok)
   sumo-gui -c harita/izmit.sumocfg
   ```
   Araçların rengi hızını gösteriyor: kırmızı duruyor, yeşil akıyor. Yakınlaşınca sokak adları okunuyor. Simülasyon gerçek hızda akıyor, hızlandırmak için üstteki Delay kutusuna 100 yazılabilir. Bu pencerede adaptif kontrol çalışmıyor, sadece trafik görünüyor.

> Bilgisayarınızda SUMO yoksa 2-4. adımlar producer konteynerinin içinde de çalışıyor, örnek:
> `docker compose run --rm --no-deps producer python3 /app/harita/harita_hazirla.py`

## Eşik kalibrasyonu

Eşikler haritaya göre değişiyor (şerit sayısı, yol uzunluğu vb.). Önce normal trafiğin medyanını "orta", %85'lik değerini "yuksek" eşiği yapmayı denedik. Bu durumda adaptif kontrol sabitten kötü çıktı: uzun plan normal trafikte kuyruğu büyütüyor, kuyruk büyüyünce de sistem uzun planda kalıyordu. Bu yüzden uzun planlar sadece yol kapasitesine yaklaşınca açılacak şekilde eşikleri yükselttik. Denemeleri deneylerdekinden (1, 2, 3) farklı seed'lerle yaptık.

Normal trafikte eşiklerin ne kadar aşıldığını görmek için:

```bash
python experiments/run_experiments.py --senaryolar normal --modlar sabit --seedler 1
python experiments/esik_oner.py
```

Normal trafikte pencerelerin çoğu "orta" eşiğinin altında kalmalı, "yuksek" eşiği ise neredeyse hiç aşılmamalı. Aşılıyorsa `config.yaml` → `karar.esikler` değerlerini yükseltmek gerekiyor.

## Deneyler

```bash
python experiments/run_experiments.py
```

Bu komut 3 senaryo × 2 kontrol yöntemi × 3 seed = 18 koşu yapıyor. Varsayılan ayarlarla her koşu yaklaşık 8 dakika, deneylerin tamamı ise 2,5 saat civarı sürüyor. Bilgisayarı uyku moduna almayın. Sonuçlar `experiments/sonuclar/` klasörüne yazılıyor:

| Dosya | İçerik |
|---|---|
| `tum_kosular.csv` | her koşunun trafik ve sistem metrikleri |
| `ozet.csv` | senaryo × mod ortalamaları ve standart sapmaları |
| `karsilastirma.csv` / `.md` | sabit ve adaptif kontrol arasındaki yüzde değişim |
| `grafikler/*.png` | karşılaştırma grafikleri |

Kısa bir deneme yapmak için: `python experiments/run_experiments.py --senaryolar normal --seedler 1`

Adil karşılaştırma için iki kontrol yöntemi aynı rota dosyasını, aynı seed'i, aynı simülasyon süresini ve aynı başlangıç planını (`orta`) kullanıyor. Sabit modda da bütün veri hattı çalışıyor. Karar servisi bu modda yoğunluğu hesaplayıp logluyor ama planı değiştirmiyor.

## Senaryolar

| Senaryo | Açıklama |
|---|---|
| `normal` | Normal trafik talebi |
| `ani_talep_artisi` | Normalin 1,2 katı talep, 600-1200. saniyeler arasında ilk kavşaktan son kavşağa doğru saatte 900 araçlık ek akış |
| `kapasite_azalmasi` | Normalin 1,25 katı talep, 500-1300. saniyeler arasında orta kavşağa giren bir şeridin hızı 1.5 m/s'ye düşüyor (kaza veya yol çalışması gibi) |

## Karar mantığı (özet)

- Kuyruk ≥ `orta` veya doluluk ≥ `orta` ise ORTA, `yuksek` eşiklerini geçerse YÜKSEK, diğer durumlarda DÜŞÜK.
- **Hysteresis**: Seviye düşerken eşikler `histerezis_orani` kadar düşürülüyor.
- **Ardışık pencere**: Yükselme için 2, düşme için 3 pencere üst üste aynı sonuç görülmeli.
- **Minimum kontrol aralığı**: Aynı kavşakta iki plan değişikliği arasında en az 90 simülasyon saniyesi olmalı.
- Planlar sadece yeşil sürelerde farklı. Faz sırası aynı olduğu için geçişte mevcut faz korunuyor.

## Ölçülen metrikler

- **Trafik**: bekleme süresi, kuyruk uzunluğu, seyahat süresi, throughput, ortalama hız, duruş sayısı (SUMO tripinfo + producer).
- **Sistem**: uçtan uca gecikme (kaydın SUMO'da üretilmesinden kararın uygulanmasına kadar), Spark'ın işlediği kayıt/sn, producer'ın ürettiği kayıt/sn.

## Sonuçlar

18 koşunun ortalamaları (sabit → adaptif, her değer 3 seed'in ortalaması):

| Senaryo | Bekleme süresi (sn) | Kuyruk (araç) | Duruş sayısı |
|---|---|---|---|
| Normal | 18,20 → 15,35 (-%15,7) | 6,87 → 5,14 (-%25,2) | 1,43 → 1,50 (+%4,6) |
| Ani talep artışı | 31,46 → 30,63 (-%2,6) | 12,48 → 11,43 (-%8,4) | 2,64 → 3,00 (+%13,6) |
| Kapasite azalması | 31,78 → 25,43 (-%20,0) | 11,32 → 8,32 (-%26,5) | 2,49 → 2,38 (-%4,5) |

![Ortalama bekleme süresi](experiments/sonuclar/grafikler/ort_bekleme_suresi.png)
![Ortalama kuyruk uzunluğu](experiments/sonuclar/grafikler/ort_kuyruk.png)

- Adaptif kontrol üç senaryoda da ortalama kuyruğu ve bekleme süresini düşürdü. En büyük fark kapasite azalmasında çıktı.
- Ani talep artışında bekleme süresi farkı küçük. Seed 2'de adaptif kontrol sabitten daha kötü sonuç verdi.
- Normal ve ani talep senaryolarında araçlar adaptif kontrolde biraz daha sık durdu.
- Saatte geçen araç sayısı neredeyse aynı kaldı (en fazla %3 artış).
- Uçtan uca gecikme koşu ortalamalarında 7-10 saniye arasında.

Her durum için sadece 3 seed denedik, bu yüzden sonuçlar bir eğilim gösteriyor, kesin kanıt sayılmaz. Yoğun koşuların bazılarında uzun süre sıkışan araçları SUMO ileri taşıdı (`teleport_sayisi` sütunu). Bütün değerler: [karsilastirma.md](experiments/sonuclar/karsilastirma.md) ve [tum_kosular.csv](experiments/sonuclar/tum_kosular.csv)

## Sorun giderme

- **Producer "Karar servisinin bağlanması bekleniyor" diyip bekliyor**: `docker compose logs decision_service` ile servisin çalıştığını kontrol edin.
- **Grafana'da veri yok**: Spark'ın ilk açılışı biraz sürüyor. `docker compose logs spark` içinde "Spark akışları başladı" yazısını bekleyin.
- **Bellek yetmiyor**: Docker Desktop → Settings → Resources kısmından en az 6 GB RAM verin.
- **Her şeyi sıfırlamak için**: `docker compose down -v` (ClickHouse verileri de silinir).

## Kullanılan veri ve kütüphaneler

- Harita verisi: © OpenStreetMap katkıda bulunanlar (ODbL lisansı)
- [Eclipse SUMO](https://eclipse.dev/sumo/) 1.21 (TraCI, sumolib, randomTrips, netconvert)
- Apache Kafka 3.8, Apache Spark 3.5 (PySpark), ClickHouse 24.8, Grafana 11.3
- Python kütüphaneleri: confluent-kafka, PyYAML, requests, pandas, matplotlib
