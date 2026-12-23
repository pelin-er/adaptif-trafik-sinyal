#Deney otomasyonu: 3 senaryo x 2 kontrol yöntemi x 3 seed = 18 koşu

import argparse
import io
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")  # ekran açmadan dosyaya çiz
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import requests  # noqa: E402
import yaml  # noqa: E402

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Karşılaştırılacak metrikler: (kolon, tablo başlığı, düşük mü daha iyi?)
TRAFIK_METRIKLERI = [
    ("ort_bekleme_suresi", "Ort. bekleme süresi (sn)", True),
    ("ort_kuyruk", "Ort. kuyruk uzunluğu (araç)", True),
    ("ort_seyahat_suresi", "Ort. seyahat süresi (sn)", True),
    ("throughput_saat", "Throughput (araç/saat)", False),
    ("ort_hiz", "Ort. hız (m/s)", False),
    ("ort_durus_sayisi", "Ort. duruş sayısı", True),
    ("ort_zaman_kaybi", "Ort. zaman kaybı (sn)", True),
]
SISTEM_METRIKLERI = [
    ("ort_gecikme_ms", "Ort. uçtan uca gecikme (ms)"),
    ("p95_gecikme_ms", "P95 uçtan uca gecikme (ms)"),
    ("spark_kayit_sn", "Spark işlenen kayıt/sn"),
    ("uretilen_kayit_sn", "Producer üretilen kayıt/sn"),
    ("plan_degisim_sayisi", "Plan değişim sayısı"),
]


# Yardımcılar
def env_oku():
    """.env dosyasını basitçe okuyup sözlük olarak döndürür."""
    degerler = {}
    with open(os.path.join(PROJE_KLASORU, ".env"), encoding="utf-8") as f:
        for satir in f:
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                anahtar, deger = satir.split("=", 1)
                degerler[anahtar.strip()] = deger.strip()
    return degerler


ENV = env_oku()


def clickhouse_sorgu(sql):
    """Sorguyu bilgisayarımızdan (localhost) ClickHouse'a atıp pandas DataFrame döndürür."""
    url = f"http://localhost:{ENV['CLICKHOUSE_HTTP_PORT']}/"
    cevap = requests.post(url, data=(sql + " FORMAT CSVWithNames").encode("utf-8"),
                          auth=(ENV["CLICKHOUSE_USER"], ENV["CLICKHOUSE_PASSWORD"]), timeout=60)
    cevap.raise_for_status()
    if not cevap.text.strip():
        return pd.DataFrame()
    return pd.read_csv(io.StringIO(cevap.text))


def docker_compose(*argumanlar, env=None):
    komut = ["docker", "compose", *argumanlar]
    print(">>", " ".join(komut))
    return subprocess.run(komut, cwd=PROJE_KLASORU, env=env, stdin=subprocess.DEVNULL).returncode


def servisleri_ac():
    if docker_compose("up", "-d", "--build", "kafka", "clickhouse", "spark", "decision_service", "grafana") != 0:
        print("HATA: docker compose up başarısız. Docker Desktop açık mı?")
        sys.exit(1)
    # Karar servisi config.yaml'ı sadece açılışta okuyor, eşik değişikliği varsa alsın diye yeniden başlat
    docker_compose("restart", "decision_service")
    print("Spark'ın hazır olması bekleniyor...")
    for _ in range(60):
        durum = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", "spark"],
                               capture_output=True, text=True).stdout.strip()
        if durum == "healthy":
            print("Spark hazır.")
            time.sleep(5)  # akışların başlaması için biraz daha bekle
            return
        time.sleep(5)
    print("UYARI: Spark 'healthy' olmadı, yine de devam ediliyor. (docker logs spark ile bakın)")


def kosu_yap(senaryo, mod, seed):
    env = os.environ.copy()
    env.update({"SENARYO": senaryo, "MOD": mod, "SEED": str(seed)})
    # --no-deps: diğer servisleri yeniden başlatma; --force-recreate: her koşuda temiz konteyner
    kod = docker_compose("up", "--menu=false", "--no-deps", "--force-recreate", "--exit-code-from", "producer", "producer", env=env)
    if kod != 0:
        print(f"UYARI: {senaryo}/{mod}/seed{seed} koşusu hata koduyla bitti ({kod})")


