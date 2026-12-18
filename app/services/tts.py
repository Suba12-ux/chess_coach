"""Client for the standalone edge-tts microservice."""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

import httpx

from app.errors import ServiceError

logger = logging.getLogger("chess.tts")


def service_url() -> str:
    return os.getenv("TTS_SERVICE_URL", "http://127.0.0.1:8010").strip().rstrip("/") or "http://127.0.0.1:8010"


def _timeout() -> httpx.Timeout:
    try:
        read_seconds = float(os.getenv("TTS_TIMEOUT_SECONDS", "60"))
    except ValueError:
        read_seconds = 60.0
    return httpx.Timeout(connect=3.0, read=max(5.0, read_seconds), write=10.0, pool=5.0)


def synthesize(text: str, language: str = "ru", voice: Optional[str] = None) -> bytes:
    payload: dict[str, Any] = {
        "text": text,
        "language": "en" if language == "en" else "ru",
    }
    if voice:
        payload["voice"] = voice
    url = service_url()
    try:
        response = httpx.post(f"{url}/synthesize", json=payload, timeout=_timeout())
    except httpx.TimeoutException as exc:
        logger.warning("TTS service timeout at %s: %s", url, exc)
        raise ServiceError("Сервис озвучки не ответил вовремя", 503, "tts_timeout") from exc
    except Exception as exc:  # noqa: BLE001
        logger.warning("TTS service unavailable at %s: %s", url, exc)
        raise ServiceError("Сервис озвучки недоступен", 503, "tts_unavailable") from exc
    if response.status_code >= 400:
        detail = "Сервис озвучки вернул ошибку"
        try:
            data = response.json()
            if isinstance(data, dict) and isinstance(data.get("detail"), str):
                detail = data["detail"]
        except ValueError:
            pass
        logger.warning("TTS service error %s: %s", response.status_code, detail[:300])
        raise ServiceError(detail, 503 if response.status_code == 503 else 502, "tts_unavailable")
    if not response.content:
        raise ServiceError("Сервис озвучки вернул пустой ответ", 502, "tts_empty_audio")
    return response.content


def status() -> dict[str, Any]:
    url = service_url()
    try:
        response = httpx.get(f"{url}/health", timeout=3.0)
        response.raise_for_status()
        data = response.json()
        return {
            "available": True,
            "url": url,
            "service": data.get("service", "chess-tts") if isinstance(data, dict) else "chess-tts",
            "engine": data.get("engine", "edge-tts") if isinstance(data, dict) else "edge-tts",
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "url": url,
            "service": "chess-tts",
            "engine": "edge-tts",
            "error": str(exc),
        }
