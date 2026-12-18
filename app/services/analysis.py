"""Position evaluation, move quality classification and game review jobs."""

from __future__ import annotations

import json
import math
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

import chess

from app.db import connect, dumps, loads, now_iso
from app.errors import ServiceError
from app.services import openings, rules
from app.services.engine import EngineService, get_engine

CLASSIFICATIONS = ["best", "excellent", "good", "inaccuracy", "mistake", "blunder"]
CLASSIFICATION_THRESHOLDS = [
    (10.0, "best"),
    (40.0, "excellent"),
    (100.0, "good"),
    (200.0, "inaccuracy"),
    (350.0, "mistake"),
]


def eval_to_white_cp(score_cp: Optional[int], mate: Optional[int]) -> float:
    if mate is not None:
        if mate > 0:
            return 10000.0 - abs(int(mate)) * 10.0
        if mate < 0:
            return -(10000.0 - abs(int(mate)) * 10.0)
        return 0.0
    cp = float(score_cp or 0)
    return max(-10000.0, min(10000.0, cp))


def win_prob_white(score_cp: Optional[int], mate: Optional[int]) -> float:
    if mate is not None:
        if mate > 0:
            return 100.0
        if mate < 0:
            return 0.0
        return 50.0
    cp = max(-10000.0, min(10000.0, float(score_cp or 0)))
    return 100.0 / (1.0 + math.exp(-0.00368208 * cp))


def format_eval(score_cp: Optional[int], mate: Optional[int]) -> str:
    if mate is not None:
        return f"{'+' if mate > 0 else '-'}M{abs(int(mate))}"
    cp = float(score_cp or 0)
    if abs(cp) >= 9999:
        return "+M" if cp > 0 else "-M"
    pawns = cp / 100.0
    if abs(pawns) < 0.005:
        return "0.00"
    return f"{pawns:+.2f}"


def eval_info(score_cp: Optional[int], mate: Optional[int]) -> dict[str, Any]:
    cp_float = eval_to_white_cp(score_cp, mate)
    display_cp = None if mate is not None else (int(score_cp) if score_cp is not None else 0)
    return {
        "score_cp": display_cp if mate is None else None,
        "mate": mate,
        "white_win_pct": round(win_prob_white(score_cp, mate), 2),
        "text": format_eval(display_cp, mate),
        "raw_cp": round(cp_float, 1),
    }


def _terminal_eval(board: chess.Board) -> dict[str, Any]:
    if board.is_checkmate():
        white_won = board.turn == chess.BLACK
        cp = 10000 if white_won else -10000
        return {"score_cp": cp, "mate": None}
    return {"score_cp": 0, "mate": None}


