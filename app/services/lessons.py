"""Interactive lessons and progress tracking."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Optional

from app.config import APP_DATA_DIR
from app.db import connect, now_iso
from app.errors import ServiceError
from app.services import rules


@lru_cache(maxsize=1)
def _load_chapters() -> list[dict[str, Any]]:
    return json.loads((APP_DATA_DIR / "lessons.json").read_text(encoding="utf-8"))["chapters"]


def _lessons_index() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    index: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for chapter in _load_chapters():
        for lesson in chapter["lessons"]:
            index[lesson["id"]] = (chapter, lesson)
    return index


def _progress_map() -> dict[str, dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute("SELECT lesson_id, step, completed FROM lessons_progress").fetchall()
        return {
            row["lesson_id"]: {"step": row["step"], "completed": bool(row["completed"])}
            for row in rows
        }
    finally:
        conn.close()


def get_progress(lesson_id: str) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT step, completed FROM lessons_progress WHERE lesson_id = ?", (lesson_id,)
        ).fetchone()
        if not row:
            return {"step": 0, "completed": False}
        return {"step": row["step"], "completed": bool(row["completed"])}
    finally:
        conn.close()


def _find(lesson_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    item = _lessons_index().get(lesson_id)
    if item is None:
        raise ServiceError("Урок не найден", 404, "lesson_not_found")
    return item


def _summary(chapter: dict[str, Any], lesson: dict[str, Any], progress: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": lesson["id"],
        "chapter_id": chapter["id"],
        "title": lesson["title"],
        "description": lesson["description"],
        "step_count": len(lesson["steps"]),
        "progress": progress,
    }


def list_chapters() -> list[dict[str, Any]]:
    progress = _progress_map()
    chapters = []
    for chapter in _load_chapters():
        lessons = []
        for lesson in chapter["lessons"]:
            p = progress.get(lesson["id"], {"step": 0, "completed": False})
            lessons.append(_summary(chapter, lesson, p))
        chapters.append({
            "id": chapter["id"],
            "title": chapter["title"],
            "description": chapter["description"],
            "lessons": lessons,
        })
    return chapters


def get_lesson(lesson_id: str) -> dict[str, Any]:
    chapter, lesson = _find(lesson_id)
    data = dict(lesson)
    data["chapter_id"] = chapter["id"]
    data["chapter_title"] = chapter["title"]
    data["step_count"] = len(lesson["steps"])
    data["progress"] = get_progress(lesson_id)
    return data


def _save_progress(lesson_id: str, step: int, completed: bool) -> dict[str, Any]:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO lessons_progress (lesson_id, step, completed, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(lesson_id) DO UPDATE SET step = excluded.step, "
            "completed = MAX(lessons_progress.completed, excluded.completed), updated_at = excluded.updated_at",
            (lesson_id, step, int(completed), now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"step": step, "completed": completed}


def check_step(
    lesson_id: str,
    step: int,
    uci: Optional[str] = None,
    answer: Optional[str] = None,
) -> dict[str, Any]:
    _, lesson = _find(lesson_id)
    steps = lesson["steps"]
    if step < 0 or step >= len(steps):
        raise ServiceError("Шаг урока не найден", 400, "invalid_step")
    current = steps[step]
    kind = current["kind"]
    progress = get_progress(lesson_id)

    if kind == "read":
        next_step = max(progress["step"], step + 1)
        completed = next_step >= len(steps)
        progress = _save_progress(lesson_id, min(next_step, len(steps)), completed)
        return {
            "correct": True,
            "kind": kind,
            "message": {"ru": "Готово, переходим дальше.", "en": "Done, moving on."},
            "progress": progress,
        }

    if kind == "quiz":
        if not answer:
            raise ServiceError("Выберите вариант ответа", 400, "no_answer")
        correct = answer == current["correct"]
        if not correct:
            return {
                "correct": False,
                "kind": kind,
                "message": {"ru": "Не совсем. Попробуйте другой вариант.", "en": "Not quite. Try another option."},
                "progress": progress,
            }
        next_step = max(progress["step"], step + 1)
        completed = next_step >= len(steps)
        progress = _save_progress(lesson_id, min(next_step, len(steps)), completed)
        return {
            "correct": True,
            "kind": kind,
            "message": current.get("explanation", {"ru": "Верно!", "en": "Correct!"}),
            "progress": progress,
        }

    if kind == "move":
        if not uci:
            raise ServiceError("Ход не передан", 400, "no_move")
        board = rules.new_board(current["fen"])
        move, san = rules.apply_uci(board, uci)
        expected_uci = current["uci"]
        if move.uci() != expected_uci:
            return {
                "correct": False,
                "kind": kind,
                "uci": move.uci(),
                "san": san,
                "message": {"ru": "Это не тот ход. Попробуйте ещё раз.", "en": "That is not the move. Try again."},
                "hint": current.get("hint", {"ru": "", "en": ""}),
                "fen": current["fen"],
                "progress": progress,
            }
        expected_board = rules.new_board(current["fen"])
        expected_move, expected_san = rules.apply_uci(expected_board, expected_uci)
        next_step = max(progress["step"], step + 1)
        completed = next_step >= len(steps)
        progress = _save_progress(lesson_id, min(next_step, len(steps)), completed)
        return {
            "correct": True,
            "kind": kind,
            "uci": move.uci(),
            "san": san,
            "expected_uci": expected_uci,
            "expected_san": expected_san,
            "fen_after": expected_board.fen(),
            "message": current.get("success", {"ru": "Верно!", "en": "Correct!"}),
            "progress": progress,
        }

    raise ServiceError("Неизвестный тип шага урока", 500, "invalid_lesson")


def reset_lesson(lesson_id: str) -> dict[str, Any]:
    _find(lesson_id)
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO lessons_progress (lesson_id, step, completed, updated_at) VALUES (?, 0, 0, ?) "
            "ON CONFLICT(lesson_id) DO UPDATE SET step = 0, completed = 0, updated_at = excluded.updated_at",
            (lesson_id, now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"step": 0, "completed": False}
