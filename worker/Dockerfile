FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /worker

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY worker.py .

# Run as non-root user
RUN adduser --disabled-password --gecos "" --uid 10002 workeruser \
    && chown -R workeruser:workeruser /worker
USER workeruser

CMD ["celery", "-A", "worker.celery_app", "worker", "--queues=video_jobs", "--concurrency=2", "--loglevel=INFO"]
