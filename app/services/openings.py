"""Opening library, recognition and trainer logic."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Optional

import chess

from app.config import APP_DATA_DIR
from app.db import connect, now_iso
from app.errors import ServiceError
from app.services.rules import START_FEN


@lru_cache(maxsize=1)
def _load_openings() -> list[dict[str, Any]]:
    raw = json.loads((APP_DATA_DIR / "openings.json").read_text(encoding="utf-8"))
    openings: list[dict[str, Any]] = []
    for item in raw:
        board = chess.Board(START_FEN)
        uci_moves: list[str] = []
        for san in item["moves"]:
            move = board.parse_san(san)
            uci_moves.append(move.uci())
            board.push(move)
        enriched = dict(item)
        enriched["moves_uci"] = uci_moves
        openings.append(enriched)
    return openings


def _public(opening: dict[str, Any]) -> dict[str, Any]:
    data = dict(opening)
    data.pop("moves_uci", None)
    return data


def _progress_map() -> dict[str, dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute("SELECT opening_id, completed, best_score FROM openings_progress").fetchall()
        return {
            row["opening_id"]: {"completed": bool(row["completed"]), "best_score": row["best_score"]}
            for row in rows
        }
    finally:
        conn.close()


def get_progress(opening_id: str) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT opening_id, completed, best_score FROM openings_progress WHERE opening_id = ?",
            (opening_id,),
        ).fetchone()
        if not row:
            return {"completed": False, "best_score": 0}
        return {"completed": bool(row["completed"]), "best_score": row["best_score"]}
    finally:
        conn.close()


def list_openings() -> list[dict[str, Any]]:
    progress = _progress_map()
    result = []
    for opening in _load_openings():
        data = _public(opening)
        data["progress"] = progress.get(opening["id"], {"completed": False, "best_score": 0})
        data["line_length"] = len(opening["moves"])
        result.append(data)
    return result


def get_opening(opening_id: str) -> dict[str, Any]:
    for opening in _load_openings():
        if opening["id"] == opening_id:
            data = _public(opening)
            data["progress"] = get_progress(opening_id)
            data["line_length"] = len(opening["moves"])
            return data
    raise ServiceError("Дебют не найден", 404, "opening_not_found")


def identify_opening(moves_uci: list[str]) -> Optional[dict[str, Any]]:
    if not moves_uci:
        return None
    best: Optional[dict[str, Any]] = None
    best_len = 0
    for opening in _load_openings():
        line = opening["moves_uci"]
        prefix_len = 0
        for played, expected in zip(moves_uci, line):
            if played != expected:
                break
            prefix_len += 1
        if prefix_len > best_len:
            best = opening
            best_len = prefix_len
    if best is None or best_len == 0:
        return None
    data = _public(best)
    data["matched_plies"] = best_len
    return data


def check_opening_move(opening_id: str, ply: int, uci: str) -> dict[str, Any]:
    opening = None
    for item in _load_openings():
        if item["id"] == opening_id:
            opening = item
            break
    if opening is None:
        raise ServiceError("Дебют не найден", 404, "opening_not_found")
    moves_uci = opening["moves_uci"]
    moves_san = opening["moves"]
    if ply < 0 or ply >= len(moves_uci):
        raise ServiceError("Ход вне линии дебюта", 400, "invalid_ply")
    played = uci.strip().lower()
    expected_uci = moves_uci[ply]
    expected_san = moves_san[ply]
    correct = played == expected_uci
    progress = get_progress(opening_id)
    if correct:
        best_score = max(progress["best_score"], ply + 1)
        completed = best_score >= len(moves_uci)
        conn = connect()
        try:
            conn.execute(
                "INSERT INTO openings_progress (opening_id, completed, best_score, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(opening_id) DO UPDATE SET completed = excluded.completed, "
                "best_score = MAX(openings_progress.best_score, excluded.best_score), updated_at = excluded.updated_at",
                (opening_id, int(completed), best_score, now_iso()),
            )
            conn.commit()
        finally:
            conn.close()
        progress = {"completed": completed, "best_score": best_score}
    return {
        "correct": correct,
        "expected_uci": expected_uci,
        "expected_san": expected_san,
        "played_uci": played,
        "ply": ply,
        "next_ply": ply + 1 if correct else ply,
        "line_length": len(moves_uci),
        "progress": progress,
    }
