# Sabit Zamanlı vs Adaptif Kontrol Karşılaştırması

Değerler seed ortalamasıdır. İyileşme (%) pozitifse adaptif kontrol daha iyi.

## ani_talep_artisi

| Metrik | Sabit | Adaptif | Değişim (%) | İyileşme (%) |
|---|---|---|---|---|
| Ort. bekleme süresi (sn) | 31.46 | 30.63 | -2.6 | 2.6 |
| Ort. kuyruk uzunluğu (araç) | 12.48 | 11.43 | -8.4 | 8.4 |
| Ort. seyahat süresi (sn) | 144.84 | 146.23 | 1.0 | -1.0 |
| Throughput (araç/saat) | 2769.33 | 2782.67 | 0.5 | 0.5 |
| Ort. hız (m/s) | 8.95 | 8.99 | 0.4 | 0.4 |
| Ort. duruş sayısı | 2.64 | 3.0 | 13.6 | -13.6 |
| Ort. zaman kaybı (sn) | 70.5 | 71.4 | 1.3 | -1.3 |

## kapasite_azalmasi

| Metrik | Sabit | Adaptif | Değişim (%) | İyileşme (%) |
|---|---|---|---|---|
| Ort. bekleme süresi (sn) | 31.78 | 25.43 | -20.0 | 20.0 |
| Ort. kuyruk uzunluğu (araç) | 11.32 | 8.32 | -26.5 | 26.5 |
| Ort. seyahat süresi (sn) | 145.37 | 139.39 | -4.1 | 4.1 |
| Throughput (araç/saat) | 2829.33 | 2914.0 | 3.0 | 3.0 |
| Ort. hız (m/s) | 8.88 | 8.98 | 1.1 | 1.1 |
| Ort. duruş sayısı | 2.49 | 2.38 | -4.5 | 4.5 |
| Ort. zaman kaybı (sn) | 70.31 | 63.48 | -9.7 | 9.7 |

## normal

| Metrik | Sabit | Adaptif | Değişim (%) | İyileşme (%) |
|---|---|---|---|---|
| Ort. bekleme süresi (sn) | 18.2 | 15.35 | -15.7 | 15.7 |
| Ort. kuyruk uzunluğu (araç) | 6.87 | 5.14 | -25.2 | 25.2 |
| Ort. seyahat süresi (sn) | 127.39 | 124.73 | -2.1 | 2.1 |
| Throughput (araç/saat) | 2383.33 | 2380.0 | -0.1 | -0.1 |
| Ort. hız (m/s) | 9.42 | 9.57 | 1.6 | 1.6 |
| Ort. duruş sayısı | 1.43 | 1.5 | 4.6 | -4.6 |
| Ort. zaman kaybı (sn) | 50.08 | 47.72 | -4.7 | 4.7 |

## Sistem metrikleri

| Senaryo | Mod | Ort. uçtan uca gecikme (ms) | P95 uçtan uca gecikme (ms) | Spark işlenen kayıt/sn | Producer üretilen kayıt/sn | Plan değişim sayısı |
|---|---|---|---|---|---|---|
| ani_talep_artisi | adaptif | 7129.4 | 7582.2 | 62.2 | 62.2 | 7.3 |
| ani_talep_artisi | sabit | 7183.4 | 8120.1 | 62.4 | 61.7 | 0.0 |
| kapasite_azalmasi | adaptif | 7103.3 | 7494.3 | 62.6 | 62.3 | 6.7 |
| kapasite_azalmasi | sabit | 7168.5 | 7525.4 | 62.4 | 62.3 | 0.0 |
| normal | adaptif | 7448.3 | 10528.3 | 62.1 | 59.9 | 3.0 |
| normal | sabit | 8158.5 | 14753.3 | 61.2 | 58.6 | 0.0 |
