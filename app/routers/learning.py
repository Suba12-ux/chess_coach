"""Learning sections: puzzles, lessons, openings and endgames."""

from typing import Any, Optional

import chess
from fastapi import APIRouter, Query

from app.errors import ServiceError
from app.schemas import EndgameStartIn, LessonCheckIn, OpeningCheckIn, OpeningIdentifyIn, PuzzleMoveIn
from app.services import endgames, games, lessons, openings, puzzles
from app.services.rules import START_FEN

router = APIRouter(prefix="/api", tags=["learning"])


# --------------------------------------------------------------------------- puzzles
@router.get("/puzzles")
def list_puzzles(
    theme: Optional[str] = Query(default=None),
    difficulty: Optional[int] = Query(default=None, ge=1, le=5),
    unsolved_only: bool = Query(default=False),
) -> dict[str, Any]:
    items = puzzles.list_puzzles(theme=theme, difficulty=difficulty, unsolved_only=unsolved_only)
    all_items = puzzles.list_puzzles()
    themes = sorted({t for item in all_items for t in item["themes"]})
    return {"puzzles": items, "themes": themes, "state": puzzles.get_state()}


@router.get("/puzzles/daily")
def daily_puzzle() -> dict[str, Any]:
    return puzzles.daily_puzzle()


@router.get("/puzzles/{puzzle_id}")
def get_puzzle(puzzle_id: str) -> dict[str, Any]:
    return puzzles.get_puzzle(puzzle_id)


@router.post("/puzzles/{puzzle_id}/move")
def puzzle_move(puzzle_id: str, body: PuzzleMoveIn) -> dict[str, Any]:
    return puzzles.check_move(puzzle_id, body.ply, body.uci, body.elapsed_ms)


@router.get("/puzzles/{puzzle_id}/hint")
def puzzle_hint(puzzle_id: str, ply: int = Query(default=0, ge=0, le=100)) -> dict[str, Any]:
    return puzzles.get_hint(puzzle_id, ply=ply)


@router.get("/puzzles/{puzzle_id}/solution")
def puzzle_solution(puzzle_id: str) -> dict[str, Any]:
    return puzzles.reveal_solution(puzzle_id)


# --------------------------------------------------------------------------- lessons
@router.get("/lessons")
def list_lessons() -> dict[str, Any]:
    return {"chapters": lessons.list_chapters()}


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: str) -> dict[str, Any]:
    return lessons.get_lesson(lesson_id)


@router.post("/lessons/{lesson_id}/check")
def check_lesson_step(lesson_id: str, body: LessonCheckIn) -> dict[str, Any]:
    return lessons.check_step(lesson_id, body.step, uci=body.uci, answer=body.answer)


@router.post("/lessons/{lesson_id}/reset")
def reset_lesson(lesson_id: str) -> dict[str, Any]:
    return lessons.reset_lesson(lesson_id)


# --------------------------------------------------------------------------- openings
@router.get("/openings")
def list_openings() -> dict[str, Any]:
    return {"openings": openings.list_openings()}


@router.get("/openings/{opening_id}")
def get_opening(opening_id: str) -> dict[str, Any]:
    return openings.get_opening(opening_id)


@router.post("/openings/identify")
def identify_opening(body: OpeningIdentifyIn) -> dict[str, Any]:
    moves = list(body.moves_uci)
    if not moves and body.moves_san:
        board = chess.Board(START_FEN)
        for san in body.moves_san:
            try:
                move = board.parse_san(san)
            except ValueError as exc:
                raise ServiceError("Некорректный ход в линии", 400, "invalid_line") from exc
            moves.append(move.uci())
            board.push(move)
    return {"opening": openings.identify_opening(moves)}


@router.post("/openings/{opening_id}/check")
def check_opening(opening_id: str, body: OpeningCheckIn) -> dict[str, Any]:
    return openings.check_opening_move(opening_id, body.ply, body.uci)


# --------------------------------------------------------------------------- endgames
@router.get("/endgames")
def list_endgames() -> dict[str, Any]:
    return {"endgames": endgames.list_endgames()}


@router.get("/endgames/{endgame_id}")
def get_endgame(endgame_id: str) -> dict[str, Any]:
    return endgames.get_endgame(endgame_id)


@router.post("/endgames/{endgame_id}/start")
def start_endgame(endgame_id: str, body: Optional[EndgameStartIn] = None) -> dict[str, Any]:
    return games.create_endgame_game(
        endgame_id,
        player_name=body.player_name if body else "Player",
        player_id=body.player_id if body else None,
    )
