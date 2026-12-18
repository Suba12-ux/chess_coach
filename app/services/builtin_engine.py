"""Small dependency-free fallback chess engine (negamax + alpha-beta + quiescence)."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Optional

import chess

from app.services.rules import new_board

MATE = 100000
INF = 10**9
PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


def _table(rows: list[list[int]]) -> tuple[int, ...]:
    return tuple(value for row in rows for value in row)


PAWN_PST = _table([
    [0, 0, 0, 0, 0, 0, 0, 0],
    [50, 50, 50, 50, 50, 50, 50, 50],
    [10, 10, 20, 30, 30, 20, 10, 10],
    [5, 5, 10, 25, 25, 10, 5, 5],
    [0, 0, 0, 20, 20, 0, 0, 0],
    [5, -5, -10, 0, 0, -10, -5, 5],
    [5, 10, 10, -20, -20, 10, 10, 5],
    [0, 0, 0, 0, 0, 0, 0, 0],
])
KNIGHT_PST = _table([
    [-50, -40, -30, -30, -30, -30, -40, -50],
    [-40, -20, 0, 0, 0, 0, -20, -40],
    [-30, 0, 10, 15, 15, 10, 0, -30],
    [-30, 5, 15, 20, 20, 15, 5, -30],
    [-30, 0, 15, 20, 20, 15, 0, -30],
    [-30, 5, 10, 15, 15, 10, 5, -30],
    [-40, -20, 0, 5, 5, 0, -20, -40],
    [-50, -40, -30, -30, -30, -30, -40, -50],
])
BISHOP_PST = _table([
    [-20, -10, -10, -10, -10, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 10, 10, 5, 0, -10],
    [-10, 5, 5, 10, 10, 5, 5, -10],
    [-10, 0, 10, 10, 10, 10, 0, -10],
    [-10, 10, 10, 10, 10, 10, 10, -10],
    [-10, 5, 0, 0, 0, 0, 5, -10],
    [-20, -10, -10, -10, -10, -10, -10, -20],
])
ROOK_PST = _table([
    [0, 0, 0, 0, 0, 0, 0, 0],
    [5, 10, 10, 10, 10, 10, 10, 5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [0, 0, 0, 5, 5, 0, 0, 0],
])
QUEEN_PST = _table([
    [-20, -10, -10, -5, -5, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 5, 5, 5, 0, -10],
    [-5, 0, 5, 5, 5, 5, 0, -5],
    [0, 0, 5, 5, 5, 5, 0, -5],
    [-10, 5, 5, 5, 5, 5, 0, -10],
    [-10, 0, 5, 0, 0, 0, 0, -10],
    [-20, -10, -10, -5, -5, -10, -10, -20],
])
KING_MID_PST = _table([
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-20, -30, -30, -40, -40, -30, -30, -20],
    [-10, -20, -20, -20, -20, -20, -20, -10],
    [20, 20, 0, 0, 0, 0, 20, 20],
    [20, 30, 10, 0, 0, 10, 30, 20],
])
KING_END_PST = _table([
    [-50, -40, -30, -20, -20, -30, -40, -50],
    [-30, -20, -10, 0, 0, -10, -20, -30],
    [-30, -10, 20, 30, 30, 20, -10, -30],
    [-30, -10, 30, 40, 40, 30, -10, -30],
    [-30, -10, 30, 40, 40, 30, -10, -30],
    [-30, -10, 20, 30, 30, 20, -10, -30],
    [-30, -30, 0, 0, 0, 0, -30, -30],
    [-50, -30, -30, -30, -30, -30, -30, -50],
])
PST = {
    chess.PAWN: PAWN_PST,
    chess.KNIGHT: KNIGHT_PST,
    chess.BISHOP: BISHOP_PST,
    chess.ROOK: ROOK_PST,
    chess.QUEEN: QUEEN_PST,
    chess.KING: KING_MID_PST,
}

LEVEL_CONFIG: dict[int, dict[str, Any]] = {
    1: {"depth": 1, "top_k": 5, "margin": 600, "random_prob": 0.55, "time_ms": 120},
    2: {"depth": 1, "top_k": 4, "margin": 450, "random_prob": 0.35, "time_ms": 150},
    3: {"depth": 2, "top_k": 3, "margin": 300, "random_prob": 0.20, "time_ms": 220},
    4: {"depth": 2, "top_k": 3, "margin": 200, "random_prob": 0.10, "time_ms": 300},
    5: {"depth": 2, "top_k": 2, "margin": 100, "random_prob": 0.04, "time_ms": 400},
    6: {"depth": 3, "top_k": 2, "margin": 70, "random_prob": 0.0, "time_ms": 550},
    7: {"depth": 3, "top_k": 2, "margin": 35, "random_prob": 0.0, "time_ms": 700},
    8: {"depth": 3, "top_k": 1, "margin": 0, "random_prob": 0.0, "time_ms": 800},
    9: {"depth": 4, "top_k": 1, "margin": 0, "random_prob": 0.0, "time_ms": 1000},
    10: {"depth": 4, "top_k": 1, "margin": 0, "random_prob": 0.0, "time_ms": 1200},
}


class _SearchTimeout(Exception):
    pass


@dataclass
class SearchResult:
    move: chess.Move
    score: int
    pv: list[str]
    depth: int


def evaluate_white(board: chess.Board) -> int:
    """Static evaluation in centipawns from White's point of view."""
    score = 0
    non_pawn_material = 0
    bishops = {chess.WHITE: 0, chess.BLACK: 0}
    for piece in board.piece_map().values():
        if piece.piece_type != chess.KING:
            non_pawn_material += PIECE_VALUES[piece.piece_type]
        if piece.piece_type == chess.BISHOP:
            bishops[piece.color] += 1
    endgame = non_pawn_material <= 1800
    for square, piece in board.piece_map().items():
        idx = square if piece.color == chess.WHITE else chess.square_mirror(square)
        if piece.piece_type == chess.KING:
            value = (KING_END_PST if endgame else KING_MID_PST)[idx]
        else:
            value = PIECE_VALUES[piece.piece_type] + PST[piece.piece_type][idx]
        score += value if piece.color == chess.WHITE else -value
    if bishops[chess.WHITE] >= 2:
        score += 25
    if bishops[chess.BLACK] >= 2:
        score -= 25
    return score


