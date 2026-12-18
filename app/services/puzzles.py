"""Tactics puzzle library, validation and progress tracking."""

from __future__ import annotations

import hashlib
import json
from datetime import date as date_cls
from functools import lru_cache
from typing import Any, Optional

import chess

from app.config import APP_DATA_DIR
from app.db import connect, now_iso
from app.errors import ServiceError
from app.services import rules


@lru_cache(maxsize=1)
def _load_puzzles() -> list[dict[str, Any]]:
    raw = json.loads((APP_DATA_DIR / "puzzles.json").read_text(encoding="utf-8"))
    puzzles: list[dict[str, Any]] = []
    for item in raw:
        board = chess.Board(item["fen"])
        uci_moves: list[str] = []
        for san in item["solution"]:
            move = board.parse_san(san)
            uci_moves.append(move.uci())
            board.push(move)
        enriched = dict(item)
        enriched["solution_uci"] = uci_moves
        puzzles.append(enriched)
    return puzzles


def _find(puzzle_id: str) -> dict[str, Any]:
    for puzzle in _load_puzzles():
        if puzzle["id"] == puzzle_id:
            return puzzle
    raise ServiceError("Задача не найдена", 404, "puzzle_not_found")


def _public(puzzle: dict[str, Any], include_hint: bool = False) -> dict[str, Any]:
    data = {
        "id": puzzle["id"],
        "title": puzzle["title"],
        "fen": puzzle["fen"],
        "themes": puzzle["themes"],
        "difficulty": puzzle["difficulty"],
        "rating": puzzle["rating"],
        "description": puzzle.get("description", {"ru": "", "en": ""}),
    }
    if include_hint:
        data["hint"] = puzzle.get("hint", {"ru": "", "en": ""})
    return data


def _state(conn) -> dict[str, Any]:
    conn.execute(
        "INSERT OR IGNORE INTO puzzle_state (id, rating, streak, best_streak, solved_count, updated_at) "
        "VALUES (1, 1000, 0, 0, 0, ?)",
        (now_iso(),),
    )
    row = conn.execute(
        "SELECT rating, streak, best_streak, solved_count FROM puzzle_state WHERE id = 1"
    ).fetchone()
    return {
        "rating": round(float(row["rating"]), 1),
        "streak": row["streak"],
        "best_streak": row["best_streak"],
        "solved_count": row["solved_count"],
    }


def _progress(conn, puzzle_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT solved, attempts, hints, best_ms FROM puzzles_progress WHERE puzzle_id = ?",
        (puzzle_id,),
    ).fetchone()
    if not row:
        return {"solved": False, "attempts": 0, "hints": 0, "best_ms": None}
    return {
        "solved": bool(row["solved"]),
        "attempts": row["attempts"],
        "hints": row["hints"],
        "best_ms": row["best_ms"],
    }


def get_state() -> dict[str, Any]:
    conn = connect()
    try:
        state = _state(conn)
        row = conn.execute("SELECT COUNT(*) AS c FROM puzzles_progress WHERE solved = 1").fetchone()
        state["solved_total"] = row["c"]
        state["total"] = len(_load_puzzles())
        return state
    finally:
        conn.close()


def list_puzzles(
    theme: Optional[str] = None,
    difficulty: Optional[int] = None,
    unsolved_only: bool = False,
) -> list[dict[str, Any]]:
    conn = connect()
    try:
        rows = {
            row["puzzle_id"]: _progress(conn, row["puzzle_id"])
            for row in conn.execute("SELECT puzzle_id FROM puzzles_progress").fetchall()
        }
        result = []
        for puzzle in _load_puzzles():
            if theme and theme not in puzzle["themes"]:
                continue
            if difficulty is not None and puzzle["difficulty"] != difficulty:
                continue
            progress = rows.get(puzzle["id"], {"solved": False, "attempts": 0, "hints": 0, "best_ms": None})
            if unsolved_only and progress["solved"]:
                continue
            data = _public(puzzle, include_hint=True)
            data["progress"] = progress
            result.append(data)
        return result
    finally:
        conn.close()