# Analiz
def sonuclari_topla(baslangic):
    kosu_filtre = f"WHERE zaman >= toDateTime64('{baslangic}', 3, 'UTC')" if baslangic else ""
    kosular = clickhouse_sorgu(f"""
        SELECT run_id, senaryo, mod, seed, baslangic_zaman, bitis_zaman,
               tamamlanan_arac, throughput_saat, ort_seyahat_suresi, ort_bekleme_suresi,
               ort_durus_sayisi, ort_zaman_kaybi, ort_hiz, ort_kuyruk, max_kuyruk,
               teleport_sayisi, gonderilen_kayit, uretilen_kayit_sn
        FROM trafik.deney_sonuclari {kosu_filtre}
        ORDER BY senaryo, mod, seed
    """)
    if kosular.empty:
        print("ClickHouse'ta koşu sonucu bulunamadı.")
        sys.exit(1)

    kararlar = clickhouse_sorgu("""
        SELECT run_id,
               round(avg(gecikme_ms), 1)                AS ort_gecikme_ms,
               round(quantile(0.95)(gecikme_ms), 1)     AS p95_gecikme_ms,
               round(avg(spark_gecikme_ms), 1)          AS ort_spark_gecikme_ms,
               sum(plan_degisti)                        AS plan_degisim_sayisi
        FROM trafik.karar_loglari
        GROUP BY run_id
    """)
    if not kararlar.empty:
        kosular = kosular.merge(kararlar, on="run_id", how="left")

    # Spark kayıt/sn: koşunun başlangıç-bitiş aralığındaki batch'lerin ortalaması
    hizlar = []
    for _, kosu in kosular.iterrows():
        df = clickhouse_sorgu(f"""
            SELECT round(avg(kayit_per_sn), 1) AS spark_kayit_sn
            FROM trafik.sistem_metrikleri
            WHERE zaman BETWEEN toDateTime('{kosu['baslangic_zaman'][:19]}', 'UTC')
                            AND toDateTime('{kosu['bitis_zaman'][:19]}', 'UTC')
        """)
        hizlar.append(df["spark_kayit_sn"].iloc[0] if not df.empty else None)
    kosular["spark_kayit_sn"] = hizlar
    return kosular


def karsilastirma_tablosu(ozet):
    satirlar = []
    for senaryo in ozet["senaryo"].unique():
        for kolon, baslik, dusuk_iyi in TRAFIK_METRIKLERI:
            try:
                sabit = ozet[(ozet.senaryo == senaryo) & (ozet["mod"] == "sabit")][kolon].iloc[0]
                adaptif = ozet[(ozet.senaryo == senaryo) & (ozet["mod"] == "adaptif")][kolon].iloc[0]
            except IndexError:
                continue  # bu senaryonun iki modu da koşulmamış
            degisim = (adaptif - sabit) / sabit * 100 if sabit else 0.0
            iyilesme = -degisim if dusuk_iyi else degisim  # pozitif = adaptif daha iyi
            satirlar.append({
                "senaryo": senaryo, "metrik": baslik,
                "sabit": round(sabit, 2), "adaptif": round(adaptif, 2),
                "degisim_yuzde": round(degisim, 1), "iyilesme_yuzde": round(iyilesme, 1),
            })
    return pd.DataFrame(satirlar)


def markdown_yaz(karsilastirma, ozet, dosya):
    with open(dosya, "w", encoding="utf-8") as f:
        f.write("# Sabit Zamanlı vs Adaptif Kontrol Karşılaştırması\n\n")
        f.write("Değerler seed ortalamasıdır. İyileşme (%) pozitifse adaptif kontrol daha iyi.\n\n")
        for senaryo in karsilastirma["senaryo"].unique():
            f.write(f"## {senaryo}\n\n| Metrik | Sabit | Adaptif | Değişim (%) | İyileşme (%) |\n|---|---|---|---|---|\n")
            for _, s in karsilastirma[karsilastirma.senaryo == senaryo].iterrows():
                f.write(f"| {s.metrik} | {s.sabit} | {s.adaptif} | {s.degisim_yuzde} | {s.iyilesme_yuzde} |\n")
            f.write("\n")

        f.write("## Sistem metrikleri\n\n| Senaryo | Mod | " + " | ".join(b for _, b in SISTEM_METRIKLERI) + " |\n")
        f.write("|---|---|" + "---|" * len(SISTEM_METRIKLERI) + "\n")
        for _, s in ozet.iterrows():
            degerler = [str(round(s[k], 1)) if k in s and pd.notna(s[k]) else "-" for k, _ in SISTEM_METRIKLERI]
            f.write(f"| {s.senaryo} | {s['mod']} | " + " | ".join(degerler) + " |\n")


