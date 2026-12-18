# syntax=docker/dockerfile:1

FROM node:22-alpine AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CHESS_DATA_DIR=/data \
    CHESS_DB_PATH=/data/chess.db \
    STOCKFISH_PATH=/usr/local/bin/stockfish
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf "$(command -v stockfish || echo /usr/games/stockfish)" /usr/local/bin/stockfish \
    && test -x /usr/local/bin/stockfish

COPY requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

COPY app ./app
COPY --from=frontend-build /build/frontend/dist ./frontend/dist

RUN groupadd --gid 10001 chess \
    && useradd --uid 10001 --gid chess --create-home --shell /usr/sbin/nologin chess \
    && mkdir -p /data \
    && chown -R chess:chess /data /app

USER chess
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
