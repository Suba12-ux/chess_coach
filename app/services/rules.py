"""Chess rules helpers built on python-chess."""

import io
import re
from typing import Any, Optional

import chess
import chess.pgn

from app.errors import ServiceError

START_FEN = chess.STARTING_FEN
RESULT_WHITE = "1-0"
RESULT_BLACK = "0-1"
RESULT_DRAW = "1/2-1/2"


def new_board(fen: Optional[str] = None) -> chess.Board:
    try:
        board = chess.Board(fen or START_FEN)
    except ValueError as exc:
        raise ServiceError(f"Некорректная позиция FEN: {exc}", 400, "invalid_fen") from exc
    if not board.is_valid():
        raise ServiceError("Некорректная позиция FEN", 400, "invalid_fen")
    return board


def legal_moves_uci(board: chess.Board) -> list[str]:
    return sorted(move.uci() for move in board.legal_moves)


def parse_uci_move(board: chess.Board, uci: str) -> chess.Move:
    try:
        move = chess.Move.from_uci(uci.strip().lower())
    except (ValueError, chess.InvalidMoveError) as exc:
        raise ServiceError("Некорректный ход", 400, "invalid_move") from exc
    if move not in board.legal_moves:
        raise ServiceError("Недопустимый ход в этой позиции", 400, "illegal_move")
    return move


def apply_uci(board: chess.Board, uci: str) -> tuple[chess.Move, str]:
    move = parse_uci_move(board, uci)
    san = board.san(move)
    board.push(move)
    return move, san


def move_payload(move: chess.Move) -> dict[str, Any]:
    return {
        "uci": move.uci(),
        "from": chess.square_name(move.from_square),
        "to": chess.square_name(move.to_square),
        "promotion": chess.piece_symbol(move.promotion) if move.promotion else None,
    }


def game_end(board: chess.Board) -> Optional[tuple[str, str]]:
    """Return (result, reason) when the game is over automatically."""
    if board.is_checkmate():
        result = RESULT_WHITE if board.turn == chess.BLACK else RESULT_BLACK
        return result, "checkmate"
    if board.is_stalemate():
        return RESULT_DRAW, "stalemate"
    if board.is_insufficient_material():
        return RESULT_DRAW, "insufficient_material"
    if board.is_seventyfive_moves():
        return RESULT_DRAW, "seventyfive_moves"
    if board.is_fivefold_repetition():
        return RESULT_DRAW, "fivefold_repetition"
    return None


def claimable_draw_reason(board: chess.Board) -> Optional[str]:
    if board.can_claim_threefold_repetition():
        return "threefold_repetition"
    if board.can_claim_fifty_moves():
        return "fifty_moves"
    return None


def winner_for_resign(board: chess.Board, side: str) -> str:
    return RESULT_BLACK if side == "white" else RESULT_WHITE


def timeout_result(board: chess.Board, flagged_side: str) -> tuple[str, str]:
    """Flag fall: opponent wins unless they have insufficient mating material."""
    winner_color = chess.BLACK if flagged_side == "white" else chess.WHITE
    if board.has_insufficient_material(winner_color):
        return RESULT_DRAW, "timeout_insufficient_material"
    return (RESULT_WHITE if flagged_side == "black" else RESULT_BLACK), "timeout"


def board_from_moves(start_fen: str, moves_uci: list[str]) -> chess.Board:
    board = new_board(start_fen)
    for uci in moves_uci:
        apply_uci(board, uci)
    return board


def _validate_pgn_movetext(pgn_text: str, start_board: chess.Board) -> None:
    """python-chess silently ignores malformed SAN tokens, so validate movetext strictly."""
    cleaned = re.sub(r"\{[^}]*\}", " ", pgn_text)
    cleaned = re.sub(r";[^\n]*", " ", cleaned)
    cleaned = "\n".join(line for line in cleaned.splitlines() if not line.strip().startswith("["))
    previous = None
    while previous != cleaned:
        previous = cleaned
        cleaned = re.sub(r"\([^()]*\)", " ", cleaned)
    cleaned = re.sub(r"\b\d+\.(?:\.\.)?", " ", cleaned)
    board = start_board.copy(stack=False)
    for raw in cleaned.split():
        token = raw.strip()
        if token in (RESULT_WHITE, RESULT_BLACK, RESULT_DRAW, "*") or token.startswith("$"):
            continue
        token = re.sub(r"[!?]+$", "", token)
        if not token:
            continue
        try:
            board.push(board.parse_san(token))
        except Exception as exc:  # noqa: BLE001
            raise ServiceError(f"Некорректный ход в PGN: {token}", 400, "invalid_pgn") from exc


def parse_pgn(pgn_text: str, max_plies: int = 1000) -> dict[str, Any]:
    if not pgn_text or len(pgn_text) > 200000:
        raise ServiceError("PGN пустой или слишком большой", 400, "invalid_pgn")
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:  # noqa: BLE001 - parser has several exception types
        raise ServiceError(f"Не удалось прочитать PGN: {exc}", 400, "invalid_pgn") from exc
    if game is None:
        raise ServiceError("Не удалось прочитать PGN", 400, "invalid_pgn")
    board = game.board()
    if not board.is_valid():
        raise ServiceError("Некорректная начальная позиция в PGN", 400, "invalid_pgn")
    _validate_pgn_movetext(pgn_text, board)
    start_fen = board.fen()
    moves_uci: list[str] = []
    moves_san: list[str] = []
    for move in game.mainline_moves():
        if len(moves_uci) >= max_plies:
            raise ServiceError("Партия в PGN слишком длинная", 400, "invalid_pgn")
        if move not in board.legal_moves:
            raise ServiceError("В PGN есть недопустимый ход", 400, "invalid_pgn")
        moves_san.append(board.san(move))
        moves_uci.append(move.uci())
        board.push(move)
    return {
        "start_fen": start_fen,
        "moves_uci": moves_uci,
        "moves_san": moves_san,
        "headers": dict(game.headers),
        "result": game.headers.get("Result", "*"),
        "final_fen": board.fen(),
        "end_reason": game_end(board),
        "board": board,
    }


def build_pgn(
    start_fen: str,
    moves_uci: list[str],
    result: Optional[str] = None,
    headers: Optional[dict[str, str]] = None,
) -> str:
    game = chess.pgn.Game()
    game.headers["Event"] = "Chess Trainer"
    game.headers["Site"] = "local"
    game.headers["Date"] = "????.??.??"
    board = new_board(start_fen)
    if start_fen != START_FEN:
        game.setup(board)
    if headers:
        for key, value in headers.items():
            if value is not None:
                game.headers[str(key)] = str(value)
    if result:
        game.headers["Result"] = result
    node = game
    for uci in moves_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        node = node.add_variation(move)
        board.push(move)
    return str(game)
