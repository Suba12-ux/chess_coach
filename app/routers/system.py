"""System, engine, settings and statistics endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Query

from app.db import get_settings, public_settings, reset_progress, update_settings
from app.errors import ServiceError
from app.schemas import EngineEvalIn, MoveQualityIn
from app.services import analysis, games
from app.services.engine import get_engine

router = APIRouter(prefix="/api", tags=["system"])

ALLOWED_SETTINGS = {
    "nickname": str,
    "language": str,
    "board_theme": str,
    "sound": bool,
    "coordinates": bool,
    "legal_moves": bool,
    "auto_promote": bool,
    "animation_ms": int,
    "engine_depth": int,
    "engine_movetime_ms": int,
    "stockfish_path": str,
    "show_live_eval": bool,
    "deepseek_api_key": str,
    "deepseek_api_key_clear": bool,
    "commentary_enabled": bool,
    "commentary_voice": bool,
    "show_best_move_arrow": bool,
}


@router.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "chess-trainer"}


@router.get("/engine/status")
def engine_status() -> dict[str, Any]:
    status = get_engine().status()
    status["settings"] = public_settings(get_settings())
    return status


@router.post("/engine/eval")
def engine_eval(body: EngineEvalIn) -> dict[str, Any]:
    return analysis.analyze_position(
        body.fen,
        depth=body.depth,
        movetime_ms=body.movetime_ms,
        multipv=body.multipv,
    )


@router.post("/engine/move-quality")
def engine_move_quality(body: MoveQualityIn) -> dict[str, Any]:
    return analysis.analyze_move_quality(
        body.fen_before,
        body.uci,
        depth=body.depth,
        movetime_ms=body.movetime_ms,
    )


@router.get("/settings")
def settings_get() -> dict[str, Any]:
    return public_settings(get_settings())


@router.put("/settings")
def settings_put(body: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in body.items():
        if key not in ALLOWED_SETTINGS:
            continue
        if key == "deepseek_api_key":
            if not isinstance(value, str):
                raise ServiceError("Поле deepseek_api_key должно быть строкой", 400, "invalid_setting")
            trimmed = value.strip()[:300]
            if trimmed:
                cleaned[key] = trimmed
            continue
        if key == "deepseek_api_key_clear":
            if not isinstance(value, bool):
                raise ServiceError("Поле deepseek_api_key_clear должно быть логическим", 400, "invalid_setting")
            if value:
                cleaned["deepseek_api_key"] = ""
            continue
        expected = ALLOWED_SETTINGS[key]
        if expected is bool:
            if not isinstance(value, bool):
                raise ServiceError(f"Поле {key} должно быть логическим", 400, "invalid_setting")
            cleaned[key] = value
        elif expected is int:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ServiceError(f"Поле {key} должно быть числом", 400, "invalid_setting")
            cleaned[key] = int(value)
        else:
            if not isinstance(value, str):
                raise ServiceError(f"Поле {key} должно быть строкой", 400, "invalid_setting")
            cleaned[key] = value.strip()[:260]
    if "language" in cleaned and cleaned["language"] not in ("ru", "en"):
        raise ServiceError("Поддерживаются языки ru и en", 400, "invalid_setting")
    if "board_theme" in cleaned and cleaned["board_theme"] not in ("green", "brown", "blue", "slate"):
        raise ServiceError("Неизвестная тема доски", 400, "invalid_setting")
    if "animation_ms" in cleaned:
        cleaned["animation_ms"] = max(0, min(800, cleaned["animation_ms"]))
    if "engine_depth" in cleaned:
        cleaned["engine_depth"] = max(1, min(30, cleaned["engine_depth"]))
    if "engine_movetime_ms" in cleaned:
        cleaned["engine_movetime_ms"] = max(20, min(10000, cleaned["engine_movetime_ms"]))
    if "nickname" in cleaned and not cleaned["nickname"]:
        cleaned["nickname"] = "Player"
    result = update_settings(cleaned)
    if "stockfish_path" in cleaned:
        get_engine().reset()
    return public_settings(result)


@router.post("/settings/reset-progress")
def settings_reset_progress() -> dict[str, Any]:
    reset_progress()
    return {"ok": True}


@router.get("/stats")
def stats(player_id: Optional[str] = Query(default=None, max_length=64)) -> dict[str, Any]:
    return games.get_stats(player_id)
