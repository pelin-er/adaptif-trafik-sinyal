FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip libx11-6 libxext6 libxrender1 libgl1 libexpat1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app/producer
COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt
COPY producer.py .
EXPOSE 8813
CMD ["python3", "-u", "producer.py"]
