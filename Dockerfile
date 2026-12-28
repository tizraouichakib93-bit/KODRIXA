FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY backend ./backend
COPY docs ./docs

RUN groupadd --system --gid 10001 kodrixa \
    && useradd --system --uid 10001 --gid 10001 --home-dir /nonexistent kodrixa \
    && mkdir -p /data \
    && chown -R 10001:10001 /data /app

USER 10001:10001
EXPOSE 8000
CMD ["python", "backend/server.py"]
