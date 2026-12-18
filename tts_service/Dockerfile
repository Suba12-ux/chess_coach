# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TTS_CACHE_DIR=/cache

WORKDIR /app

COPY tts_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY tts_service ./tts_service

RUN useradd --create-home --shell /usr/sbin/nologin tts \
    && mkdir -p /cache \
    && chown -R tts:tts /cache /app

USER tts
EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/health', timeout=3)"

CMD ["uvicorn", "tts_service.app:app", "--host", "0.0.0.0", "--port", "8010"]
