#Spark Structured Streaming - pencereli kavşak metrikleri

import json
import os
import time

import requests
import yaml
from confluent_kafka.admin import AdminClient, NewTopic
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (DoubleType, IntegerType, LongType, StringType,
                               StructField, StructType)

KAFKA = os.environ.get("KAFKA_BOOTSTRAP", "localhost:29092")

# Producer'dan gelen JSON'un şeması
HAM_SEMA = StructType([
    StructField("run_id", StringType()),
    StructField("senaryo", StringType()),
    StructField("mod", StringType()),
    StructField("seed", IntegerType()),
    StructField("sim_zaman", DoubleType()),
    StructField("kavsak_id", StringType()),
    StructField("serit_id", StringType()),
    StructField("serit_sayisi", IntegerType()),
    StructField("aktif_plan", StringType()),
    StructField("arac_sayisi", IntegerType()),
    StructField("kuyruk", IntegerType()),
    StructField("bekleme", DoubleType()),
    StructField("hiz_toplam", DoubleType()),
    StructField("doluluk", DoubleType()),
    StructField("uretim_ts", LongType()),
])

ZAMAN_FORMATI = "yyyy-MM-dd HH:mm:ss.SSS"


def config_oku():
    yol = os.environ.get("CONFIG_YOLU", os.path.join(os.path.dirname(__file__), "..", "config.yaml"))
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def simdi_ms():
    return int(time.time() * 1000)


def clickhouse_yaz_json(tablo, json_satirlar):
    """json_satirlar: her biri bir JSON string olan liste (DataFrame.toJSON() çıktısı)."""
    if not json_satirlar:
        return
    url = f"http://{os.environ.get('CLICKHOUSE_HOST', 'localhost')}:{os.environ.get('CLICKHOUSE_HTTP_PORT', '8123')}/"
    sorgu = f"INSERT INTO {os.environ.get('CLICKHOUSE_DB', 'trafik')}.{tablo} FORMAT JSONEachRow"
    try:
        cevap = requests.post(
            url,
            params={"query": sorgu, "input_format_skip_unknown_fields": 1},
            data="\n".join(json_satirlar).encode("utf-8"),
            auth=(os.environ.get("CLICKHOUSE_USER", "default"), os.environ.get("CLICKHOUSE_PASSWORD", "")),
            timeout=15,
        )
        if cevap.status_code != 200:
            print(f"ClickHouse hatası ({tablo}):", cevap.text[:300])
    except requests.RequestException as hata:
        print(f"ClickHouse'a yazılamadı ({tablo}):", hata)


def topiclari_olustur(config):
    # Topic'ler yoksa baştan oluşturuyoruz ki Spark ve karar servisi hata vermesin
    admin = AdminClient({"bootstrap.servers": KAFKA})
    mevcut = admin.list_topics(timeout=10).topics
    yeni = [NewTopic(t, num_partitions=3, replication_factor=1)
            for t in (config["kafka"]["ham_veri_topic"], config["kafka"]["metrik_topic"]) if t not in mevcut]
    if yeni:
        for topic, sonuc in admin.create_topics(yeni).items():
            try:
                sonuc.result()
                print("Topic oluşturuldu:", topic)
            except Exception as hata:
                print("Topic oluşturulamadı:", topic, hata)


# Hesaplama kısmı 
def ham_veriyi_ayristir(kafka_df):
    return (kafka_df
            .select(F.from_json(F.col("value").cast("string"), HAM_SEMA).alias("v"))
            .select("v.*")
            .withColumn("olay_zamani", (F.col("uretim_ts") / 1000).cast("timestamp")))


def metrikleri_hesapla(veri, pencere, watermark):
    return (veri
            .withWatermark("olay_zamani", watermark)
            .groupBy(F.window("olay_zamani", pencere), "run_id", "senaryo", "mod", "kavsak_id")
            .agg(
                # Her kayıt bir şerit. Şerit ortalaması * şerit sayısı = kavşaktaki toplam kuyruk (ortalama)
                (F.avg("kuyruk") * F.max("serit_sayisi")).alias("ort_kuyruk"),
                # bekleme şeritteki araçların toplam beklemesi -> araç başına ortalama
                (F.sum("bekleme") / F.greatest(F.sum("arac_sayisi"), F.lit(1))).alias("ort_bekleme"),
                (F.sum("hiz_toplam") / F.greatest(F.sum("arac_sayisi"), F.lit(1))).alias("ort_hiz"),
                F.avg("doluluk").alias("ort_doluluk"),
                F.count("*").alias("kayit_sayisi"),
                F.min("sim_zaman").alias("sim_baslangic"),
                F.max("sim_zaman").alias("sim_bitis"),
                F.max("uretim_ts").alias("son_uretim_ts"),  # gecikme hesabı için penceredeki en son kayıt
            )
            .select(
                F.date_format("window.start", ZAMAN_FORMATI).alias("pencere_baslangic"),
                F.date_format("window.end", ZAMAN_FORMATI).alias("pencere_bitis"),
                "run_id", "senaryo", "mod", "kavsak_id",
                F.round("ort_kuyruk", 3).alias("ort_kuyruk"),
                F.round("ort_bekleme", 3).alias("ort_bekleme"),
                F.round("ort_hiz", 3).alias("ort_hiz"),
                F.round("ort_doluluk", 3).alias("ort_doluluk"),
                "kayit_sayisi", "sim_baslangic", "sim_bitis", "son_uretim_ts",
            ))

