#Karar Servisi

import json
import os
import time
from datetime import datetime, timezone

import requests
import traci
import yaml
from confluent_kafka import Consumer

SEVIYE_SIRASI = {"DUSUK": 0, "ORTA": 1, "YUKSEK": 2}

def config_oku():
    yol = os.environ.get("CONFIG_YOLU", os.path.join(os.path.dirname(__file__), "..", "config.yaml"))
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def simdi_ms():
    return int(time.time() * 1000)


def ms_to_str(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def clickhouse_yaz(tablo, satirlar):
    if not satirlar:
        return
    url = f"http://{os.environ.get('CLICKHOUSE_HOST', 'localhost')}:{os.environ.get('CLICKHOUSE_HTTP_PORT', '8123')}/"
    sorgu = f"INSERT INTO {os.environ.get('CLICKHOUSE_DB', 'trafik')}.{tablo} FORMAT JSONEachRow"
    veri = "\n".join(json.dumps(s, ensure_ascii=False) for s in satirlar)
    try:
        cevap = requests.post(
            url,
            params={"query": sorgu},
            data=veri.encode("utf-8"),
            auth=(os.environ.get("CLICKHOUSE_USER", "default"), os.environ.get("CLICKHOUSE_PASSWORD", "")),
            timeout=10,
        )
        if cevap.status_code != 200:
            print("ClickHouse hatası:", cevap.text[:300])
    except requests.RequestException as hata:
        print("ClickHouse'a yazılamadı:", hata)


# Eşik kuralları
def ham_seviye(kuyruk, doluluk, esikler, carpan=1.0):
    """Eşiklere göre seviye. carpan < 1 ise eşikler düşürülmüş olur (hysteresis için)."""
    if kuyruk >= esikler["kuyruk"]["yuksek"] * carpan or doluluk >= esikler["doluluk"]["yuksek"] * carpan:
        return "YUKSEK"
    if kuyruk >= esikler["kuyruk"]["orta"] * carpan or doluluk >= esikler["doluluk"]["orta"] * carpan:
        return "ORTA"
    return "DUSUK"


def seviye_belirle(kuyruk, doluluk, mevcut_seviye, karar_ayar):
    """
    Hysteresis'li seviye hesabı:
      - Yukarı çıkarken normal eşikler kullanılır.
      - Aşağı inerken eşikler (1 - histerezis_orani) ile çarpılıp düşürülür.
        Yani değer eşiğin biraz altına inmeden seviye düşmez.
    """
    esikler = karar_ayar["esikler"]
    yukari = ham_seviye(kuyruk, doluluk, esikler)
    if SEVIYE_SIRASI[yukari] >= SEVIYE_SIRASI[mevcut_seviye]:
        return yukari

    asagi = ham_seviye(kuyruk, doluluk, esikler, carpan=1 - karar_ayar["histerezis_orani"])
    if SEVIYE_SIRASI[asagi] < SEVIYE_SIRASI[mevcut_seviye]:
        return asagi
    return mevcut_seviye


def yeni_kavsak_durumu(baslangic_seviye):
    return {
        "aktif_seviye": baslangic_seviye,  # şu an uygulanan planın seviyesi
        "aday_seviye": baslangic_seviye,   # üst üste görülen seviye
        "aday_sayac": 0,                   # aday seviye kaç penceredir görülüyor
        "son_degisim": -1e9,               # son plan değişikliğinin simülasyon zamanı
    }


def plani_degistir(kavsak, yeni_plan):
    # Planlar sadece faz sürelerinde farklı, faz sırası aynı.
    # O yüzden faz indeksini koruyarak geçiyoruz, ışıklar aniden başka renge atlamıyor.
    faz = traci.trafficlight.getPhase(kavsak)
    traci.trafficlight.setProgram(kavsak, yeni_plan)
    traci.trafficlight.setPhase(kavsak, faz)


def metrik_isle(metrik, durumlar, karar_ayar, sim_zaman):
    """Bir pencere sonucunu değerlendirir, gerekirse planı değiştirir, log satırı döndürür."""
    kavsak = metrik["kavsak_id"]
    durum = durumlar[kavsak]
    kuyruk = metrik["ort_kuyruk"]
    doluluk = metrik["ort_doluluk"]

    hesaplanan = seviye_belirle(kuyruk, doluluk, durum["aktif_seviye"], karar_ayar)

    # Ardışık pencere sayacı
    if hesaplanan == durum["aday_seviye"]:
        durum["aday_sayac"] += 1
    else:
        durum["aday_seviye"] = hesaplanan
        durum["aday_sayac"] = 1

    yukselis = SEVIYE_SIRASI[durum["aday_seviye"]] > SEVIYE_SIRASI[durum["aktif_seviye"]]
    gereken = karar_ayar["ardisik_pencere_artis"] if yukselis else karar_ayar["ardisik_pencere_azalis"]
    gecen_sure = sim_zaman - durum["son_degisim"]

    onceki_plan = karar_ayar["seviye_plan"][durum["aktif_seviye"]]
    plan_degisti = 0
    aciklama = "seviye ayni"

    if durum["aday_seviye"] != durum["aktif_seviye"]:
        if durum["aday_sayac"] < gereken:
            aciklama = f"bekleniyor ({durum['aday_sayac']}/{gereken} pencere)"
        elif gecen_sure < karar_ayar["min_kontrol_araligi"]:
            aciklama = f"min aralik dolmadi ({gecen_sure:.0f}s)"
        elif metrik["mod"] != "adaptif":
            aciklama = "sabit mod: plan degistirilmedi"
        else:
            yeni_plan = karar_ayar["seviye_plan"][durum["aday_seviye"]]
            plani_degistir(kavsak, yeni_plan)
            aciklama = f"{onceki_plan} -> {yeni_plan}"
            durum["aktif_seviye"] = durum["aday_seviye"]
            durum["son_degisim"] = sim_zaman
            plan_degisti = 1
            print(f"[{sim_zaman:.0f}s] {kavsak}: PLAN DEGISTI {aciklama} (kuyruk={kuyruk:.1f}, doluluk={doluluk:.1f})")

    karar_ts = simdi_ms()
    return {
        "zaman": ms_to_str(karar_ts),
        "run_id": metrik["run_id"],
        "senaryo": metrik["senaryo"],
        "mod": metrik["mod"],
        "kavsak_id": kavsak,
        "sim_zaman": sim_zaman,
        "ort_kuyruk": kuyruk,
        "ort_doluluk": doluluk,
        "ort_bekleme": metrik["ort_bekleme"],
        "hesaplanan_seviye": hesaplanan,
        "aktif_seviye": durum["aktif_seviye"],
        "aktif_plan": karar_ayar["seviye_plan"][durum["aktif_seviye"]],
        "onceki_plan": onceki_plan,
        "plan_degisti": plan_degisti,
        "aciklama": aciklama,
        "son_uretim_ts": metrik["son_uretim_ts"],
        "spark_ts": metrik["spark_ts"],
        "karar_ts": karar_ts,
        # uçtan uca gecikme: penceredeki son kaydın SUMO'da üretildiği an -> kararın uygulandığı an
        "gecikme_ms": karar_ts - metrik["son_uretim_ts"],
        "spark_gecikme_ms": metrik["spark_ts"] - metrik["son_uretim_ts"],
    }


# SUMO bağlantısı ve ana döngü
def sumo_baglan(host, port):
    """Producer SUMO'yu açana kadar bağlanmayı denemeye devam ediyoruz."""
    print(f"SUMO bekleniyor ({host}:{port})...")
    while True:
        try:
            traci.init(port=port, host=host, numRetries=0)
            traci.setOrder(2)  # producer 1. istemci, biz 2.
            print("SUMO'ya bağlanıldı.")
            return
        except Exception:
            time.sleep(1)


def bir_kosuyu_yonet(consumer, config):
    karar_ayar = config["karar"]
    plan_seviye = {plan: seviye for seviye, plan in karar_ayar["seviye_plan"].items()}
    baslangic_seviye = plan_seviye.get(config["simulasyon"]["baslangic_plani"], "ORTA")

    kavsaklar = config.get("kavsaklar") or list(traci.trafficlight.getIDList())
    durumlar = {k: yeni_kavsak_durumu(baslangic_seviye) for k in kavsaklar}
    baglanti_ts = simdi_ms()
    log_tamponu = []

    sim_suresi = config["simulasyon"]["sure"]
    try:
        while traci.simulation.getTime() < sim_suresi:
            traci.simulationStep()  
            sim_zaman = traci.simulation.getTime()

            # Bu adımda gelen tüm pencere sonuçlarını işle
            while True:
                mesaj = consumer.poll(0)
                if mesaj is None:
                    break
                if mesaj.error():
                    continue
                metrik = json.loads(mesaj.value())
                # Önceki koşudan kalan geç pencereleri atla
                if metrik["son_uretim_ts"] < baglanti_ts or metrik["kavsak_id"] not in durumlar:
                    continue
                log_tamponu.append(metrik_isle(metrik, durumlar, karar_ayar, sim_zaman))

            # ClickHouse'a her seferinde değil, birkaç satır birikince yaz
            if len(log_tamponu) >= len(kavsaklar):
                clickhouse_yaz("karar_loglari", log_tamponu)
                log_tamponu = []
    finally:
        # koşu bitince elde kalan logları da yaz
        clickhouse_yaz("karar_loglari", log_tamponu)


def main():
    config = config_oku()
    host = os.environ.get("SUMO_HOST", "producer")
    port = int(os.environ.get("SUMO_TRACI_PORT", "8813"))

    consumer = Consumer({
        "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "localhost:29092"),
        "group.id": config["kafka"]["karar_grubu"],
        "auto.offset.reset": "latest",   # sadece yeni gelen pencereler önemli
    })
    consumer.subscribe([config["kafka"]["metrik_topic"]])
    print("Karar servisi başladı. Topic:", config["kafka"]["metrik_topic"])

    while True:
        sumo_baglan(host, port)
        try:
            bir_kosuyu_yonet(consumer, config)
            print("Koşu bitti. Sonraki koşu bekleniyor.\n")
        except traci.exceptions.FatalTraCIError:
            print("SUMO bağlantısı koptu. Sonraki koşu bekleniyor.\n")
        try:
            traci.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
