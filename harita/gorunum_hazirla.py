"""
Haritanın sumo-gui'deki görünümünü hazırlayan betik (sadece görsel, sonuçları etkilemiyor).

  - OSM dosyasındaki binaları ve parkları harita/gorunum/binalar.add.xml dosyasına çeviriyor.
  - Kontrol ettiğimiz üç kavşağın adını harita/gorunum/kavsak_adlari.add.xml dosyasına yazıyor.

Kullanım (proje klasöründeyken, önce harita_hazirla.py çalışmış olmalı):
    python harita/gorunum_hazirla.py
    sumo-gui -c harita/izmit.sumocfg
"""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GORUNUM = "harita/gorunum"

# config.yaml'daki kavşaklarla aynı sırada
KAVSAK_ADLARI = ["Cumhuriyet Blv.", "Ş. Rafet Karacan Blv.", "Turan Güneş Cad."]


def yol(goreli):
    return os.path.join(PROJE_KLASORU, goreli)


def binalari_cevir(osm_dosyasi, net_dosyasi):
    if not os.path.exists(yol(osm_dosyasi)):
        print("HATA:", osm_dosyasi, "yok, önce harita/harita_hazirla.py çalıştırın")
        sys.exit(1)

    # Yolların bittiği yerde binalar da bitmesin diye sınırı 100 m genişletiyoruz
    sinir = ET.parse(yol(net_dosyasi)).getroot().find("location").get("convBoundary")
    x1, y1, x2, y2 = [float(d) for d in sinir.split(",")]
    sinir = f"{x1 - 100},{y1 - 100},{x2 + 100},{y2 + 100}"

    subprocess.run([
        "polyconvert",
        "--net-file", net_dosyasi,
        "--osm-files", osm_dosyasi,
        "--type-file", f"{GORUNUM}/renkler.typ.xml",
        "--discard",                      # renkler dosyasında olmayanları atla
        "--prune.boundary", sinir,
        "-o", f"{GORUNUM}/binalar.add.xml",
    ], check=True, cwd=PROJE_KLASORU)

    # Tek noktalık kayıtlar (poi) haritada sadece numara olarak görünüyor, onları siliyoruz
    with open(yol(f"{GORUNUM}/binalar.add.xml"), encoding="utf-8") as f:
        satirlar = [s for s in f if "<poi " not in s]
    with open(yol(f"{GORUNUM}/binalar.add.xml"), "w", encoding="utf-8") as f:
        f.writelines(satirlar)


def kavsak_adlarini_yaz(kavsaklar, net_dosyasi):
    konumlar = {j.get("id"): (j.get("x"), j.get("y"))
                for j in ET.parse(yol(net_dosyasi)).getroot().iter("junction")}
    satirlar = ['<?xml version="1.0" encoding="UTF-8"?>', "<additional>"]
    # id içinde boşluk olamadığı için görünen adı "type" alanına yazıyoruz
    for i, (kavsak, ad) in enumerate(zip(kavsaklar, KAVSAK_ADLARI), start=1):
        x, y = konumlar[kavsak]
        satirlar.append(f'    <poi id="kavsak_{i}" type="{ad}" color="220,50,47" layer="10" x="{x}" y="{y}"/>')

    # Birden fazla plan yüklenince SUMO sonuncuyu (yuksek) açıyor. Deneylerdeki gibi "orta" ile başlasın.
    satirlar.append('    <WAUT id="baslangic" refTime="0" startProg="orta"/>')
    for kavsak in kavsaklar:
        satirlar.append(f'    <wautJunction wautID="baslangic" junctionID="{kavsak}"/>')

    satirlar.append("</additional>")
    with open(yol(f"{GORUNUM}/kavsak_adlari.add.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(satirlar) + "\n")


def main():
    with open(yol("config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)
    net_dosyasi = config["harita"]["net_dosyasi"]

    binalari_cevir(config["harita"]["osm_dosyasi"], net_dosyasi)
    kavsak_adlarini_yaz(config["kavsaklar"], net_dosyasi)
    print("Görünüm dosyaları hazır. Açmak için: sumo-gui -c harita/izmit.sumocfg")


if __name__ == "__main__":
    main()
