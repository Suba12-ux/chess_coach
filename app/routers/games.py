"""Game lifecycle, history and PGN endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from app.schemas import CreateGameIn, DrawIn, ImportPgnIn, MoveIn, ResignIn
from app.services import games

router = APIRouter(prefix="/api", tags=["games"])


@router.post("/games")
def create_game(body: CreateGameIn) -> dict[str, Any]:
    return games.create_game(
        mode=body.mode,
        color=body.color,
        bot_level=body.bot_level,
        time_control=body.time_control.model_dump(),
        player_name=body.player_name,
        player_id=body.player_id,
    )


@router.get("/games")
def list_games(
    mode: Optional[str] = Query(default=None),
    result: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    return games.list_games(mode=mode, result=result, limit=limit, offset=offset)


@router.get("/games/{game_id}")
def get_game(game_id: str) -> dict[str, Any]:
    return games.get_game(game_id)


@router.post("/games/{game_id}/move")
def move_game(game_id: str, body: MoveIn) -> dict[str, Any]:
    return games.move_game(game_id, body.to_uci())


@router.post("/games/{game_id}/resign")
def resign_game(game_id: str, body: Optional[ResignIn] = None) -> dict[str, Any]:
    return games.resign_game(game_id, side=body.side if body else None)


@router.post("/games/{game_id}/draw")
def draw_game(game_id: str, body: Optional[DrawIn] = None) -> dict[str, Any]:
    action = body.action if body else "offer"
    side = body.side if body else None
    return games.draw_game(game_id, action=action, side=side)


@router.post("/games/{game_id}/claim-draw")
def claim_draw(game_id: str) -> dict[str, Any]:
    return games.claim_draw(game_id)


@router.post("/games/{game_id}/undo")
def undo_move(game_id: str) -> dict[str, Any]:
    return games.undo_move(game_id)


@router.get("/games/{game_id}/pgn", response_class=PlainTextResponse)
def game_pgn(game_id: str) -> str:
    game = games.get_game(game_id)
    return game.get("pgn") or ""


@router.delete("/games/{game_id}")
def delete_game(game_id: str) -> dict[str, Any]:
    games.delete_game(game_id)
    return {"ok": True}


@router.post("/import/pgn")
def import_pgn(body: ImportPgnIn) -> dict[str, Any]:
    return games.import_pgn(
        body.pgn,
        white_name=body.white_name,
        black_name=body.black_name,
        player_id=body.player_id,
    )