def _first_eval(result: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not result:
        return None
    lines = result.get("lines") or []
    if not lines:
        return None
    first = lines[0]
    return {"score_cp": first.get("score_cp"), "mate": first.get("mate")}


def _board_terminal(board: chess.Board) -> bool:
    return bool(
        board.is_checkmate()
        or board.is_stalemate()
        or board.is_insufficient_material()
        or board.is_seventyfive_moves()
        or board.is_fivefold_repetition()
    )


def position_analysis(
    engine: EngineService,
    fen: str,
    depth: Optional[int],
    movetime_ms: Optional[int],
    multipv: int = 1,
) -> dict[str, Any]:
    board = rules.new_board(fen)
    if _board_terminal(board):
        ev = _terminal_eval(board)
        info = eval_info(ev["score_cp"], ev["mate"])
        return {
            "fen": board.fen(),
            "engine": "terminal",
            "engine_name": "terminal",
            "depth": 0,
            "lines": [],
            "best_move": None,
            "computed_eval": ev,
            "eval": info,
        }
    result = engine.analyse(fen, depth=depth, movetime_ms=movetime_ms, multipv=multipv)
    first = _first_eval(result) or {"score_cp": 0, "mate": None}
    result = dict(result)
    result["computed_eval"] = first
    result["eval"] = eval_info(first.get("score_cp"), first.get("mate"))
    return result


def classify_move_from_evals(
    played_uci: str,
    pre_eval: dict[str, Any],
    post_eval: dict[str, Any],
    pre_best_uci: Optional[str],
    pre_best_san: Optional[str],
    mover_color: chess.Color,
) -> dict[str, Any]:
    pre_cp_white = eval_to_white_cp(pre_eval.get("score_cp"), pre_eval.get("mate"))
    post_cp_white = eval_to_white_cp(post_eval.get("score_cp"), post_eval.get("mate"))
    pre_win_white = win_prob_white(pre_eval.get("score_cp"), pre_eval.get("mate"))
    post_win_white = win_prob_white(post_eval.get("score_cp"), post_eval.get("mate"))
    if mover_color == chess.WHITE:
        before_cp, after_cp = pre_cp_white, post_cp_white
        before_win, after_win = pre_win_white, post_win_white
    else:
        before_cp, after_cp = -pre_cp_white, -post_cp_white
        before_win, after_win = 100.0 - pre_win_white, 100.0 - post_win_white

    cp_loss = max(0.0, before_cp - after_cp)
    win_loss = max(0.0, before_win - after_win)
    played_is_best = bool(pre_best_uci and played_uci == pre_best_uci)
    if played_is_best:
        category = "best"
    elif cp_loss <= 10.0:
        category = "best"
    else:
        category = "blunder"
        for threshold, name in CLASSIFICATION_THRESHOLDS[1:]:
            if cp_loss <= threshold:
                category = name
                break
    accuracy = max(0.0, min(100.0, 100.0 * math.exp(-0.043 * win_loss)))
    if category == "best":
        accuracy = 100.0
    return {
        "classification": category,
        "cp_loss": round(cp_loss, 1),
        "win_loss": round(win_loss, 2),
        "accuracy": round(accuracy, 1),
        "is_best": played_is_best or cp_loss <= 10.0,
        "best_move_uci": pre_best_uci,
        "best_move_san": pre_best_san,
        "eval_before": eval_info(pre_eval.get("score_cp"), pre_eval.get("mate")),
        "eval_after": eval_info(post_eval.get("score_cp"), post_eval.get("mate")),
    }


def analyze_position(
    fen: str,
    depth: Optional[int] = None,
    movetime_ms: Optional[int] = None,
    multipv: int = 3,
) -> dict[str, Any]:
    engine = get_engine()
    result = position_analysis(engine, fen, depth, movetime_ms, multipv)
    lines = []
    for line in result.get("lines") or []:
        enriched = dict(line)
        enriched["eval"] = eval_info(line.get("score_cp"), line.get("mate"))
        enriched["eval_text"] = enriched["eval"]["text"]
        lines.append(enriched)
    result["lines"] = lines
    result["best_move"] = lines[0] if lines else None
    result["eval_text"] = result["eval"]["text"]
    return result


def analyze_move_quality(
    fen_before: str,
    uci: str,
    depth: Optional[int] = None,
    movetime_ms: Optional[int] = None,
) -> dict[str, Any]:
    board = rules.new_board(fen_before)
    mover_color = board.turn
    move, san = rules.apply_uci(board, uci)
    fen_after = board.fen()
    engine = get_engine()
    pre_depth = depth
    pre_time = movetime_ms if movetime_ms is not None else (150 if depth is None else None)
    pre = position_analysis(engine, fen_before, pre_depth, pre_time, multipv=1)
    post = position_analysis(engine, fen_after, pre_depth, pre_time, multipv=1)
    pre_eval = pre["computed_eval"]
    post_eval = post["computed_eval"]
    pre_best = pre.get("best_move") or {}
    classified = classify_move_from_evals(
        move.uci(),
        pre_eval,
        post_eval,
        pre_best.get("move_uci"),
        pre_best.get("move_san"),
        mover_color,
    )
    return {
        "fen_before": fen_before,
        "fen_after": fen_after,
        "uci": move.uci(),
        "san": san,
        "move": {"uci": move.uci(), "san": san, **rules.move_payload(move)},
        "engine": pre.get("engine"),
        "engine_name": pre.get("engine_name"),
        "best_line": pre.get("best_move"),
        **classified,
    }


def _empty_counts() -> dict[str, int]:
    return {name: 0 for name in CLASSIFICATIONS}


def review_positions(
    start_fen: str,
    moves_uci: list[str],
    result: Optional[str] = None,
    depth: Optional[int] = None,
    movetime_ms: Optional[int] = None,
    engine: Optional[EngineService] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> dict[str, Any]:
    engine = engine or get_engine()
    eff_depth = depth if depth is not None else 10
    eff_time = movetime_ms if movetime_ms is not None else 200
    board = rules.new_board(start_fen)
    positions: list[str] = [board.fen()]
    moves_san: list[str] = []
    move_meta: list[dict[str, Any]] = []
    for uci in moves_uci:
        mover_color = board.turn
        move, san = rules.apply_uci(board, uci)
        moves_san.append(san)
        move_meta.append({
            "uci": move.uci(),
            "san": san,
            "fen_before": positions[-1],
            "fen_after": board.fen(),
            "mover_color": mover_color,
            **rules.move_payload(move),
        })
        positions.append(board.fen())

    total_positions = len(positions)
    analyzed: list[dict[str, Any]] = []
    for index, fen in enumerate(positions):
        pos = position_analysis(engine, fen, eff_depth, eff_time, multipv=1)
        analyzed.append(pos)
        if progress_cb:
            progress_cb(index + 1, total_positions)

    records: list[dict[str, Any]] = []
    counts = {"white": _empty_counts(), "black": _empty_counts()}
    accuracies: dict[str, list[float]] = {"white": [], "black": []}
    for index, meta in enumerate(move_meta):
        pre = analyzed[index]
        post = analyzed[index + 1]
        pre_best = pre.get("best_move") or {}
        classified = classify_move_from_evals(
            meta["uci"],
            pre["computed_eval"],
            post["computed_eval"],
            pre_best.get("move_uci"),
            pre_best.get("move_san"),
            meta["mover_color"],
        )
        side = "white" if meta["mover_color"] == chess.WHITE else "black"
        counts[side][classified["classification"]] += 1
        accuracies[side].append(classified["accuracy"])
        record = {
            "ply": index,
            "move_number": index // 2 + 1,
            "side": side,
            "san": meta["san"],
            "uci": meta["uci"],
            "from": meta["from"],
            "to": meta["to"],
            "promotion": meta["promotion"],
            "fen_before": meta["fen_before"],
            "fen_after": meta["fen_after"],
            "best_line": pre_best,
            **classified,
        }
        records.append(record)

    eval_graph = []
    for index, pos in enumerate(analyzed):
        item = {"index": index, "eval": pos["eval"]}
        if index > 0:
            item["san"] = moves_san[index - 1]
        eval_graph.append(item)

    avg_white = round(sum(accuracies["white"]) / len(accuracies["white"]), 1) if accuracies["white"] else None
    avg_black = round(sum(accuracies["black"]) / len(accuracies["black"]), 1) if accuracies["black"] else None
    opening = openings.identify_opening(moves_uci)
    if opening:
        opening = {
            "id": opening["id"],
            "name": opening["name"],
            "eco": opening["eco"],
            "matched_plies": opening["matched_plies"],
        }
    first_engine = next((pos for pos in analyzed if pos.get("engine") not in (None, "terminal")), None)
    summary = {
        "accuracy_white": avg_white,
        "accuracy_black": avg_black,
        "counts": counts,
        "total_moves": len(records),
        "blunders_white": counts["white"]["blunder"],
        "blunders_black": counts["black"]["blunder"],
    }
    return {
        "start_fen": rules.new_board(start_fen).fen(),
        "moves_uci": list(moves_uci),
        "moves_san": moves_san,
        "result": result,
        "opening": opening,
        "moves": records,
        "summary": summary,
        "eval_graph": eval_graph,
        "engine": first_engine.get("engine") if first_engine else "builtin",
        "engine_name": first_engine.get("engine_name") if first_engine else "builtin",
        "depth": eff_depth,
        "movetime_ms": eff_time,
        "created_at": now_iso(),
    }


def _load_game_row(game_id: str) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if row is None:
            raise ServiceError("Партия не найдена", 404, "game_not_found")
        return dict(row)
    finally:
        conn.close()


def save_review_to_game(game_id: str, review: dict[str, Any]) -> None:
    opening = review.get("opening") or {}
    summary = review.get("summary") or {}
    conn = connect()
    try:
        conn.execute(
            "UPDATE games SET accuracy_white = ?, accuracy_black = ?, review = ?, "
            "opening_id = COALESCE(?, opening_id), opening_name = COALESCE(?, opening_name), "
            "opening_eco = COALESCE(?, opening_eco), updated_at = ? WHERE id = ?",
            (
                summary.get("accuracy_white"),
                summary.get("accuracy_black"),
                dumps(review),
                opening.get("id"),
                dumps(opening.get("name")) if isinstance(opening.get("name"), dict) else opening.get("name"),
                opening.get("eco"),
                now_iso(),
                game_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def resolve_review_payload(
    game_id: Optional[str] = None,
    pgn: Optional[str] = None,
    fen: Optional[str] = None,
) -> dict[str, Any]:
    if game_id:
        row = _load_game_row(game_id)
        moves_uci = loads(row.get("moves_uci"), [])
        return {
            "game_id": game_id,
            "start_fen": row["start_fen"],
            "moves_uci": moves_uci,
            "result": row.get("result"),
        }
    if pgn:
        parsed = rules.parse_pgn(pgn)
        result = parsed.get("result")
        if result not in (rules.RESULT_WHITE, rules.RESULT_BLACK, rules.RESULT_DRAW):
            result = None
        return {
            "game_id": None,
            "start_fen": parsed["start_fen"],
            "moves_uci": parsed["moves_uci"],
            "result": result,
        }
    if fen:
        board = rules.new_board(fen)
        return {
            "game_id": None,
            "start_fen": board.fen(),
            "moves_uci": [],
            "result": None,
        }
    raise ServiceError("Укажите game_id, PGN или FEN", 400, "no_review_source")


def review_sync(
    start_fen: str,
    moves_uci: list[str],
    result: Optional[str] = None,
    depth: Optional[int] = None,
    movetime_ms: Optional[int] = None,
    engine: Optional[EngineService] = None,
) -> dict[str, Any]:
    return review_positions(start_fen, moves_uci, result, depth, movetime_ms, engine=engine)


# --------------------------------------------------------------------------- jobs
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()
_review_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="review")


def _cleanup_jobs() -> None:
    cutoff = time.time() - 6 * 3600
    for job_id in list(_jobs):
        if _jobs[job_id].get("_created_ts", 0) < cutoff:
            _jobs.pop(job_id, None)


def _execute_job(job_id: str, payload: dict[str, Any]) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            return
        job["status"] = "running"
        job["started_at"] = now_iso()
    try:
        def progress(done: int, total: int) -> None:
            with _jobs_lock:
                current = _jobs.get(job_id)
                if current:
                    pct = 5 + int(90 * done / max(1, total))
                    current["progress"] = min(95, pct)

        review = review_positions(
            payload["start_fen"],
            payload["moves_uci"],
            payload.get("result"),
            depth=payload.get("depth"),
            movetime_ms=payload.get("movetime_ms"),
            progress_cb=progress,
        )
        if payload.get("game_id"):
            save_review_to_game(payload["game_id"], review)
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job:
                job["status"] = "done"
                job["progress"] = 100
                job["result"] = review
                job["finished_at"] = now_iso()
    except Exception as exc:  # noqa: BLE001
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job:
                job["status"] = "error"
                job["error"] = str(exc)
                job["finished_at"] = now_iso()


def start_review_job(
    game_id: Optional[str] = None,
    pgn: Optional[str] = None,
    fen: Optional[str] = None,
    depth: Optional[int] = None,
    movetime_ms: Optional[int] = None,
) -> dict[str, Any]:
    payload = resolve_review_payload(game_id=game_id, pgn=pgn, fen=fen)
    payload.update({"depth": depth, "movetime_ms": movetime_ms})
    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _cleanup_jobs()
        _jobs[job_id] = {
            "id": job_id,
            "status": "queued",
            "progress": 0,
            "created_at": now_iso(),
            "started_at": None,
            "finished_at": None,
            "error": None,
            "result": None,
            "game_id": payload.get("game_id"),
            "depth": depth,
            "movetime_ms": movetime_ms,
            "_created_ts": time.time(),
        }
    _review_executor.submit(_execute_job, job_id, payload)
    return get_job(job_id)


def get_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise ServiceError("Задание анализа не найдено", 404, "job_not_found")
        public = {key: value for key, value in job.items() if not key.startswith("_")}
        return json.loads(json.dumps(public, ensure_ascii=False))
