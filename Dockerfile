FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABRIDGE_DB=/tmp/data/databridge.db \
    DATABRIDGE_REJECTS=/tmp/data/rejects.csv

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY databridge ./databridge
COPY sample_data ./sample_data

RUN mkdir -p /tmp/data && useradd -m appuser && chown -R appuser /tmp/data
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "uvicorn databridge.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
