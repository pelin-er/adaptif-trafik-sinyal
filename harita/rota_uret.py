"""
Senaryo ve seed'e göre trafik talebi (.rou.xml) üretir.

  - Temel trafik: SUMO'nun randomTrips.py aracıyla rastgele yolculuklar (seed'e bağlı).
  - ani_talep_artisi: üstüne belirli bir yönde ek akış (<flow>) ekleniyor.
  - kapasite_azalmasi: rota tarafında sadece talep çarpanı değişiyor,
    şerit yavaşlatma işini producer simülasyon sırasında yapıyor.

Sabit ve adaptif kontrol AYNI rota dosyalarını kullanıyor, karşılaştırma adil olsun diye.

Kullanım:
    python harita/rota_uret.py
Çıktı: harita/rotalar/<senaryo>_seed<seed>.rou.xml  (+ gerekiyorsa <senaryo>_ek_akis.rou.xml)
"""
import os
import subprocess
import sys

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sumo_home_bul():
    # Önce ortam değişkenine bak, yoksa pip ile kurulan eclipse-sumo paketine bak
    if "SUMO_HOME" in os.environ:
        return os.environ["SUMO_HOME"]
    try:
        import sumo
        return sumo.SUMO_HOME
    except ImportError:
        print("HATA: SUMO_HOME bulunamadı. Bölüm 1'deki kurulum adımlarına bakın.")
        sys.exit(1)


SUMO_HOME = sumo_home_bul()
sys.path.append(os.path.join(SUMO_HOME, "tools"))
import sumolib  # noqa: E402


def rastgele_rota_uret(config, net_dosyasi, cikti, talep_carpani, seed):
    talep = config["talep"]
    periyot = talep["temel_periyot"] / talep_carpani  # çarpan büyüdükçe araçlar daha sık geliyor
    # Üretilen dosyalara bilgisayardaki tam yol yazılmasın diye göreli yol kullanıyoruz
    net_dosyasi = os.path.relpath(net_dosyasi, PROJE_KLASORU)
    cikti = os.path.relpath(cikti, PROJE_KLASORU)
    komut = [
        sys.executable, os.path.join(SUMO_HOME, "tools", "randomTrips.py"),
        "-n", net_dosyasi,
        "-r", cikti,
        "-o", cikti.replace(".rou.xml", ".trips.xml"),
        "--seed", str(seed),
        "--begin", "0",
        "--end", str(config["simulasyon"]["sure"]),
        "--period", str(round(periyot, 3)),
        "--fringe-factor", str(talep["fringe_faktor"]),
        "--min-distance", str(talep["min_mesafe"]),
        "--trip-attributes", 'departLane="best" departSpeed="max"',
        "--validate",
    ]
    subprocess.run(komut, check=True, stdout=subprocess.DEVNULL, cwd=PROJE_KLASORU)


def kavsak_yollari(net, tls_id):
    giren, cikan = set(), set()
    for gelen, giden, _ in net.getTLS(tls_id).getConnections():
        giren.add(gelen.getEdge())
        cikan.add(giden.getEdge())
    return giren, cikan


def ek_akis_yollarini_sec(net, kavsaklar):
    # İlk kavşağa dışarıdan giren en geniş yol -> son kavşaktan dışarı çıkan en geniş yol
    ilk_giren, _ = kavsak_yollari(net, kavsaklar[0])
    _, son_cikan = kavsak_yollari(net, kavsaklar[-1])

    # Diğer seçili kavşaklardan gelen/giden yolları ele (koridorun içindeki yollar değil, dışı lazım)
    ic_yollar = set()
    for k in kavsaklar:
        g, c = kavsak_yollari(net, k)
        if k != kavsaklar[0]:
            ic_yollar |= g
        if k != kavsaklar[-1]:
            ic_yollar |= c

    # Şerit sayısı eşitse id'ye göre sırala ki her çalıştırmada aynı yol seçilsin
    adaylar_giris = sorted([e for e in ilk_giren if e not in ic_yollar], key=lambda e: (-e.getLaneNumber(), e.getID()))
    adaylar_cikis = sorted([e for e in son_cikan if e not in ic_yollar], key=lambda e: (-e.getLaneNumber(), e.getID()))

    for giris in adaylar_giris:
        for cikis in adaylar_cikis:
            yol, _ = net.getShortestPath(giris, cikis)
            if yol:
                return giris.getID(), cikis.getID()
    return None, None


def ek_akis_yaz(dosya, ek, nereden, nereye):
    with open(dosya, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<routes>\n')
        f.write(f'    <flow id="ek_akis" begin="{ek["baslangic"]}" end="{ek["bitis"]}" '
                f'vehsPerHour="{ek["arac_saat"]}" from="{nereden}" to="{nereye}" '
                f'departLane="best" departSpeed="max"/>\n')
        f.write("</routes>\n")


def main():
    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)

    net_dosyasi = os.path.join(PROJE_KLASORU, config["harita"]["net_dosyasi"])
    rota_klasoru = os.path.join(PROJE_KLASORU, config["harita"]["rota_klasoru"])
    os.makedirs(rota_klasoru, exist_ok=True)
    net = sumolib.net.readNet(net_dosyasi)
    kavsaklar = config.get("kavsaklar") or [t.getID() for t in net.getTrafficLights()]

    for senaryo in config["deney"]["senaryolar"]:
        ayar = config["senaryolar"][senaryo]

        for seed in config["deney"]["seedler"]:
            cikti = os.path.join(rota_klasoru, f"{senaryo}_seed{seed}.rou.xml")
            rastgele_rota_uret(config, net_dosyasi, cikti, ayar["talep_carpani"], seed)
            print("Oluşturuldu:", cikti)

        # Ani talep artışı senaryosunda ek akış dosyası
        if "ek_akis" in ayar:
            ek = ayar["ek_akis"]
            nereden, nereye = ek.get("nereden"), ek.get("nereye")
            if not nereden or not nereye:
                nereden, nereye = ek_akis_yollarini_sec(net, kavsaklar)
            if nereden is None:
                print("UYARI: ek akış için uygun yol bulunamadı, config.yaml'da nereden/nereye elle yazın.")
                continue
            ek_dosya = os.path.join(rota_klasoru, f"{senaryo}_ek_akis.rou.xml")
            ek_akis_yaz(ek_dosya, ek, nereden, nereye)
            print(f"Ek akış: {nereden} -> {nereye}, saatte {ek['arac_saat']} araç ({ek_dosya})")


if __name__ == "__main__":
    main()
