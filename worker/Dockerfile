FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /worker

COPY requirements.txt .
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir --upgrade pip setuptools wheel && pip install --no-cache-dir -r requirements.txt

COPY worker.py .

# Run as non-root user
RUN adduser --disabled-password --gecos "" --uid 10002 workeruser \
    && chown -R workeruser:workeruser /worker
USER workeruser

CMD ["celery", "-A", "worker.celery_app", "worker", "--queues=video_jobs", "--concurrency=2", "--loglevel=INFO"]
