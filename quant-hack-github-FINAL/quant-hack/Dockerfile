# Model to Market — autonomous trading bot container.
# Deploy to Northflank EARLY (Phase 1.5.3), not the night before lock.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src:/app \
    MODE=mock \
    LOOP_SECONDS=5 \
    HEALTH_PORT=8080 \
    STATE_DIR=/data

WORKDIR /app

# deps first for layer caching
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# persistent state lives on a mounted volume so it survives container restarts
# (this is what makes crash recovery real in production)
VOLUME ["/data"]
RUN mkdir -p /data

EXPOSE 8080

# container health = trading loop is alive (risk checkpoint is fresh)
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; \
sys.exit(0) if urllib.request.urlopen('http://localhost:8080/healthz').status==200 else sys.exit(1)"

# the supervisor is PID 1: it restarts the runner on any crash (inner self-heal),
# while Northflank's restart policy restarts the whole container (outer self-heal)
CMD ["python", "-m", "model_to_market.live.supervisor"]
