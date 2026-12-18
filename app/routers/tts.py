"""Text-to-speech proxy endpoints backed by the standalone TTS microservice."""

from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from app.schemas import TtsSpeakIn
from app.services import tts

router = APIRouter(prefix="/api/tts", tags=["tts"])


@router.post("/speak")
def speak(body: TtsSpeakIn) -> Response:
    audio = tts.synthesize(body.text, language=body.language, voice=body.voice)
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.get("/status")
def status() -> dict[str, Any]:
    return tts.status()
