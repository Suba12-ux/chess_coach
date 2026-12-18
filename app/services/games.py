"""Game lifecycle, clocks, bot play, history and statistics."""

from __future__ import annotations

import secrets
import time
import uuid
from datetime import date
from typing import Any, Optional

import chess

from app.db import connect, dumps, loads, now_iso
from app.errors import ServiceError
from app.services import analysis, endgames, lessons, openings, puzzles, rules
from app.services.engine import get_engine

BOT_NAMES = {i: f"Bot L{i}" for i in range(1, 11)}


def now_ms() -> int:
    return int(time.time() * 1000)


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _normalize_time_control(tc: Optional[dict[str, Any]]) -> dict[str, Any]:
    tc = tc or {}
    initial = tc.get("initial_ms", 300000)
    if initial is not None:
        initial = int(initial)
        if initial < 100 or initial > 6 * 3600 * 1000:
            raise ServiceError("Некорректное начальное время", 400, "invalid_time_control")
    increment = int(tc.get("increment_ms", 0) or 0)
    if increment < 0 or increment > 60000:
        raise ServiceError("Некорректный инкремент", 400, "invalid_time_control")
    label = str(tc.get("label") or ("∞" if initial is None else f"{initial // 60000}+{increment // 1000}"))
    return {"initial_ms": initial, "increment_ms": increment, "label": label[:32]}


def _clock_key(color: str) -> str:
    return "white_ms" if color == "white" else "black_ms"