# Her micro-batch'te çalışan fonksiyonlar
def metrik_batch_yaz(config):
    metrik_topic = config["kafka"]["metrik_topic"]

    def isle(batch_df, batch_id):
        if batch_df.isEmpty():
            return
        # Spark'ın sonucu ürettiği an 
        spark_ts = simdi_ms()
        sonuc = batch_df.withColumn("spark_ts", F.lit(spark_ts)).cache()

        # 1) Kafka'ya yaz -> karar servisi okuyacak
        (sonuc.select(F.col("kavsak_id").alias("key"), F.to_json(F.struct("*")).alias("value"))
         .write.format("kafka")
         .option("kafka.bootstrap.servers", KAFKA)
         .option("topic", metrik_topic)
         .save())

        # 2) ClickHouse'a yaz -> Grafana ve deney analizi için
        satirlar = (sonuc.withColumn("zaman", F.date_format(F.current_timestamp(), ZAMAN_FORMATI))
                    .toJSON().collect())
        clickhouse_yaz_json("kavsak_metrikleri", satirlar)
        print(f"[metrik batch {batch_id}] {len(satirlar)} pencere sonucu yazıldı")
        sonuc.unpersist()

    return isle


onceki_batch_zamani = {"ms": None}


def ham_batch_yaz(batch_df, batch_id):
    """Ham kayıtları ClickHouse'a atar ve işlenen kayıt/sn değerini hesaplar."""
    simdi = simdi_ms()
    satirlar = (batch_df
                .withColumn("zaman", F.date_format("olay_zamani", ZAMAN_FORMATI))
                .drop("olay_zamani")
                .toJSON().collect())
    kayit_sayisi = len(satirlar)
    clickhouse_yaz_json("ham_veri", satirlar)

    # kayıt/sn = bu batch'teki kayıt sayısı / önceki batch'ten bu yana geçen süre
    if onceki_batch_zamani["ms"] is not None and kayit_sayisi > 0:
        sure_sn = max((simdi - onceki_batch_zamani["ms"]) / 1000, 0.001)
        sistem = {
            "zaman": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(simdi / 1000)),
            "kaynak": "spark_ham",
            "batch_id": batch_id,
            "kayit_sayisi": kayit_sayisi,
            "sure_sn": round(sure_sn, 3),
            "kayit_per_sn": round(kayit_sayisi / sure_sn, 1),
        }
        clickhouse_yaz_json("sistem_metrikleri", [json.dumps(sistem)])
    onceki_batch_zamani["ms"] = simdi


# Ana akış
def main():
    config = config_oku()
    spark_ayar = config["spark"]
    topiclari_olustur(config)

    spark = (SparkSession.builder
             .appName("trafik-pencereli-metrikler")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")  # tek makine, az partition yeterli
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    kafka_df = (spark.readStream.format("kafka")
                .option("kafka.bootstrap.servers", KAFKA)
                .option("subscribe", config["kafka"]["ham_veri_topic"])
                .option("startingOffsets", "latest")
                .option("failOnDataLoss", "false")
                .load())

    veri = ham_veriyi_ayristir(kafka_df)
    metrikler = metrikleri_hesapla(veri, spark_ayar["pencere_suresi"], spark_ayar["watermark"])
    checkpoint = spark_ayar["checkpoint_klasoru"]

    # Sorgu 1: pencereli metrikler 
    (metrikler.writeStream
     .outputMode("append")
     .foreachBatch(metrik_batch_yaz(config))
     .option("checkpointLocation", f"{checkpoint}/metrikler")
     .trigger(processingTime=spark_ayar["tetikleme_araligi"])
     .start())

    # Sorgu 2: ham veriyi ClickHouse'a kaydet + kayıt/sn ölçümü
    (veri.writeStream
     .foreachBatch(ham_batch_yaz)
     .option("checkpointLocation", f"{checkpoint}/ham")
     .trigger(processingTime=spark_ayar["tetikleme_araligi"])
     .start())

    print("Spark akışları başladı. Kafka:", KAFKA)
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
