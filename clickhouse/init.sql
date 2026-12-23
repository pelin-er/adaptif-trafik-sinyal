CREATE DATABASE IF NOT EXISTS trafik;

-- 1) Ham veri: producer'ın her adımda her şerit için gönderdiği kayıt (Spark buraya yazıyor)
CREATE TABLE IF NOT EXISTS trafik.ham_veri
(
    zaman          DateTime64(3, 'UTC'),   -- kaydın üretildiği an
    uretim_ts      Int64,                  -- aynı an, milisaniye olarak (gecikme hesabı için)
    run_id         String,
    senaryo        LowCardinality(String),
    mod            LowCardinality(String),
    seed           UInt16,
    sim_zaman      Float32,
    kavsak_id      LowCardinality(String),
    serit_id       String,
    serit_sayisi   UInt16,
    aktif_plan     LowCardinality(String),
    arac_sayisi    UInt16,
    kuyruk         UInt16,
    bekleme        Float32,
    hiz_toplam     Float32,
    doluluk        Float32
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(zaman)
ORDER BY (run_id, kavsak_id, zaman);

-- 2) Spark'ın pencere sonuçları 
CREATE TABLE IF NOT EXISTS trafik.kavsak_metrikleri
(
    zaman              DateTime64(3, 'UTC'),   -- Spark'ın yazdığı an
    pencere_baslangic  DateTime64(3, 'UTC'),
    pencere_bitis      DateTime64(3, 'UTC'),
    run_id             String,
    senaryo            LowCardinality(String),
    mod                LowCardinality(String),
    kavsak_id          LowCardinality(String),
    ort_kuyruk         Float32,
    ort_bekleme        Float32,
    ort_hiz            Float32,
    ort_doluluk        Float32,
    kayit_sayisi       UInt32,
    sim_baslangic      Float32,
    sim_bitis          Float32,
    son_uretim_ts      Int64,
    spark_ts           Int64
)
ENGINE = MergeTree
ORDER BY (run_id, kavsak_id, pencere_baslangic);

-- 3) Karar servisinin her pencere için verdiği karar + uçtan uca gecikme
CREATE TABLE IF NOT EXISTS trafik.karar_loglari
(
    zaman              DateTime64(3, 'UTC'),
    run_id             String,
    senaryo            LowCardinality(String),
    mod                LowCardinality(String),
    kavsak_id          LowCardinality(String),
    sim_zaman          Float32,
    ort_kuyruk         Float32,
    ort_doluluk        Float32,
    ort_bekleme        Float32,
    hesaplanan_seviye  LowCardinality(String),  -- bu pencerede hesaplanan seviye
    aktif_seviye       LowCardinality(String),  -- şu an uygulanan seviye
    aktif_plan         LowCardinality(String),
    onceki_plan        LowCardinality(String),
    plan_degisti       UInt8,                   -- 1 ise bu pencerede plan değişti
    aciklama           String,
    son_uretim_ts      Int64,                   -- SUMO'da üretilme (ms)
    spark_ts           Int64,                   -- Spark'tan çıkış (ms)
    karar_ts           Int64,                   -- kararın verilip uygulandığı an (ms)
    gecikme_ms         Int64,                   -- uçtan uca: karar_ts - son_uretim_ts
    spark_gecikme_ms   Int64                    -- sadece SUMO -> Spark kısmı
)
ENGINE = MergeTree
ORDER BY (run_id, kavsak_id, zaman);

-- 4) Sistem metrikleri: Spark'ın işlediği kayıt/sn
CREATE TABLE IF NOT EXISTS trafik.sistem_metrikleri
(
    zaman          DateTime('UTC'),
    kaynak         LowCardinality(String),
    batch_id       UInt64,
    kayit_sayisi   UInt32,
    sure_sn        Float32,
    kayit_per_sn   Float32
)
ENGINE = MergeTree
ORDER BY zaman;

-- 5) Her koşunun sonunda producer'ın yazdığı özet
CREATE TABLE IF NOT EXISTS trafik.deney_sonuclari
(
    zaman               DateTime64(3, 'UTC'),
    baslangic_zaman     DateTime64(3, 'UTC'),
    bitis_zaman         DateTime64(3, 'UTC'),
    run_id              String,
    senaryo             LowCardinality(String),
    mod                 LowCardinality(String),
    seed                UInt16,
    sim_suresi          UInt32,
    tamamlanan_arac     UInt32,
    throughput_saat     Float32,   -- saatte kavşak ağından çıkan araç
    ort_seyahat_suresi  Float32,   -- sn
    ort_bekleme_suresi  Float32,   -- sn
    ort_durus_sayisi    Float32,
    ort_zaman_kaybi     Float32,   -- sn
    ort_hiz             Float32,   -- m/s
    ort_kuyruk          Float32,   -- kontrol edilen kavşaklardaki toplam kuyruk ortalaması
    max_kuyruk          UInt32,
    teleport_sayisi     UInt32,
    gonderilen_kayit    UInt64,
    gercek_sure_sn      Float32,
    uretilen_kayit_sn   Float32
)
ENGINE = MergeTree
ORDER BY (senaryo, mod, seed, zaman);
