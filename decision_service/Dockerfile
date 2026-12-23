FROM python:3.11-slim

WORKDIR /app/decision_service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY decision_service.py .
CMD ["python", "-u", "decision_service.py"]