def get_puzzle(puzzle_id: str) -> dict[str, Any]:
    puzzle = _find(puzzle_id)
    conn = connect()
    try:
        data = _public(puzzle, include_hint=True)
        data["progress"] = _progress(conn, puzzle_id)
        state = _state(conn)
        row = conn.execute("SELECT COUNT(*) AS c FROM puzzles_progress WHERE solved = 1").fetchone()
        state["solved_total"] = row["c"]
        state["total"] = len(_load_puzzles())
        data["state"] = state
        return data
    finally:
        conn.close()


def daily_puzzle(day: Optional[str] = None) -> dict[str, Any]:
    puzzles = _load_puzzles()
    day = day or date_cls.today().isoformat()
    digest = hashlib.sha256(day.encode("utf-8")).hexdigest()
    index = int(digest[:8], 16) % len(puzzles)
    data = get_puzzle(puzzles[index]["id"])
    data["daily_date"] = day
    return data


def _board_at_ply(puzzle: dict[str, Any], ply: int) -> chess.Board:
    board = rules.new_board(puzzle["fen"])
    for uci in puzzle["solution_uci"][:ply]:
        rules.apply_uci(board, uci)
    return board


def get_hint(puzzle_id: str, ply: int = 0) -> dict[str, Any]:
    puzzle = _find(puzzle_id)
    if ply % 2 != 0 or ply < 0 or ply >= len(puzzle["solution_uci"]):
        raise ServiceError("Подсказка недоступна для этого шага", 400, "invalid_ply")
    expected = chess.Move.from_uci(puzzle["solution_uci"][ply])
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO puzzles_progress (puzzle_id, solved, attempts, hints, best_ms, updated_at) "
            "VALUES (?, 0, 0, 1, NULL, ?) "
            "ON CONFLICT(puzzle_id) DO UPDATE SET hints = puzzles_progress.hints + 1, updated_at = excluded.updated_at",
            (puzzle_id, now_iso()),
        )
        conn.commit()
        progress = _progress(conn, puzzle_id)
        return {
            "hint": puzzle.get("hint", {"ru": "", "en": ""}),
            "from": chess.square_name(expected.from_square),
            "to": chess.square_name(expected.to_square),
            "progress": progress,
        }
    finally:
        conn.close()


def reveal_solution(puzzle_id: str) -> dict[str, Any]:
    puzzle = _find(puzzle_id)
    board = rules.new_board(puzzle["fen"])
    payload_moves = []
    for san, uci in zip(puzzle["solution"], puzzle["solution_uci"]):
        move, played_san = rules.apply_uci(board, uci)
        payload_moves.append({"uci": uci, "san": played_san, **rules.move_payload(move)})
    return {
        "id": puzzle_id,
        "solution": puzzle["solution"],
        "moves": payload_moves,
        "final_fen": board.fen(),
    }


