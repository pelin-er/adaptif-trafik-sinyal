"""
Gerçek haritayı indirmeden önce sistemi denemek için küçük bir test ağı üretir:
yan yana 3 sinyalize kavşak (A0 - B0 - C0), her kavşakta 4 kol, 2 şeritli yollar.

Raporda/deneylerde GERÇEK OSM haritası kullanılacak, bu sadece hızlı deneme için.

Kullanım:
    python harita/test_agi_olustur.py
"""
import os
import subprocess

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)
    net_dosyasi = os.path.join(PROJE_KLASORU, config["harita"]["net_dosyasi"])

    komut = [
        "netgenerate", "--grid",
        "--grid.x-number", "3",        # yatayda 3 kavşak
        "--grid.y-number", "1",
        "--grid.x-length", "250",      # kavşaklar arası 250 m
        "--grid.attach-length", "250", # her kavşağa dışarıdan gelen kollar
        "--default.lanenumber", "2",
        "--default.speed", "13.89",    # 50 km/s
        "--default-junction-type", "traffic_light",
        "--tls.default-type", "static",
        "--no-turnarounds",
        "-o", net_dosyasi,
    ]
    subprocess.run(komut, check=True)
    print("Test ağı oluştu:", net_dosyasi)
    print("config.yaml içine şunu yazabilirsiniz -> kavsaklar: [A0, B0, C0]")


if __name__ == "__main__":
    main()
