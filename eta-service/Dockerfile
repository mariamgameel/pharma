FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd -r -u 10001 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /data
COPY app ./app

ENV ETA_MODE=sandbox
ENV ETA_DB_PATH=/data/eta_service.db
VOLUME ["/data"]

USER appuser

EXPOSE 8010
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]
