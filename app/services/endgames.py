"""Endgame drills and objective evaluation."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Optional

import chess

from app.config import APP_DATA_DIR
from app.db import connect, now_iso
from app.errors import ServiceError


@lru_cache(maxsize=1)
def _load_endgames() -> list[dict[str, Any]]:
    return json.loads((APP_DATA_DIR / "endgames.json").read_text(encoding="utf-8"))


def _find(endgame_id: str) -> dict[str, Any]:
    for endgame in _load_endgames():
        if endgame["id"] == endgame_id:
            return endgame
    raise ServiceError("Эндшпильный тренажёр не найден", 404, "endgame_not_found")


def _stats(endgame_id: str) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN outcome = 'success' THEN 1 ELSE 0 END) AS wins "
            "FROM endgame_results WHERE endgame_id = ?",
            (endgame_id,),
        ).fetchone()
        last = conn.execute(
            "SELECT outcome, moves, created_at FROM endgame_results WHERE endgame_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (endgame_id,),
        ).fetchone()
        return {
            "attempts": row["total"] or 0,
            "successes": row["wins"] or 0,
            "last_outcome": last["outcome"] if last else None,
            "last_moves": last["moves"] if last else None,
        }
    finally:
        conn.close()


def _public(endgame: dict[str, Any]) -> dict[str, Any]:
    data = dict(endgame)
    data["stats"] = _stats(endgame["id"])
    return data


def list_endgames() -> list[dict[str, Any]]:
    return [_public(item) for item in _load_endgames()]


def get_endgame(endgame_id: str) -> dict[str, Any]:
    return _public(_find(endgame_id))


def record_result(endgame_id: str, outcome: str, moves: int) -> None:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO endgame_results (endgame_id, outcome, moves, created_at) VALUES (?, ?, ?, ?)",
            (endgame_id, outcome, moves, now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def evaluate_objective(
    endgame: dict[str, Any],
    board: chess.Board,
    moves_uci: list[str],
    last_move_uci: Optional[str] = None,
) -> dict[str, Any]:
    goal = endgame["goal"]
    player_color = endgame["player_color"]
    player_is_white = player_color == "white"
    player_turn = chess.WHITE if player_is_white else chess.BLACK
    max_moves = int(endgame.get("max_moves", 40))
    player_moves = sum(
        1 for index in range(len(moves_uci))
        if (index % 2 == 0) == player_is_white
    )
    result = {
        "endgame_id": endgame["id"],
        "goal": goal,
        "player_color": player_color,
        "player_moves": player_moves,
        "max_moves": max_moves,
        "status": "ongoing",
        "reason": None,
    }

    if board.is_checkmate():
        white_won = board.turn == chess.BLACK
        player_won = white_won == player_is_white
        result["status"] = "success" if (player_won and goal in ("checkmate", "win", "promote")) else "failed"
        result["reason"] = "checkmate" if player_won else "player_mated"
        return result

    draw_reasons = {
        "stalemate": board.is_stalemate(),
        "insufficient_material": board.is_insufficient_material(),
        "seventyfive_moves": board.is_seventyfive_moves(),
        "fivefold_repetition": board.is_fivefold_repetition(),
    }
    draw_reason = next((name for name, flag in draw_reasons.items() if flag), None)
    if draw_reason:
        result["status"] = "success" if goal == "draw" else "failed"
        result["reason"] = draw_reason if goal == "draw" else "draw"
        return result

    player_just_moved = (
        (len(moves_uci) % 2 == 1 and player_is_white)
        or (len(moves_uci) % 2 == 0 and not player_is_white)
    )
    last_move = None
    if last_move_uci:
        try:
            last_move = chess.Move.from_uci(last_move_uci)
        except ValueError:
            last_move = None
    player_promoted = bool(
        player_just_moved and last_move is not None and last_move.promotion is not None
    )

    if goal == "promote":
        if player_promoted:
            result["status"] = "success"
            result["reason"] = "promotion"
            return result
        has_pawn = any(
            piece.piece_type == chess.PAWN and piece.color == player_turn
            for piece in board.piece_map().values()
        )
        if not has_pawn:
            result["status"] = "failed"
            result["reason"] = "pawns_lost"
            return result

    if goal == "win":
        if player_promoted:
            result["status"] = "success"
            result["reason"] = "promotion"
            return result
        opponent_color = not player_turn
        opponent_has_pieces = any(
            piece.color == opponent_color and piece.piece_type != chess.KING
            for piece in board.piece_map().values()
        )
        player_has_major = any(
            piece.color == player_turn and piece.piece_type in (chess.QUEEN, chess.ROOK)
            for piece in board.piece_map().values()
        )
        if not opponent_has_pieces and player_has_major:
            result["status"] = "success"
            result["reason"] = "material_win"
            return result

    if player_moves >= max_moves:
        if goal == "draw":
            result["status"] = "success"
            result["reason"] = "survived"
        else:
            result["status"] = "failed"
            result["reason"] = "limit"
        return result

    return result


def validate_goal_consistency() -> list[str]:
    """Used by tests: ensure every drill has a supported goal and colour."""
    errors = []
    for endgame in _load_endgames():
        if endgame["goal"] not in ("checkmate", "promote", "win", "draw"):
            errors.append(f"{endgame['id']}: unsupported goal")
        if endgame["player_color"] not in ("white", "black"):
            errors.append(f"{endgame['id']}: invalid color")
    return errors