def grafikleri_ciz(kosular, klasor):
    os.makedirs(klasor, exist_ok=True)
    for kolon, baslik, _ in TRAFIK_METRIKLERI:
        ort = kosular.pivot_table(index="senaryo", columns="mod", values=kolon, aggfunc="mean")
        std = kosular.pivot_table(index="senaryo", columns="mod", values=kolon, aggfunc="std")
        eksen = ort.plot(kind="bar", yerr=std, capsize=4, figsize=(7, 4), rot=0)
        eksen.set_title(baslik + " (seed ortalaması, hata çubuğu = std)")
        eksen.set_xlabel("")
        eksen.set_ylabel(baslik)
        plt.tight_layout()
        plt.savefig(os.path.join(klasor, f"{kolon}.png"), dpi=120)
        plt.close()


def analiz_et(config, baslangic):
    sonuc_klasoru = os.path.join(PROJE_KLASORU, config["deney"]["sonuc_klasoru"])
    os.makedirs(sonuc_klasoru, exist_ok=True)

    kosular = sonuclari_topla(baslangic)
    kosular.to_csv(os.path.join(sonuc_klasoru, "tum_kosular.csv"), index=False)

    sayisal = [k for k, _, _ in TRAFIK_METRIKLERI] + [k for k, _ in SISTEM_METRIKLERI if k in kosular]
    ozet = kosular.groupby(["senaryo", "mod"])[sayisal].mean().reset_index()
    sapma = kosular.groupby(["senaryo", "mod"])[sayisal].std().add_suffix("_std").reset_index(drop=True)
    pd.concat([ozet, sapma], axis=1).round(3).to_csv(os.path.join(sonuc_klasoru, "ozet.csv"), index=False)

    karsilastirma = karsilastirma_tablosu(ozet)
    if karsilastirma.empty:
        # Sadece tek mod koşulduysa karşılaştıracak bir şey yok
        print("\nKarşılaştırma için hem sabit hem adaptif koşu gerekiyor. Koşu sonuçları:", sonuc_klasoru)
        return
    karsilastirma.to_csv(os.path.join(sonuc_klasoru, "karsilastirma.csv"), index=False)
    markdown_yaz(karsilastirma, ozet, os.path.join(sonuc_klasoru, "karsilastirma.md"))
    grafikleri_ciz(kosular, os.path.join(sonuc_klasoru, "grafikler"))

    print("\n===== KARŞILAŞTIRMA (pozitif iyileşme = adaptif daha iyi) =====")
    print(karsilastirma.to_string(index=False))
    print(f"\nTüm çıktılar: {sonuc_klasoru}")


# ---------------------------------------------------------------------------
def main():
    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)
    deney = config["deney"]

    parser = argparse.ArgumentParser()
    parser.add_argument("--senaryolar", nargs="+", default=deney["senaryolar"])
    parser.add_argument("--modlar", nargs="+", default=deney["modlar"])
    parser.add_argument("--seedler", nargs="+", type=int, default=deney["seedler"])
    parser.add_argument("--sadece-analiz", action="store_true", help="koşu yapma, ClickHouse'taki tüm sonuçları analiz et")
    args = parser.parse_args()

    if args.sadece_analiz:
        analiz_et(config, baslangic=None)
        return

    # Rota dosyaları hazır mı?
    rota_klasoru = os.path.join(PROJE_KLASORU, config["harita"]["rota_klasoru"])
    for senaryo in args.senaryolar:
        for seed in args.seedler:
            if not os.path.exists(os.path.join(rota_klasoru, f"{senaryo}_seed{seed}.rou.xml")):
                print(f"HATA: {senaryo}_seed{seed}.rou.xml yok. Önce: python harita/rota_uret.py")
                sys.exit(1)

    servisleri_ac()
    baslangic = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    kombinasyonlar = [(s, m, sd) for s in args.senaryolar for sd in args.seedler for m in args.modlar]
    for i, (senaryo, mod, seed) in enumerate(kombinasyonlar, start=1):
        print(f"\n######## Koşu {i}/{len(kombinasyonlar)}: {senaryo} | {mod} | seed {seed} ########")
        kosu_yap(senaryo, mod, seed)
        time.sleep(5)  # son pencerelerin Spark'tan çıkması için kısa ara

    analiz_et(config, baslangic)


if __name__ == "__main__":
    main()
