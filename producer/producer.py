import argparse
import json
import os
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests
import traci
import yaml
from confluent_kafka import Producer

def config_oku():
    yol = os.environ.get("CONFIG_YOLU", os.path.join(os.path.dirname(__file__), "..", "config.yaml"))
    with open(yol, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    # dosya yollarını config.yaml'ın bulunduğu klasöre göre çözeceğiz
    config["_kok"] = os.path.dirname(os.path.abspath(yol))
    return config


def yol(config, goreli_yol):
    return os.path.join(config["_kok"], goreli_yol)


def simdi_ms():
    return int(time.time() * 1000)


def ms_to_str(ms):
    # ClickHouse'un DateTime64 kolonuna yazmak için "2026-12-15 15:20:00.123" formatı (UTC)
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
            timeout=15,
        )
        if cevap.status_code != 200:
            print("ClickHouse hatası:", cevap.text[:300])
    except requests.RequestException as hata:
        print("ClickHouse'a yazılamadı (özet yine de ciktilar/ klasörüne kaydedildi):", hata)

# SUMO tarafı
def sumo_komutu_hazirla(config, senaryo, seed, tripinfo_dosyasi):
    sim = config["simulasyon"]
    rota_klasoru = yol(config, config["harita"]["rota_klasoru"])

    rota_dosyalari = [os.path.join(rota_klasoru, f"{senaryo}_seed{seed}.rou.xml")]
    ek_akis = os.path.join(rota_klasoru, f"{senaryo}_ek_akis.rou.xml")
    if os.path.exists(ek_akis):
        rota_dosyalari.append(ek_akis)

    for dosya in rota_dosyalari:
        if not os.path.exists(dosya):
            print("HATA: rota dosyası yok:", dosya, "-> önce harita/rota_uret.py çalıştırın")
            sys.exit(1)

    return [
        shutil.which("sumo") or "sumo",
        "-n", yol(config, config["harita"]["net_dosyasi"]),
        "-r", ",".join(rota_dosyalari),
        "-a", yol(config, config["harita"]["plan_dosyasi"]),
        "--seed", str(seed),
        "--end", str(sim["sure"]),
        "--step-length", str(sim["adim_suresi"]),
        "--time-to-teleport", str(sim["teleport_suresi"]),
        "--tripinfo-output", tripinfo_dosyasi,
        "--num-clients", "2",        # producer + karar servisi
        "--no-step-log", "true",
        "--no-warnings", "true",
    ]


def kavsak_seritlerini_bul(kavsaklar):
    # Bir kavşağın kontrol ettiği giriş şeritleri 
    seritler = {}
    for kavsak in kavsaklar:
        liste = []
        for serit in traci.trafficlight.getControlledLanes(kavsak):
            if serit not in liste:
                liste.append(serit)
        seritler[kavsak] = liste
    return seritler