def _capture_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return PIECE_VALUES[chess.PAWN]
    victim = board.piece_at(move.to_square)
    return PIECE_VALUES[victim.piece_type] if victim else 0


def _move_order_score(board: chess.Board, move: chess.Move) -> int:
    score = 0
    if move.promotion:
        score += PIECE_VALUES[move.promotion] * 8
    if board.is_capture(move):
        attacker = board.piece_at(move.from_square)
        attacker_value = PIECE_VALUES[attacker.piece_type] if attacker else 0
        score += 10 * _capture_value(board, move) - attacker_value
    if board.is_castling(move):
        score += 30
    return score


def _ordered_moves(board: chess.Board, captures_only: bool = False) -> list[chess.Move]:
    moves = []
    if captures_only:
        for move in board.legal_moves:
            if board.is_capture(move) or move.promotion:
                moves.append(move)
    else:
        moves = list(board.legal_moves)
    moves.sort(key=lambda move: _move_order_score(board, move), reverse=True)
    return moves


class _Searcher:
    def __init__(self, deadline: Optional[float]):
        self.deadline = deadline
        self.nodes = 0
        self.acc = 0

    def _tick(self) -> None:
        self.nodes += 1
        self.acc += 1
        if self.deadline is not None and (self.acc & 127) == 0:
            if time.monotonic() > self.deadline:
                raise _SearchTimeout

    def quiescence(self, board: chess.Board, alpha: int, beta: int, remaining: int, ply: int) -> int:
        self._tick()
        if board.is_checkmate():
            return -MATE + ply
        if board.is_stalemate() or board.is_insufficient_material():
            return 0
        if remaining <= 0:
            return evaluate_white(board) * (1 if board.turn == chess.WHITE else -1)
        in_check = board.is_check()
        if not in_check:
            stand = evaluate_white(board) * (1 if board.turn == chess.WHITE else -1)
            if stand >= beta:
                return beta
            if stand > alpha:
                alpha = stand
        moves = _ordered_moves(board, captures_only=not in_check)
        if not moves:
            return evaluate_white(board) * (1 if board.turn == chess.WHITE else -1)
        for move in moves:
            board.push(move)
            try:
                score = -self.quiescence(board, -beta, -alpha, remaining - 1, ply + 1)
            finally:
                board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def negamax(
        self, board: chess.Board, depth: int, alpha: int, beta: int, ply: int
    ) -> tuple[int, list[str]]:
        self._tick()
        if board.is_checkmate():
            return -MATE + ply, []
        if (
            board.is_stalemate()
            or board.is_insufficient_material()
            or board.is_seventyfive_moves()
            or board.is_fivefold_repetition()
        ):
            return 0, []
        if depth <= 0:
            return self.quiescence(board, alpha, beta, 4, ply), []
        best_score = -INF
        best_pv: list[str] = []
        for move in _ordered_moves(board):
            board.push(move)
            try:
                child_score, child_pv = self.negamax(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            score = -child_score
            if score > best_score:
                best_score = score
                best_pv = [move.uci()] + child_pv
            if score > alpha:
                alpha = score
            if alpha >= beta:
                break
        return best_score, best_pv


def _score_to_white(score: int, turn: chess.Color) -> tuple[Optional[int], Optional[int]]:
    """Convert side-to-move score into (score_cp, mate) from White's POV."""
    white_score = score if turn == chess.WHITE else -score
    if abs(white_score) > MATE - 1000:
        plies = MATE - abs(white_score)
        mate = max(1, (plies + 1) // 2)
        return None, mate if white_score > 0 else -mate
    return int(white_score), None


def _pv_san(board: chess.Board, pv_uci: list[str]) -> list[str]:
    temp = board.copy(stack=False)
    result: list[str] = []
    for uci in pv_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in temp.legal_moves:
            break
        result.append(temp.san(move))
        temp.push(move)
    return result


class BuiltinEngine:
    name = "builtin"

    def __init__(self, time_limit_ms: Optional[int] = None):
        self.time_limit_ms = time_limit_ms

    def _search_candidate(
        self,
        board: chess.Board,
        depth: int,
        excluded: set[str],
        deadline: Optional[float],
    ) -> Optional[SearchResult]:
        root_moves = [move for move in _ordered_moves(board) if move.uci() not in excluded]
        if not root_moves:
            return None
        best_result: Optional[SearchResult] = None
        for current_depth in range(1, depth + 1):
            searcher = _Searcher(deadline)
            alpha = -INF
            beta = INF
            best_at_depth: Optional[SearchResult] = None
            try:
                for move in root_moves:
                    board.push(move)
                    try:
                        score, child_pv = searcher.negamax(
                            board, current_depth - 1, -beta, -alpha, 1
                        )
                    finally:
                        board.pop()
                    score = -score
                    if best_at_depth is None or score > alpha:
                        alpha = score
                        best_at_depth = SearchResult(
                            move=move,
                            score=score,
                            pv=[move.uci()] + child_pv,
                            depth=current_depth,
                        )
            except _SearchTimeout:
                break
            if best_at_depth is not None:
                best_result = best_at_depth
            if searcher.deadline is not None and time.monotonic() > searcher.deadline:
                break
        return best_result

    def analyse(
        self,
        fen: str,
        depth: int = 3,
        multipv: int = 1,
        movetime_ms: Optional[int] = None,
        excluded: Optional[set[str]] = None,
    ) -> list[dict[str, Any]]:
        board = new_board(fen)
        time_ms = movetime_ms if movetime_ms is not None else self.time_limit_ms
        deadline = time.monotonic() + (time_ms / 1000.0) if time_ms else None
        lines: list[dict[str, Any]] = []
        used = set(excluded or set())
        turn = board.turn
        for _ in range(max(1, multipv)):
            remaining_deadline = deadline
            if deadline is not None:
                if time.monotonic() >= deadline and lines:
                    break
                # Give each line a fair slice while keeping a global deadline.
                left = max(1, multipv - len(lines))
                remaining_deadline = time.monotonic() + max(0.01, (deadline - time.monotonic()) / left)
            result = self._search_candidate(board, depth, used, remaining_deadline)
            if result is None:
                break
            used.add(result.move.uci())
            score_cp, mate = _score_to_white(result.score, turn)
            lines.append({
                "move_uci": result.move.uci(),
                "move_san": board.san(result.move),
                "score_cp": score_cp,
                "mate": mate,
                "pv_uci": result.pv,
                "pv_san": _pv_san(board, result.pv),
                "depth": result.depth,
            })
        return lines

    def choose_move(
        self,
        fen: str,
        level: int = 3,
        rng: Optional[random.Random] = None,
        time_limit_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        board = new_board(fen)
        rng = rng or random.Random()
        config = LEVEL_CONFIG.get(max(1, min(10, level)), LEVEL_CONFIG[3])
        legal = list(board.legal_moves)
        if not legal:
            raise ValueError("В позиции нет легальных ходов")
        if rng.random() < config["random_prob"]:
            move = rng.choice(legal)
            after = board.copy(stack=False)
            after.push(move)
            white_score = evaluate_white(after)
            score_cp, mate = _score_to_white(
                white_score if board.turn == chess.WHITE else -white_score, board.turn
            )
            return {
                "move_uci": move.uci(),
                "move_san": board.san(move),
                "score_cp": score_cp,
                "mate": mate,
                "pv_uci": [move.uci()],
                "pv_san": [board.san(move)],
                "depth": 1,
                "engine": "builtin",
                "random": True,
            }
        depth = config["depth"]
        budget = time_limit_ms if time_limit_ms is not None else config["time_ms"]
        deadline = time.monotonic() + budget / 1000.0
        top_k = max(1, config["top_k"])
        candidates: list[dict[str, Any]] = []
        used: set[str] = set()
        for index in range(top_k):
            per_deadline = deadline if index == 0 else min(
                deadline, time.monotonic() + max(0.02, (deadline - time.monotonic()) / max(1, top_k - index))
            )
            result = self._search_candidate(board, depth, used, per_deadline)
            if result is None:
                break
            used.add(result.move.uci())
            score_cp, mate = _score_to_white(result.score, board.turn)
            candidates.append({
                "move_uci": result.move.uci(),
                "move_san": board.san(result.move),
                "score_cp": score_cp,
                "mate": mate,
                "pv_uci": result.pv,
                "pv_san": _pv_san(board, result.pv),
                "depth": result.depth,
                "engine": "builtin",
            })
            if config["margin"] <= 0 and top_k == 1:
                break
        if not candidates:
            move = rng.choice(legal)
            return {
                "move_uci": move.uci(),
                "move_san": board.san(move),
                "score_cp": None,
                "mate": None,
                "pv_uci": [move.uci()],
                "pv_san": [board.san(move)],
                "depth": 1,
                "engine": "builtin",
            }
        best_cp = candidates[0]["score_cp"]
        if best_cp is not None:
            margin = config["margin"]
            pool = [
                candidate
                for candidate in candidates
                if candidate["mate"] is not None and candidate["mate"] > 0
                or (candidate["mate"] is None and candidate["score_cp"] is not None and candidate["score_cp"] >= best_cp - margin)
            ]
            chosen = rng.choice(pool or candidates)
        else:
            chosen = candidates[0]
        return chosen
