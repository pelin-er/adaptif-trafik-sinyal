"""
Her kavşak için alternatif sinyal planları (tlLogic) üretir: dusuk / orta / yuksek.

Mantık:
  - netconvert'in ürettiği varsayılan planı (programID="0") alıyoruz.
  - Sadece YEŞİL fazların süresini config.yaml'daki çarpanla ölçekliyoruz.
  - Sarı ve kırmızı fazlar aynı kalıyor, faz sırası ve ışık durumları (state) değişmiyor.
  Faz yapısı aynı kaldığı için karar servisi planlar arasında güvenle geçiş yapabiliyor.

Kullanım:
    python harita/plan_uret.py
Çıktı: harita/planlar.add.xml
"""
import os
import sys

import yaml

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import sumolib  # noqa: E402


def yesil_faz_mi(state):
    # İçinde yeşil (G/g) olup sarı (y) olmayan fazları yeşil faz sayıyoruz
    return ("G" in state or "g" in state) and "y" not in state


def plan_xml_yaz(tls_id, plan_adi, fazlar, carpan, min_yesil):
    satirlar = [f'    <tlLogic id="{tls_id}" type="static" programID="{plan_adi}" offset="0">']
    devre_suresi = 0
    for faz in fazlar:
        sure = float(faz.duration)
        if yesil_faz_mi(faz.state):
            sure = max(min_yesil, round(sure * carpan))
        devre_suresi += sure
        satirlar.append(f'        <phase duration="{sure:g}" state="{faz.state}"/>')
    satirlar.append("    </tlLogic>")
    return satirlar, devre_suresi


def main():
    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)

    net_dosyasi = os.path.join(PROJE_KLASORU, config["harita"]["net_dosyasi"])
    cikti = os.path.join(PROJE_KLASORU, config["harita"]["plan_dosyasi"])
    net = sumolib.net.readNet(net_dosyasi, withPrograms=True)

    secili = config.get("kavsaklar") or [t.getID() for t in net.getTrafficLights()]
    plan_ayarlari = config["planlar"]
    min_yesil = plan_ayarlari["min_yesil"]

    satirlar = ['<?xml version="1.0" encoding="UTF-8"?>',
                "<!-- plan_uret.py ile üretildi: dusuk / orta / yuksek planları -->",
                "<additional>"]

    for tls_id in secili:
        tls = net.getTLS(tls_id)
        varsayilan = list(tls.getPrograms().values())[0]  # netconvert'in planı
        fazlar = varsayilan.getPhases()
        for plan_adi in ["dusuk", "orta", "yuksek"]:
            plan_satirlari, devre = plan_xml_yaz(tls_id, plan_adi, fazlar, plan_ayarlari[plan_adi], min_yesil)
            satirlar.extend(plan_satirlari)
            print(f"{tls_id:30s} {plan_adi:7s} devre süresi = {devre:g} sn")

    satirlar.append("</additional>")
    with open(cikti, "w", encoding="utf-8") as f:
        f.write("\n".join(satirlar) + "\n")
    print("\nPlanlar yazıldı:", cikti)


if __name__ == "__main__":
    main()