def darbogaz_kontrol(config, senaryo, sim_zaman, kavsaklar, durum):
    """kapasite_azalmasi senaryosunda belirli bir zaman aralığında bir şeridi yavaşlatıyoruz."""
    ayar = config["senaryolar"][senaryo].get("darbogaz")
    if not ayar:
        return

    if durum.get("serit") is None:
        # şerit config'te yazmıyorsa orta kavşağın ilk giriş şeridini seçer
        orta_kavsak = kavsaklar[len(kavsaklar) // 2]
        durum["serit"] = ayar.get("serit") or traci.trafficlight.getControlledLanes(orta_kavsak)[0]
        durum["eski_hiz"] = traci.lane.getMaxSpeed(durum["serit"])
        durum["aktif"] = False

    if not durum["aktif"] and ayar["baslangic"] <= sim_zaman < ayar["bitis"]:
        traci.lane.setMaxSpeed(durum["serit"], ayar["yavas_hiz"])
        durum["aktif"] = True
        print(f"[{sim_zaman:.0f}s] Darboğaz başladı: {durum['serit']} hızı {ayar['yavas_hiz']} m/s")
    elif durum["aktif"] and sim_zaman >= ayar["bitis"]:
        traci.lane.setMaxSpeed(durum["serit"], durum["eski_hiz"])
        durum["aktif"] = False
        print(f"[{sim_zaman:.0f}s] Darboğaz bitti: {durum['serit']}")


def tripinfo_ozetle(tripinfo_dosyasi, sim_suresi):
    seyahat, bekleme, durus, zaman_kaybi, hiz = [], [], [], [], []
    for _, eleman in ET.iterparse(tripinfo_dosyasi):
        if eleman.tag != "tripinfo":
            continue
        sure = float(eleman.get("duration"))
        seyahat.append(sure)
        bekleme.append(float(eleman.get("waitingTime")))
        durus.append(int(eleman.get("waitingCount")))
        zaman_kaybi.append(float(eleman.get("timeLoss")))
        if sure > 0:
            hiz.append(float(eleman.get("routeLength")) / sure)
        eleman.clear()

    def ort(liste):
        return round(sum(liste) / len(liste), 3) if liste else 0.0

    return {
        "tamamlanan_arac": len(seyahat),
        "throughput_saat": round(len(seyahat) * 3600 / sim_suresi, 1),
        "ort_seyahat_suresi": ort(seyahat),
        "ort_bekleme_suresi": ort(bekleme),
        "ort_durus_sayisi": ort(durus),
        "ort_zaman_kaybi": ort(zaman_kaybi),
        "ort_hiz": ort(hiz),
    }


# Ana akış
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--senaryo", default=os.environ.get("SENARYO", "normal"))
    parser.add_argument("--mod", default=os.environ.get("MOD", "adaptif"), choices=["sabit", "adaptif"])
    parser.add_argument("--seed", type=int, default=int(os.environ.get("SEED", "1")))
    args = parser.parse_args()

    config = config_oku()
    sim = config["simulasyon"]
    topic = config["kafka"]["ham_veri_topic"]
    port = int(os.environ.get("SUMO_TRACI_PORT", "8813"))

    run_id = f"{args.senaryo}_{args.mod}_s{args.seed}_{datetime.now().strftime('%m%d_%H%M%S')}"
    cikti_klasoru = yol(config, "ciktilar")
    os.makedirs(cikti_klasoru, exist_ok=True)
    tripinfo_dosyasi = os.path.join(cikti_klasoru, f"{run_id}_tripinfo.xml")

    print("=" * 60)
    print(f"Koşu: {run_id}")
    print(f"Senaryo: {args.senaryo} | Mod: {args.mod} | Seed: {args.seed}")
    print("=" * 60)

    kafka = Producer({
        "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "localhost:29092"),
        "client.id": "sumo-producer",
        "linger.ms": 20,  
    })

    # SUMO'yu başlat. 
    komut = sumo_komutu_hazirla(config, args.senaryo, args.seed, tripinfo_dosyasi)
    traci.start(komut, port=port)
    traci.setOrder(1)
    print(f"SUMO başladı (TraCI port {port}). Karar servisinin bağlanması bekleniyor...")

    kavsaklar = config.get("kavsaklar") or list(traci.trafficlight.getIDList())
    seritler = kavsak_seritlerini_bul(kavsaklar)

    # İki modda da aynı planla başlıyoruz
    for kavsak in kavsaklar:
        traci.trafficlight.setProgram(kavsak, sim["baslangic_plani"])

    baslangic_ms = simdi_ms()
    gonderilen = 0
    toplam_kuyruk = 0  
    max_kuyruk = 0
    adim_sayisi = 0
    teleport = 0
    darbogaz_durumu = {}

    while traci.simulation.getTime() < sim["sure"]:
        traci.simulationStep()
        sim_zaman = traci.simulation.getTime()
        adim_sayisi += 1
        teleport += traci.simulation.getStartingTeleportNumber()

        darbogaz_kontrol(config, args.senaryo, sim_zaman, kavsaklar, darbogaz_durumu)

        adim_kuyruk = 0
        for kavsak in kavsaklar:
            aktif_plan = traci.trafficlight.getProgram(kavsak)
            serit_sayisi = len(seritler[kavsak])

            for serit in seritler[kavsak]:
                arac_sayisi = traci.lane.getLastStepVehicleNumber(serit)
                kuyruk = traci.lane.getLastStepHaltingNumber(serit)
                adim_kuyruk += kuyruk

                kayit = {
                    "run_id": run_id,
                    "senaryo": args.senaryo,
                    "mod": args.mod,
                    "seed": args.seed,
                    "sim_zaman": sim_zaman,
                    "kavsak_id": kavsak,
                    "serit_id": serit,
                    "serit_sayisi": serit_sayisi,
                    "aktif_plan": aktif_plan,
                    "arac_sayisi": arac_sayisi,
                    "kuyruk": kuyruk,
                    "bekleme": round(traci.lane.getWaitingTime(serit), 2),   # şeritteki araçların toplam beklemesi
                    # şerit boşken SUMO max hızı döndürüyor, o yüzden araç sayısıyla çarpıp topluyoruz
                    "hiz_toplam": round(traci.lane.getLastStepMeanSpeed(serit) * arac_sayisi, 2),
                    "doluluk": round(traci.lane.getLastStepOccupancy(serit) * 100, 2),  # yüzde
                    "uretim_ts": simdi_ms(),   # uçtan uca gecikme hesabı için üretim anı
                }

                try:
                    kafka.produce(topic, key=kavsak, value=json.dumps(kayit))
                except BufferError:
                    # kuyruk dolduysa biraz bekleyip tekrar dene
                    kafka.poll(0.5)
                    kafka.produce(topic, key=kavsak, value=json.dumps(kayit))
                gonderilen += 1

        toplam_kuyruk += adim_kuyruk
        max_kuyruk = max(max_kuyruk, adim_kuyruk)
        kafka.poll(0)

        if int(sim_zaman) % 100 == 0:
            print(f"[{sim_zaman:.0f}s] gönderilen kayıt: {gonderilen}, ağdaki araç: {traci.vehicle.getIDCount()}")

        # Simülasyonu gerçek zamana yaklaştırmak için bekle 
        time.sleep(sim["adim_bekleme"])

    traci.close()
    kafka.flush(10)
    bitis_ms = simdi_ms()
    gercek_sure = (bitis_ms - baslangic_ms) / 1000

    #Koşu sonu özet metrikler
    sonuc = {
        "zaman": ms_to_str(bitis_ms),
        "baslangic_zaman": ms_to_str(baslangic_ms),
        "bitis_zaman": ms_to_str(bitis_ms),
        "run_id": run_id,
        "senaryo": args.senaryo,
        "mod": args.mod,
        "seed": args.seed,
        "sim_suresi": sim["sure"],
        "ort_kuyruk": round(toplam_kuyruk / max(adim_sayisi, 1), 3),
        "max_kuyruk": max_kuyruk,
        "teleport_sayisi": teleport,
        "gonderilen_kayit": gonderilen,
        "gercek_sure_sn": round(gercek_sure, 1),
        "uretilen_kayit_sn": round(gonderilen / max(gercek_sure, 0.001), 1),
    }
    sonuc.update(tripinfo_ozetle(tripinfo_dosyasi, sim["sure"]))

    with open(os.path.join(cikti_klasoru, f"{run_id}_ozet.json"), "w", encoding="utf-8") as f:
        json.dump(sonuc, f, indent=2, ensure_ascii=False)
    clickhouse_yaz("deney_sonuclari", [sonuc])

    print("\nKoşu bitti. Özet:")
    for anahtar, deger in sonuc.items():
        print(f"  {anahtar:22s}: {deger}")


if __name__ == "__main__":
    main()
