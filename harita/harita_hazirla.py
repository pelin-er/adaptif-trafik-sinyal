"""
OpenStreetMap'ten bölgeyi indirip netconvert ile SUMO ağına (.net.xml) çeviren betik.

Kullanım (proje klasöründeyken):
    python harita/harita_hazirla.py            # indir + dönüştür
    python harita/harita_hazirla.py --indirme  # .osm zaten varsa sadece dönüştür

Bölge koordinatları config.yaml içindeki harita.bbox alanından okunuyor.
"""
import argparse
import os
import shutil
import subprocess
import sys
import urllib.request

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def config_oku():
    yol = os.environ.get("CONFIG_YOLU", os.path.join(PROJE_KLASORU, "config.yaml"))
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def osm_indir(bbox, hedef_dosya):
    # Overpass API'nin "map" çağrısı verilen dikdörtgendeki tüm OSM verisini döndürüyor
    min_lon, min_lat, max_lon, max_lat = bbox
    url = f"https://overpass-api.de/api/map?bbox={min_lon},{min_lat},{max_lon},{max_lat}"
    print("OSM verisi indiriliyor:", url)
    os.makedirs(os.path.dirname(hedef_dosya), exist_ok=True)
    istek = urllib.request.Request(url, headers={"User-Agent": "trafik-ogrenci-projesi"})
    with urllib.request.urlopen(istek, timeout=120) as cevap, open(hedef_dosya, "wb") as f:
        f.write(cevap.read())
    print("Kaydedildi:", hedef_dosya, f"({os.path.getsize(hedef_dosya) // 1024} KB)")


def netconvert_calistir(osm_dosyasi, net_dosyasi, bbox):
    if shutil.which("netconvert") is None:
        print("HATA: netconvert bulunamadı. SUMO kurulu mu, PATH ayarlı mı?")
        sys.exit(1)

    # SUMO kullandığı yolları çıktı dosyasının başına yazıyor. Bilgisayardaki tam yol
    # dosyaya girmesin diye proje klasörüne göre göreli yol veriyoruz.
    osm_goreli = os.path.relpath(osm_dosyasi, PROJE_KLASORU)
    net_goreli = os.path.relpath(net_dosyasi, PROJE_KLASORU)

    komut = [
        "netconvert",
        "--osm-files", osm_goreli,
        "-o", net_goreli,
        "--keep-edges.by-vclass", "passenger",  # sadece arabaların kullanabildiği yollar
        # OSM dosyası seçtiğimiz bölgeden büyük olabiliyor, sadece bbox içindeki yolları al
        "--keep-edges.in-geo-boundary", ",".join(str(k) for k in bbox),
        "--remove-edges.isolated",              # hiçbir yere bağlanmayan parçaları at
        "--geometry.remove",
        "--roundabouts.guess",
        "--ramps.guess",
        "--junctions.join",                     # birbirine çok yakın düğümleri birleştir
        "--tls.guess-signals",                  # OSM'deki ışık işaretlerinden kavşak ışığı üret
        # Not: --tls.join kullanmadık, bulvardaki ışıkları birleştirip 333 sn'lik devre üretiyordu
        "--tls.default-type", "static",         # sabit zamanlı planlar
        "--output.street-names",
        "--no-turnarounds",
    ]
    print("netconvert çalışıyor...")
    subprocess.run(komut, check=True, cwd=PROJE_KLASORU)
    print("Ağ dosyası oluştu:", net_dosyasi)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--indirme", action="store_true", help="OSM dosyasını tekrar indirme")
    args = parser.parse_args()

    config = config_oku()
    osm_dosyasi = os.path.join(PROJE_KLASORU, config["harita"]["osm_dosyasi"])
    net_dosyasi = os.path.join(PROJE_KLASORU, config["harita"]["net_dosyasi"])

    if not args.indirme:
        osm_indir(config["harita"]["bbox"], osm_dosyasi)
    netconvert_calistir(osm_dosyasi, net_dosyasi, config["harita"]["bbox"])
    print("\nSıradaki adım: python harita/kavsaklari_listele.py")


if __name__ == "__main__":
    main()
