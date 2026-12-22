# Spark'ı küçük bir Python imajında "local" modda çalıştırıyoruz (tek makine için yeterli)
FROM python:3.11-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/spark
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Kafka bağlantı paketini imaj oluşturulurken indiriyoruz, böylece her açılışta internete gerek kalmıyor
ENV KAFKA_PAKETI=org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.3
RUN python -c "from pyspark.sql import SparkSession; \
SparkSession.builder.master('local[1]').config('spark.jars.packages', '$KAFKA_PAKETI').getOrCreate().stop()"

COPY spark_processor.py .
CMD ["sh", "-c", "spark-submit --master local[*] --driver-memory 1g --packages $KAFKA_PAKETI spark_processor.py"]
