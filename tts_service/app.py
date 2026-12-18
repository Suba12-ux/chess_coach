"""Standalone text-to-speech microservice powered by edge-tts."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Literal, Optional

import edge_tts
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

logger = logging.getLogger("chess_tts")

DEFAULT_VOICES: dict[str, str] = {
    "ru": "ru-RU-DmitryNeural",
    "en": "en-US-GuyNeural",
}

VOICE_FALLBACKS: dict[str, list[str]] = {
    "ru": ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"],
    "en": ["en-US-GuyNeural", "en-US-AriaNeural", "en-GB-RyanNeural"],
}

VOICES: list[dict[str, str]] = [
    {"id": "ru-RU-DmitryNeural", "language": "ru", "label": "Дмитрий"},
    {"id": "ru-RU-SvetlanaNeural", "language": "ru", "label": "Светлана"},
    {"id": "en-US-GuyNeural", "language": "en", "label": "Guy"},
    {"id": "en-US-AriaNeural", "language": "en", "label": "Aria"},
]

_VOICE_RE = re.compile(r"^[A-Za-z0-9-]{4,80}$")
_RATE_RE = re.compile(r"^[+-]\d{1,3}%$")

app = FastAPI(title="Chess TTS", version="1.0.0")
_lock = threading.Lock()
_synth_semaphore = asyncio.Semaphore(2)


class SynthesizeIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["ru", "en"] = "ru"
    voice: Optional[str] = Field(default=None, max_length=80)
    rate: Optional[str] = Field(default=None, max_length=16)


def cache_dir() -> Path:
    configured = os.getenv("TTS_CACHE_DIR", "").strip()
    path = Path(configured) if configured else Path(__file__).resolve().parent.parent / "data" / "tts_cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def candidate_voices(language: str, voice: Optional[str]) -> list[str]:
    candidate = (voice or "").strip()
    if candidate:
        if not _VOICE_RE.match(candidate):
            raise HTTPException(status_code=400, detail="Некорректный идентификатор голоса")
        return [candidate]
    return list(VOICE_FALLBACKS["ru" if language == "ru" else "en"])


def resolve_rate(rate: Optional[str]) -> str:
    configured = os.getenv("TTS_RATE", "+35%").strip()
    default_rate = configured if _RATE_RE.match(configured) else "+35%"
    candidate = (rate or "").strip() or default_rate
    if not _RATE_RE.match(candidate):
        raise HTTPException(status_code=400, detail="Некорректный темп речи")
    return candidate


def _cache_file(text: str, voice: str, rate: str) -> Path:
    digest = hashlib.sha256(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()
    return cache_dir() / f"{digest}.mp3"


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


async def _synthesize_voice(text: str, voice: str, rate: str, target: Path) -> None:
    tmp = target.with_name(f"{target.stem}.{uuid.uuid4().hex}.tmp")
    try:
        communicate = edge_tts.Communicate(
            text,
            voice,
            rate=rate,
            connect_timeout=_int_env("TTS_CONNECT_TIMEOUT", 4),
            receive_timeout=_int_env("TTS_RECEIVE_TIMEOUT", 7),
            max_retries=_int_env("TTS_MAX_RETRIES", 0),
        )
        timeout = _float_env("TTS_SYNTH_TIMEOUT_SECONDS", 9.0)
        await asyncio.wait_for(communicate.save(str(tmp)), timeout=timeout)
        if not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError("empty audio")
        with _lock:
            os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "chess-tts", "engine": "edge-tts"}


@app.get("/voices")
def voices() -> dict[str, object]:
    return {"default": DEFAULT_VOICES, "voices": VOICES}


@app.post("/synthesize")
async def synthesize(body: SynthesizeIn) -> Response:
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Пустой текст для озвучки")
    voices = candidate_voices(body.language, body.voice)
    rate = resolve_rate(body.rate)
    for voice in voices:
        target = _cache_file(text, voice, rate)
        if target.exists() and target.stat().st_size > 0:
            return Response(
                content=target.read_bytes(),
                media_type="audio/mpeg",
                headers={"X-TTS-Cache": "hit", "X-TTS-Voice": voice},
            )

    errors: list[str] = []
    async with _synth_semaphore:
        for voice in voices:
            target = _cache_file(text, voice, rate)
            logger.info("tts synthesize voice=%s chars=%s", voice, len(text))
            try:
                await _synthesize_voice(text, voice, rate, target)
                return Response(
                    content=target.read_bytes(),
                    media_type="audio/mpeg",
                    headers={"X-TTS-Cache": "miss", "X-TTS-Voice": voice},
                )
            except Exception as exc:  # noqa: BLE001
                message = str(exc) or type(exc).__name__
                logger.warning("tts voice=%s failed: %s", voice, message[:200])
                errors.append(f"{voice}: {message[:200]}")
    raise HTTPException(
        status_code=503,
        detail=f"Сервис озвучки недоступен: {'; '.join(errors)}",
    )