def check_move(
    puzzle_id: str,
    ply: int,
    uci: str,
    elapsed_ms: Optional[int] = None,
) -> dict[str, Any]:
    puzzle = _find(puzzle_id)
    solution_uci = puzzle["solution_uci"]
    if ply % 2 != 0:
        raise ServiceError("Ожидается ход игрока", 400, "invalid_ply")
    if ply < 0 or ply >= len(solution_uci):
        raise ServiceError("Задача уже решена", 400, "invalid_ply")

    board = _board_at_ply(puzzle, ply)
    fen_before_player = board.fen()
    move, san = rules.apply_uci(board, uci)
    played_uci = move.uci()
    expected_uci = solution_uci[ply]
    correct = played_uci == expected_uci

    if not correct and board.is_checkmate():
        correct = True

    conn = connect()
    try:
        state = _state(conn)
        progress = _progress(conn, puzzle_id)
        if not correct:
            conn.execute(
                "INSERT INTO puzzles_progress (puzzle_id, solved, attempts, hints, best_ms, updated_at) "
                "VALUES (?, 0, 1, 0, NULL, ?) "
                "ON CONFLICT(puzzle_id) DO UPDATE SET attempts = puzzles_progress.attempts + 1, updated_at = excluded.updated_at",
                (puzzle_id, now_iso()),
            )
            conn.execute(
                "UPDATE puzzle_state SET rating = MAX(400, rating - 3), streak = 0, updated_at = ? WHERE id = 1",
                (now_iso(),),
            )
            conn.commit()
            state = _state(conn)
            progress = _progress(conn, puzzle_id)
            return {
                "correct": False,
                "uci": played_uci,
                "san": san,
                "fen": fen_before_player,
                "attempted_fen": board.fen(),
                "next_ply": ply,
                "solved": False,
                "message": {"ru": "Это не лучший ход. Попробуйте ещё раз.", "en": "That is not the best move. Try again."},
                "progress": progress,
                "state": state,
            }

        opponent_move = None
        next_ply: Optional[int] = ply + 1
        solved = False
        if played_uci != expected_uci:
            # Alternate mating move is accepted as a complete solution.
            solved = True
            next_ply = None
        else:
            next_index = ply + 1
            if next_index < len(solution_uci):
                opp_board = board.copy()
                opp_uci = solution_uci[next_index]
                opp = chess.Move.from_uci(opp_uci)
                opp_san = opp_board.san(opp)
                opp_board.push(opp)
                board = opp_board
                opponent_move = {"uci": opp_uci, "san": opp_san, **rules.move_payload(opp)}
                next_ply = next_index + 1
                if next_ply >= len(solution_uci):
                    solved = True
                    next_ply = None
            else:
                solved = True
                next_ply = None

        best_ms = progress["best_ms"]
        if elapsed_ms is not None:
            best_ms = elapsed_ms if best_ms is None else min(best_ms, elapsed_ms)
        conn.execute(
            "INSERT INTO puzzles_progress (puzzle_id, solved, attempts, hints, best_ms, updated_at) "
            "VALUES (?, 1, 1, 0, ?, ?) "
            "ON CONFLICT(puzzle_id) DO UPDATE SET solved = MAX(puzzles_progress.solved, 1), "
            "attempts = puzzles_progress.attempts + 1, updated_at = excluded.updated_at, "
            "best_ms = CASE WHEN excluded.best_ms IS NULL THEN puzzles_progress.best_ms "
            "WHEN puzzles_progress.best_ms IS NULL THEN excluded.best_ms "
            "ELSE MIN(puzzles_progress.best_ms, excluded.best_ms) END",
            (puzzle_id, best_ms, now_iso()),
        )
        newly_solved = not progress["solved"]
        if newly_solved:
            gain = max(8, min(18, int(puzzle.get("rating", 1000) / 100)))
            conn.execute(
                "UPDATE puzzle_state SET rating = rating + ?, streak = streak + 1, "
                "best_streak = MAX(best_streak, streak + 1), solved_count = solved_count + 1, updated_at = ? WHERE id = 1",
                (gain, now_iso()),
            )
        conn.commit()
        state = _state(conn)
        progress = _progress(conn, puzzle_id)
    finally:
        conn.close()

    if board.is_checkmate():
        status = "checkmate"
    elif board.is_stalemate():
        status = "stalemate"
    else:
        status = "ongoing"
    return {
        "correct": True,
        "uci": played_uci,
        "san": san,
        "player_move": {"uci": played_uci, "san": san, **rules.move_payload(move)},
        "opponent_move": opponent_move,
        "fen": board.fen(),
        "next_ply": next_ply,
        "solved": solved,
        "status": status,
        "message": {"ru": "Верно!", "en": "Correct!"},
        "progress": progress,
        "state": state,
    }
