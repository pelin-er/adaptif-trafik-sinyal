import os

import yaml

from run_experiments import PROJE_KLASORU, clickhouse_sorgu


def main():
    df = clickhouse_sorgu("""
        SELECT kavsak_id, ort_kuyruk, ort_doluluk
        FROM trafik.kavsak_metrikleri
        WHERE senaryo = 'normal' AND mod = 'sabit'
    """)
    if df.empty:
        print("Normal/sabit koşusuna ait pencere bulunamadı. Önce bir koşu yapın.")
        return

    with open(os.path.join(PROJE_KLASORU, "config.yaml"), encoding="utf-8") as f:
        esikler = yaml.safe_load(f)["karar"]["esikler"]

    print("Kavşak bazında normal trafik dağılımı (%50, %85, %95 ve en büyük değer):")
    for kavsak, grup in df.groupby("kavsak_id"):
        print(f"\n  {kavsak} ({len(grup)} pencere)")
        for kolon in ["ort_kuyruk", "ort_doluluk"]:
            d = grup[kolon]
            print(f"    {kolon:12s} {d.quantile(0.50):6.1f} {d.quantile(0.85):6.1f} {d.quantile(0.95):6.1f} {d.max():6.1f}")

    print("\nconfig.yaml'daki eşikler normal trafikte ne kadar aşılıyor?")
    for seviye in ["orta", "yuksek"]:
        asan = (df.ort_kuyruk >= esikler["kuyruk"][seviye]) | (df.ort_doluluk >= esikler["doluluk"][seviye])
        print(f"  {seviye:7s} kuyruk >= {esikler['kuyruk'][seviye]} veya doluluk >= {esikler['doluluk'][seviye]}"
              f"  -> pencerelerin %{asan.mean() * 100:.1f}'i")


if __name__ == "__main__":
    main()
