"""
Ağdaki trafik ışıklarını listeler ve birbirine yakın/bağlantılı 3 kavşak önerir.
Çıkan id'leri config.yaml içindeki "kavsaklar" listesine yazıyoruz.

Kullanım:
    python harita/kavsaklari_listele.py
    python harita/kavsaklari_listele.py --max-mesafe 600
"""
import argparse
import os
import sys

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# sumolib SUMO ile birlikte geliyor; SUMO_HOME ayarlıysa oradan bulalım
if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import sumolib  # noqa: E402


def kavsak_bilgileri(net):
    # Her trafik ışığı için: giren yollar, çıkan yollar, kontrol edilen şerit sayısı
    bilgiler = {}
    for tls in net.getTrafficLights():
        giren = set()
        cikan = set()
        seritler = set()
        for gelen_serit, giden_serit, _ in tls.getConnections():
            giren.add(gelen_serit.getEdge())
            cikan.add(giden_serit.getEdge())
            seritler.add(gelen_serit.getID())
        bilgiler[tls.getID()] = {"giren": giren, "cikan": cikan, "serit_sayisi": len(seritler)}
    return bilgiler


def kavsaklar_arasi_mesafe(net, bilgi_a, bilgi_b):
    # A'dan çıkan bir yoldan B'ye giren bir yola en kısa yol uzunluğu
    en_kisa = None
    for cikis in bilgi_a["cikan"]:
        for giris in bilgi_b["giren"]:
            yol, uzunluk = net.getShortestPath(cikis, giris)
            if yol is not None and (en_kisa is None or uzunluk < en_kisa):
                en_kisa = uzunluk
    return en_kisa


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-mesafe", type=float, default=500, help="komşu sayılacak en uzak mesafe (m)")
    args = parser.parse_args()

    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)
    net = sumolib.net.readNet(os.path.join(PROJE_KLASORU, config["harita"]["net_dosyasi"]))

    bilgiler = kavsak_bilgileri(net)
    print(f"Ağda {len(bilgiler)} trafik ışığı var.\n")
    for tls_id, b in bilgiler.items():
        print(f"  {tls_id:35s} giren yol: {len(b['giren'])}  kontrol edilen şerit: {b['serit_sayisi']}")

    # Tek girişli ışıklar genelde yaya geçidi, kontrol edilecek kavşak olarak önermiyoruz
    bilgiler = {t: b for t, b in bilgiler.items() if len(b["giren"]) >= 2}

    # Komşuluk: A'dan B'ye max_mesafe içinde gidilebiliyorsa A -> B bağlı
    komsular = {t: [] for t in bilgiler}
    for a in bilgiler:
        for b in bilgiler:
            if a == b:
                continue
            mesafe = kavsaklar_arasi_mesafe(net, bilgiler[a], bilgiler[b])
            if mesafe is not None and mesafe <= args.max_mesafe:
                komsular[a].append((b, mesafe))

    # A -> B -> C şeklinde art arda bağlı 3 kavşak arıyoruz.
    # Birbirine en yakın olan üçlüyü seçiyoruz (eşitlikte şerit sayısı çok olan kazanır).
    en_iyi = None
    for a in komsular:
        for b, mesafe_ab in komsular[a]:
            for c, mesafe_bc in komsular[b]:
                if c == a:
                    continue
                toplam_mesafe = mesafe_ab + mesafe_bc
                toplam_serit = sum(bilgiler[k]["serit_sayisi"] for k in (a, b, c))
                puan = (toplam_mesafe, -toplam_serit)  # küçük puan daha iyi
                if en_iyi is None or puan < en_iyi[0]:
                    en_iyi = (puan, [a, b, c])

    print()
    if en_iyi is None:
        print("Birbirine bağlı 3 kavşak bulunamadı. bbox'ı büyütmeyi veya --max-mesafe'yi artırmayı deneyin.")
    else:
        print("Önerilen bağlantılı kavşaklar (sırasıyla A -> B -> C):")
        print("  kavsaklar:", en_iyi[1])
        print("Bunu config.yaml içine yazın, sonra: python harita/plan_uret.py")


if __name__ == "__main__":
    main()
