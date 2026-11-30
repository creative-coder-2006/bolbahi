FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BOLBAHI_DATA=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml ./
COPY bolbahi ./bolbahi
COPY web ./web
COPY tests ./tests

RUN useradd --create-home --uid 1000 bolbahi \
    && mkdir -p /data/audio && chown -R bolbahi:bolbahi /data
USER bolbahi

EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8080'), timeout=2)"

# Hosts such as Render set PORT; locally and in docker compose it is 8080.
CMD ["sh", "-c", "exec uvicorn bolbahi.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