def _color_of_turn(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


def _load_row(game_id: str) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if row is None:
            raise ServiceError("Партия не найдена", 404, "game_not_found")
        return dict(row)
    finally:
        conn.close()


def _decode(row: dict[str, Any]) -> dict[str, Any]:
    game = dict(row)
    game["moves_uci"] = loads(row.get("moves_uci"), [])
    game["moves_san"] = loads(row.get("moves_san"), [])
    game["clock_history"] = loads(row.get("clock_history"), [])
    game["time_control"] = loads(row.get("time_control"), {"initial_ms": 300000, "increment_ms": 0, "label": "5+0"})
    game["meta"] = loads(row.get("meta"), {})
    game["review"] = loads(row.get("review"), None) if row.get("review") else None
    return game


def _decode_game_row(row: dict[str, Any]) -> dict[str, Any]:
    return _decode(row)


def _persist(game: dict[str, Any], insert: bool = False) -> None:
    conn = connect()
    try:
        payload = (
            game["mode"], game["white_name"], game["black_name"], game.get("white_id"),
            game.get("black_id"), game.get("local_side"), game.get("bot_color"),
            int(game.get("bot_level") or 1), game["start_fen"], dumps(game["moves_uci"]),
            dumps(game["moves_san"]), dumps(game.get("clock_history", [])), game.get("pgn", ""),
            game.get("result"), game.get("result_reason"), game["status"],
            dumps(game["time_control"]), game.get("white_ms"), game.get("black_ms"),
            int(game.get("increment_ms") or 0), game.get("last_move_at"),
            game.get("opening_id"), game.get("opening_name"), game.get("opening_eco"),
            game.get("accuracy_white"), game.get("accuracy_black"),
            dumps(game["review"]) if game.get("review") else None,
            dumps(game.get("meta", {})), now_iso(), game["id"],
        )
        if insert:
            payload = payload[:28] + (game.get("created_at") or now_iso(), payload[28], payload[29])
            placeholders = ", ".join(["?"] * 31)
            conn.execute(
                "INSERT INTO games (mode, white_name, black_name, white_id, black_id, local_side, "
                "bot_color, bot_level, start_fen, moves_uci, moves_san, clock_history, pgn, result, "
                "result_reason, status, time_control, white_ms, black_ms, increment_ms, last_move_at, "
                "opening_id, opening_name, opening_eco, accuracy_white, accuracy_black, review, meta, "
                f"created_at, updated_at, id) VALUES ({placeholders})",
                payload,
            )
        else:
            conn.execute(
                "UPDATE games SET mode=?, white_name=?, black_name=?, white_id=?, black_id=?, "
                "local_side=?, bot_color=?, bot_level=?, start_fen=?, moves_uci=?, moves_san=?, "
                "clock_history=?, pgn=?, result=?, result_reason=?, status=?, time_control=?, "
                "white_ms=?, black_ms=?, increment_ms=?, last_move_at=?, opening_id=?, opening_name=?, "
                "opening_eco=?, accuracy_white=?, accuracy_black=?, review=?, meta=?, updated_at=? WHERE id=?",
                payload,
            )
        conn.commit()
    finally:
        conn.close()


def _board(game: dict[str, Any]) -> chess.Board:
    return rules.board_from_moves(game["start_fen"], game["moves_uci"])


def _refresh_pgn(game: dict[str, Any]) -> None:
    headers = {
        "White": game["white_name"],
        "Black": game["black_name"],
        "Result": game.get("result") or "*",
        "Date": date.today().strftime("%Y.%m.%d"),
    }
    if game.get("opening_name"):
        opening_name = loads(game["opening_name"], game["opening_name"])
        if isinstance(opening_name, dict):
            opening_name = opening_name.get("en") or opening_name.get("ru") or ""
        if opening_name:
            headers["Opening"] = opening_name
    game["pgn"] = rules.build_pgn(game["start_fen"], game["moves_uci"], game.get("result"), headers)


def _serialize(game: dict[str, Any], now: Optional[int] = None) -> dict[str, Any]:
    now = now if now is not None else now_ms()
    board = _board(game)
    tc = game["time_control"]
    timed = tc.get("initial_ms") is not None
    white_ms = game.get("white_ms")
    black_ms = game.get("black_ms")
    if timed and game["status"] == "active" and game.get("last_move_at") is not None:
        elapsed = max(0, now - int(game["last_move_at"]))
        if board.turn == chess.WHITE:
            white_ms = max(0, int(white_ms or 0) - elapsed)
        else:
            black_ms = max(0, int(black_ms or 0) - elapsed)
    history = []
    temp = rules.new_board(game["start_fen"])
    for index, (uci, san) in enumerate(zip(game["moves_uci"], game["moves_san"])):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        fen_before = temp.fen()
        history.append({
            "ply": index,
            "move_number": index // 2 + 1,
            "side": "white" if temp.turn == chess.WHITE else "black",
            "san": san,
            "uci": uci,
            "from": chess.square_name(move.from_square),
            "to": chess.square_name(move.to_square),
            "promotion": chess.piece_symbol(move.promotion) if move.promotion else None,
            "fen_before": fen_before,
        })
        try:
            temp.push(move)
        except Exception:  # noqa: BLE001
            break
        history[-1]["fen_after"] = temp.fen()
    opening = None
    if game.get("opening_id") or game.get("opening_name"):
        opening = {
            "id": game.get("opening_id"),
            "name": loads(game.get("opening_name"), game.get("opening_name")),
            "eco": game.get("opening_eco"),
        }
    active = game["status"] == "active"
    return {
        "id": game["id"],
        "mode": game["mode"],
        "status": game["status"],
        "result": game.get("result"),
        "result_reason": game.get("result_reason"),
        "white_name": game["white_name"],
        "black_name": game["black_name"],
        "white_id": game.get("white_id"),
        "black_id": game.get("black_id"),
        "local_side": game.get("local_side"),
        "bot_color": game.get("bot_color"),
        "bot_level": game.get("bot_level"),
        "start_fen": game["start_fen"],
        "fen": board.fen(),
        "turn": _color_of_turn(board),
        "in_check": board.is_check(),
        "legal_moves": rules.legal_moves_uci(board) if active else [],
        "last_move": history[-1] if history else None,
        "move_history": history,
        "moves_uci": game["moves_uci"],
        "moves_san": game["moves_san"],
        "pgn": game.get("pgn", ""),
        "claimable_draw": rules.claimable_draw_reason(board) if active else None,
        "time_control": tc,
        "timed": timed,
        "white_ms": white_ms,
        "black_ms": black_ms,
        "increment_ms": game.get("increment_ms", 0),
        "server_time": now,
        "opening": opening,
        "accuracy_white": game.get("accuracy_white"),
        "accuracy_black": game.get("accuracy_black"),
        "review": game.get("review"),
        "endgame": game["meta"].get("endgame") if game.get("meta") else None,
        "created_at": game.get("created_at"),
        "updated_at": game.get("updated_at"),
    }


def _finish(game: dict[str, Any], result: str, reason: str) -> None:
    game["status"] = "finished"
    game["result"] = result
    game["result_reason"] = reason
    game["last_move_at"] = None


def _sync_timeout(game: dict[str, Any]) -> bool:
    """Return True if the game was finished by timeout."""
    if game["status"] != "active":
        return False
    tc = game["time_control"]
    if tc.get("initial_ms") is None or game.get("last_move_at") is None:
        return False
    board = _board(game)
    now = now_ms()
    elapsed = max(0, now - int(game["last_move_at"]))
    side = _color_of_turn(board)
    key = _clock_key(side)
    remaining = int(game.get(key) or 0) - elapsed
    if remaining > 0:
        return False
    game[key] = 0
    result, reason = rules.timeout_result(board, side)
    _finish(game, result, reason)
    _refresh_pgn(game)
    _persist(game)
    return True


def get_game(game_id: str) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    _sync_timeout(game)
    return _serialize(game)


def _serialize_for_row(row: dict[str, Any]) -> dict[str, Any]:
    game = _decode(row)
    return _serialize(game)


def _set_opening(game: dict[str, Any]) -> None:
    opening = openings.identify_opening(game["moves_uci"])
    if opening:
        game["opening_id"] = opening["id"]
        game["opening_name"] = dumps(opening["name"])
        game["opening_eco"] = opening["eco"]
    else:
        game["opening_id"] = None
        game["opening_name"] = None
        game["opening_eco"] = None


def _complete_endgame(game: dict[str, Any], evaluation: dict[str, Any], board: chess.Board) -> None:
    endgame_meta = game["meta"]["endgame"]
    endgame_meta["status"] = evaluation["status"]
    endgame_meta["reason"] = evaluation["reason"]
    endgame_meta["player_moves"] = evaluation["player_moves"]
    endgame_meta["max_moves"] = evaluation["max_moves"]
    goal = endgame_meta.get("goal")
    player_color = endgame_meta.get("player_color", "white")
    if evaluation["status"] == "success":
        if goal == "draw":
            result = rules.RESULT_DRAW
        else:
            result = rules.RESULT_WHITE if player_color == "white" else rules.RESULT_BLACK
        _finish(game, result, "objective_achieved")
    else:
        result = rules.RESULT_BLACK if player_color == "white" else rules.RESULT_WHITE
        _finish(game, result, "objective_failed")
    if not endgame_meta.get("recorded"):
        endgames.record_result(endgame_meta["id"], evaluation["status"], len(game["moves_uci"]))
        endgame_meta["recorded"] = True
    _refresh_pgn(game)


def _evaluate_endgame(game: dict[str, Any], board: chess.Board, last_uci: Optional[str]) -> None:
    if not game.get("meta", {}).get("endgame"):
        return
    endgame_meta = game["meta"]["endgame"]
    if endgame_meta.get("status") in ("success", "failed"):
        return
    evaluation = endgames.evaluate_objective(endgame_meta, board, game["moves_uci"], last_uci)
    if evaluation["status"] in ("success", "failed"):
        _complete_endgame(game, evaluation, board)
    else:
        endgame_meta.update({
            "status": "ongoing",
            "player_moves": evaluation["player_moves"],
            "max_moves": evaluation["max_moves"],
            "reason": evaluation["reason"],
        })


def _apply_single(game: dict[str, Any], uci: str) -> bool:
    """Apply one move to an active game. Returns False if game finished without move."""
    if game["status"] != "active":
        return False
    board = _board(game)
    now = now_ms()
    side = _color_of_turn(board)
    key = _clock_key(side)
    timed = game["time_control"].get("initial_ms") is not None
    if timed:
        elapsed = max(0, now - int(game.get("last_move_at") or now))
        remaining = int(game.get(key) or 0) - elapsed
        if remaining <= 0:
            game[key] = 0
            result, reason = rules.timeout_result(board, side)
            _finish(game, result, reason)
            _refresh_pgn(game)
            return False
        game[key] = remaining + int(game.get("increment_ms") or 0)
        game["last_move_at"] = now
    try:
        move, san = rules.apply_uci(board, uci)
    except ServiceError:
        raise
    game["moves_uci"].append(move.uci())
    game["moves_san"].append(san)
    game["clock_history"].append({
        "white_ms": game.get("white_ms"),
        "black_ms": game.get("black_ms"),
        "last_move_at": game.get("last_move_at"),
    })
    _set_opening(game)
    end = rules.game_end(board)
    if end:
        _finish(game, end[0], end[1])
    elif timed:
        game["last_move_at"] = now
    _evaluate_endgame(game, board, move.uci())
    if game["status"] != "finished" and not end:
        if timed and game.get("last_move_at") is None:
            game["last_move_at"] = now
    _refresh_pgn(game)
    return True


def _advance_bot(game: dict[str, Any]) -> None:
    board = _board(game)
    if game["status"] != "active" or game.get("mode") not in ("bot", "endgame"):
        return
    bot_color = game.get("bot_color")
    if not bot_color or _color_of_turn(board) != bot_color:
        return
    try:
        choice = get_engine().choose_move(board.fen(), level=int(game.get("bot_level") or 3))
        uci = choice["move_uci"]
    except Exception:  # noqa: BLE001
        legal = rules.legal_moves_uci(board)
        if not legal:
            return
        uci = secrets.choice(legal)
    _apply_single(game, uci)


def _new_game_record(
    mode: str,
    start_fen: str,
    white_name: str,
    black_name: str,
    white_id: Optional[str],
    black_id: Optional[str],
    local_side: Optional[str],
    bot_color: Optional[str],
    bot_level: int,
    time_control: dict[str, Any],
    meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    tc = _normalize_time_control(time_control)
    initial = tc["initial_ms"]
    now = now_ms()
    game = {
        "id": _new_id(),
        "mode": mode,
        "white_name": white_name[:40] or "White",
        "black_name": black_name[:40] or "Black",
        "white_id": white_id,
        "black_id": black_id,
        "local_side": local_side,
        "bot_color": bot_color,
        "bot_level": max(1, min(10, int(bot_level))),
        "start_fen": rules.new_board(start_fen).fen(),
        "moves_uci": [],
        "moves_san": [],
        "clock_history": [],
        "pgn": "",
        "result": None,
        "result_reason": None,
        "status": "active",
        "time_control": tc,
        "white_ms": initial,
        "black_ms": initial,
        "increment_ms": tc["increment_ms"],
        "last_move_at": now if initial is not None else None,
        "opening_id": None,
        "opening_name": None,
        "opening_eco": None,
        "accuracy_white": None,
        "accuracy_black": None,
        "review": None,
        "meta": meta or {},
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _refresh_pgn(game)
    return game


def create_game(
    mode: str,
    color: str = "white",
    bot_level: int = 3,
    time_control: Optional[dict[str, Any]] = None,
    player_name: str = "Player",
    player_id: Optional[str] = None,
) -> dict[str, Any]:
    if mode not in ("bot", "local"):
        raise ServiceError("Неподдерживаемый режим игры", 400, "invalid_mode")
    tc = _normalize_time_control(time_control)
    name = (player_name or "Player").strip()[:40] or "Player"
    if mode == "bot":
        chosen = secrets.choice(["white", "black"]) if color == "random" else color
        if chosen not in ("white", "black"):
            raise ServiceError("Некорректный выбор цвета", 400, "invalid_color")
        bot_color = "black" if chosen == "white" else "white"
        bot_name = BOT_NAMES.get(bot_level, f"Bot L{bot_level}")
        white_name, black_name = (name, bot_name) if chosen == "white" else (bot_name, name)
        white_id, black_id = (player_id, None) if chosen == "white" else (None, player_id)
        game = _new_game_record(
            "bot", rules.START_FEN, white_name, black_name, white_id, black_id,
            chosen, bot_color, bot_level, tc, {"live_eval": True},
        )
    else:
        game = _new_game_record(
            "local", rules.START_FEN, "White", "Black", None, None,
            None, None, 1, tc, {"live_eval": True},
        )
    _persist(game, insert=True)
    if mode == "bot":
        _advance_bot(game)
        _persist(game)
    return _serialize(game)


def create_endgame_game(
    endgame_id: str,
    player_name: str = "Player",
    player_id: Optional[str] = None,
) -> dict[str, Any]:
    config = endgames.get_endgame(endgame_id)
    player_color = config["player_color"]
    bot_color = "black" if player_color == "white" else "white"
    name = (player_name or "Player").strip()[:40] or "Player"
    bot_name = "Endgame Coach"
    white_name, black_name = (name, bot_name) if player_color == "white" else (bot_name, name)
    white_id, black_id = (player_id, None) if player_color == "white" else (None, player_id)
    meta = {
        "endgame": {
            "id": config["id"],
            "title": config["title"],
            "goal": config["goal"],
            "player_color": player_color,
            "max_moves": config["max_moves"],
            "player_moves": 0,
            "status": "ongoing",
            "reason": None,
            "recorded": False,
            "hint": config.get("hint"),
        }
    }
    game = _new_game_record(
        "endgame", config["fen"], white_name, black_name, white_id, black_id,
        player_color, bot_color, 6, {"initial_ms": None, "increment_ms": 0, "label": "∞"}, meta,
    )
    _persist(game, insert=True)
    _advance_bot(game)
    _persist(game)
    return _serialize(game)


def create_online_game(
    white_name: str,
    black_name: str,
    white_id: Optional[str],
    black_id: Optional[str],
    time_control: dict[str, Any],
) -> dict[str, Any]:
    tc = _normalize_time_control(time_control)
    game = _new_game_record(
        "online", rules.START_FEN, white_name, black_name, white_id, black_id,
        None, None, 1, tc, {"live_eval": False},
    )
    _persist(game, insert=True)
    return _serialize(game)


def move_game(game_id: str, uci: str) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    if game["status"] == "active" and _sync_timeout(game):
        return _serialize(game)
    if game["status"] != "active":
        return _serialize(game)
    board = _board(game)
    if game["mode"] in ("bot", "endgame"):
        if _color_of_turn(board) != game.get("local_side"):
            raise ServiceError("Сейчас ход соперника", 409, "not_your_turn")
    _apply_single(game, uci)
    if game["status"] == "active":
        _advance_bot(game)
    _persist(game)
    return _serialize(game)


def _online_move(game: dict[str, Any], side: str, uci: str) -> dict[str, Any]:
    if game["status"] != "active":
        return _serialize(game)
    board = _board(game)
    if _color_of_turn(board) != side:
        raise ServiceError("Сейчас ход соперника", 409, "not_your_turn")
    _apply_single(game, uci)
    _persist(game)
    return _serialize(game)


def resign_game(game_id: str, side: Optional[str] = None) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    if game["status"] != "active":
        return _serialize(game)
    board = _board(game)
    side = side or game.get("local_side") or _color_of_turn(board)
    if side not in ("white", "black"):
        raise ServiceError("Некорректная сторона", 400, "invalid_side")
    _finish(game, rules.winner_for_resign(board, side), "resignation")
    _refresh_pgn(game)
    _persist(game)
    return _serialize(game)


def draw_game(game_id: str, action: str = "offer", side: Optional[str] = None) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    if game["status"] != "active":
        return _serialize(game)
    board = _board(game)
    mode = game["mode"]
    if action == "decline":
        result = _serialize(game)
        result["draw_offer_result"] = "declined"
        return result
    if mode == "local" or action == "accept":
        _finish(game, rules.RESULT_DRAW, "agreement")
        _refresh_pgn(game)
        _persist(game)
        result = _serialize(game)
        result["draw_offer_result"] = "accepted"
        return result
    if mode == "bot":
        bot_color = game.get("bot_color") or "black"
        try:
            analysis_result = analysis.analyze_position(board.fen(), depth=None, movetime_ms=120, multipv=1)
            ev = analysis_result["eval"]
            cp = float(ev.get("raw_cp") or 0)
            if ev.get("mate") is not None:
                bot_cp = 10000.0 if (ev["mate"] > 0) == (bot_color == "white") else -10000.0
            else:
                bot_cp = cp if bot_color == "white" else -cp
        except Exception:  # noqa: BLE001
            bot_cp = 0.0
        if bot_cp <= -250:
            _finish(game, rules.RESULT_DRAW, "agreement")
            _refresh_pgn(game)
            _persist(game)
            result = _serialize(game)
            result["draw_offer_result"] = "accepted"
            return result
        result = _serialize(game)
        result["draw_offer_result"] = "declined"
        return result
    result = _serialize(game)
    result["draw_offer_result"] = "declined"
    return result


def claim_draw(game_id: str) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    if game["status"] != "active":
        return _serialize(game)
    board = _board(game)
    reason = rules.claimable_draw_reason(board)
    if not reason:
        raise ServiceError("Сейчас нельзя заявить ничью по правилам", 400, "no_draw_claim")
    _finish(game, rules.RESULT_DRAW, reason)
    _refresh_pgn(game)
    _persist(game)
    return _serialize(game)


def undo_move(game_id: str) -> dict[str, Any]:
    game = _decode(_load_row(game_id))
    if game["status"] != "active":
        raise ServiceError("Отмена хода доступна только в активной партии", 409, "game_finished")
    if game["mode"] not in ("local", "bot"):
        raise ServiceError("Отмена хода недоступна в этом режиме", 400, "undo_not_allowed")
    if not game["moves_uci"]:
        raise ServiceError("Ходов для отмены нет", 400, "no_moves")
    count = 1
    if game["mode"] == "bot":
        board = _board(game)
        last_side = "black" if _color_of_turn(board) == "white" else "white"
        if last_side != game.get("local_side"):
            if len(game["moves_uci"]) < 2:
                raise ServiceError("Ходов для отмены нет", 400, "no_moves")
            count = 2
    game["moves_uci"] = game["moves_uci"][:-count]
    game["moves_san"] = game["moves_san"][:-count]
    game["clock_history"] = game.get("clock_history", [])[:-count]
    if game["clock_history"]:
        snapshot = game["clock_history"][-1]
        game["white_ms"] = snapshot.get("white_ms")
        game["black_ms"] = snapshot.get("black_ms")
        game["last_move_at"] = snapshot.get("last_move_at")
    else:
        initial = game["time_control"].get("initial_ms")
        game["white_ms"] = initial
        game["black_ms"] = initial
        game["last_move_at"] = now_ms() if initial is not None else None
    if game["time_control"].get("initial_ms") is not None:
        game["last_move_at"] = now_ms()
    game["status"] = "active"
    game["result"] = None
    game["result_reason"] = None
    _set_opening(game)
    _refresh_pgn(game)
    _persist(game)
    return _serialize(game)


def import_pgn(
    pgn_text: str,
    white_name: str = "White",
    black_name: str = "Black",
    player_id: Optional[str] = None,
) -> dict[str, Any]:
    parsed = rules.parse_pgn(pgn_text)
    headers = parsed.get("headers") or {}
    board = parsed["board"]
    end = rules.game_end(board)
    result = parsed.get("result")
    if result not in (rules.RESULT_WHITE, rules.RESULT_BLACK, rules.RESULT_DRAW):
        result = end[0] if end else None
    reason = end[1] if end else None
    w_name = (headers.get("White") or white_name or "White")[:40]
    b_name = (headers.get("Black") or black_name or "Black")[:40]
    game = _new_game_record(
        "import", parsed["start_fen"], w_name, b_name, None, None,
        None, None, 1, {"initial_ms": None, "increment_ms": 0, "label": "PGN"},
    )
    game["moves_uci"] = parsed["moves_uci"]
    game["moves_san"] = parsed["moves_san"]
    game["status"] = "finished"
    game["result"] = result
    game["result_reason"] = reason or "import"
    game["last_move_at"] = None
    game["pgn"] = pgn_text.strip()
    _set_opening(game)
    _persist(game, insert=True)
    return _serialize(game)


def list_games(
    mode: Optional[str] = None,
    result: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if mode:
        clauses.append("mode = ?")
        params.append(mode)
    if result:
        clauses.append("result = ?")
        params.append(result)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    conn = connect()
    try:
        rows = conn.execute(
            f"SELECT * FROM games {where} ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
        return [_serialize(_decode(dict(row))) for row in rows]
    finally:
        conn.close()


def delete_game(game_id: str) -> None:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM games WHERE id = ?", (game_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise ServiceError("Партия не найдена", 404, "game_not_found")
    finally:
        conn.close()


def _summary_fields(game: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": game["id"],
        "mode": game["mode"],
        "white_name": game["white_name"],
        "black_name": game["black_name"],
        "result": game.get("result"),
        "result_reason": game.get("result_reason"),
        "status": game["status"],
        "created_at": game.get("created_at"),
        "time_control": game["time_control"],
        "opening_name": loads(game.get("opening_name"), game.get("opening_name")),
        "accuracy_white": game.get("accuracy_white"),
        "accuracy_black": game.get("accuracy_black"),
    }


def get_stats(player_id: Optional[str] = None) -> dict[str, Any]:
    conn = connect()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM games").fetchall()]
    finally:
        conn.close()
    games = [_decode(row) for row in rows]
    total = len(games)
    finished = [g for g in games if g["status"] == "finished"]
    wins = losses = draws = 0
    accuracies: list[float] = []
    for game in finished:
        side = None
        if game["mode"] in ("bot", "endgame"):
            side = game.get("local_side")
        elif game["mode"] == "online" and player_id:
            if game.get("white_id") == player_id:
                side = "white"
            elif game.get("black_id") == player_id:
                side = "black"
        if not side:
            continue
        result = game.get("result")
        if result == rules.RESULT_DRAW:
            draws += 1
        elif (side == "white" and result == rules.RESULT_WHITE) or (side == "black" and result == rules.RESULT_BLACK):
            wins += 1
        elif result in (rules.RESULT_WHITE, rules.RESULT_BLACK):
            losses += 1
        acc = game.get("accuracy_white") if side == "white" else game.get("accuracy_black")
        if acc is not None:
            accuracies.append(float(acc))
    recent = sorted(games, key=lambda g: (g.get("created_at") or "", g["id"]), reverse=True)[:6]
    puzzle_state = puzzles.get_state()
    chapters = lessons.list_chapters()
    all_lessons = [les for ch in chapters for les in ch["lessons"]]
    lessons_completed = sum(1 for les in all_lessons if les["progress"]["completed"])
    openings_list = openings.list_openings()
    openings_completed = sum(1 for o in openings_list if o["progress"]["completed"])
    endgames_list = endgames.list_endgames()
    endgame_successes = sum(e["stats"]["successes"] for e in endgames_list)
    endgame_attempts = sum(e["stats"]["attempts"] for e in endgames_list)
    return {
        "total_games": total,
        "finished_games": len(finished),
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "accuracy_avg": round(sum(accuracies) / len(accuracies), 1) if accuracies else None,
        "puzzles": puzzle_state,
        "lessons": {"completed": lessons_completed, "total": len(all_lessons)},
        "openings": {"completed": openings_completed, "total": len(openings_list)},
        "endgames": {"successes": endgame_successes, "attempts": endgame_attempts, "total": len(endgames_list)},
        "recent_games": [_summary_fields(g) for g in recent],
    }
