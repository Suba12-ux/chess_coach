import json

import chess
import pytest

from app.config import APP_DATA_DIR
from app.errors import ServiceError
from app.services import analysis, endgames, openings, rules
from app.services.builtin_engine import BuiltinEngine


def test_fools_mate_and_basic_rules():
    board = rules.new_board()
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        rules.apply_uci(board, uci)
    assert board.is_checkmate()
    assert rules.game_end(board) == ("0-1", "checkmate")


def test_castling_en_passant_and_promotion():
    castle = rules.new_board("r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1")
    rules.apply_uci(castle, "e1g1")
    assert castle.piece_at(chess.G1).piece_type == chess.KING
    assert castle.piece_at(chess.F1).piece_type == chess.ROOK

    ep = rules.new_board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    rules.apply_uci(ep, "e5d6")
    assert ep.piece_at(chess.D6).piece_type == chess.PAWN
    assert ep.piece_at(chess.D5) is None

    promo = rules.new_board("7k/P7/8/8/8/8/8/6K1 w - - 0 1")
    rules.apply_uci(promo, "a7a8q")
    piece = promo.piece_at(chess.A8)
    assert piece is not None and piece.piece_type == chess.QUEEN
    assert promo.is_check()


def test_threefold_claim_and_stalemate():
    board = rules.new_board()
    for uci in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
        rules.apply_uci(board, uci)
    assert rules.claimable_draw_reason(board) == "threefold_repetition"

    stalemate = rules.new_board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert rules.game_end(stalemate) == ("1/2-1/2", "stalemate")


def test_illegal_move_raises():
    board = rules.new_board()
    with pytest.raises(ServiceError):
        rules.apply_uci(board, "e2e5")


def test_pgn_roundtrip():
    moves = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]
    pgn = rules.build_pgn(rules.START_FEN, moves, None)
    parsed = rules.parse_pgn(pgn)
    assert parsed["moves_uci"] == moves
    assert parsed["moves_san"] == ["e4", "e5", "Nf3", "Nc6", "Bc4"]
    assert parsed["start_fen"] == rules.START_FEN


def test_content_datasets_are_valid():
    openings_data = json.loads((APP_DATA_DIR / "openings.json").read_text(encoding="utf-8"))
    assert len(openings_data) >= 20
    for opening in openings_data:
        board = chess.Board()
        for san in opening["moves"]:
            board.push(board.parse_san(san))
        assert board.is_valid(), opening["id"]
        assert opening["name"]["ru"] and opening["name"]["en"]

    puzzles_data = json.loads((APP_DATA_DIR / "puzzles.json").read_text(encoding="utf-8"))
    assert len(puzzles_data) >= 30
    ids = set()
    for puzzle in puzzles_data:
        assert puzzle["id"] not in ids
        ids.add(puzzle["id"])
        board = chess.Board(puzzle["fen"])
        assert board.is_valid(), puzzle["id"]
        for san in puzzle["solution"]:
            board.push(board.parse_san(san))
        assert puzzle["title"]["ru"] and puzzle["title"]["en"]

    lessons_data = json.loads((APP_DATA_DIR / "lessons.json").read_text(encoding="utf-8"))
    lesson_count = 0
    for chapter in lessons_data["chapters"]:
        for lesson in chapter["lessons"]:
            lesson_count += 1
            for step in lesson["steps"]:
                if step["kind"] == "move":
                    board = chess.Board(step["fen"])
                    move = chess.Move.from_uci(step["uci"])
                    assert move in board.legal_moves, f"{lesson['id']}:{step['uci']}"
                elif step.get("fen"):
                    assert chess.Board(step["fen"]).is_valid()
                if step["kind"] == "quiz":
                    assert step["correct"] in [option["id"] for option in step["options"]]
    assert lesson_count >= 12

    endgames_data = json.loads((APP_DATA_DIR / "endgames.json").read_text(encoding="utf-8"))
    assert len(endgames_data) >= 7
    for drill in endgames_data:
        assert chess.Board(drill["fen"]).is_valid(), drill["id"]
        assert drill["goal"] in ("checkmate", "promote", "win", "draw")
        assert drill["player_color"] in ("white", "black")


def test_opening_identification():
    moves = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]
    found = openings.identify_opening(moves)
    assert found is not None
    assert found["id"] == "italian-game"
    assert found["matched_plies"] == 5
    assert openings.identify_opening(["a2a3"]) is None


def test_endgame_objective_evaluation():
    promote_cfg = {"id": "p", "goal": "promote", "player_color": "white", "max_moves": 10}
    board = rules.new_board("7k/P7/8/8/8/8/8/6K1 w - - 0 1")
    rules.apply_uci(board, "a7a8q")
    ev = endgames.evaluate_objective(promote_cfg, board, ["a7a8q"], "a7a8q")
    assert ev["status"] == "success" and ev["reason"] == "promotion"

    mate_cfg = {"id": "m", "goal": "checkmate", "player_color": "white", "max_moves": 10}
    mate_board = rules.new_board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
    rules.apply_uci(mate_board, "f7g7")
    ev = endgames.evaluate_objective(mate_cfg, mate_board, ["f7g7"], "f7g7")
    assert ev["status"] == "success" and ev["reason"] == "checkmate"

    limit_cfg = {"id": "l", "goal": "promote", "player_color": "white", "max_moves": 2}
    limit_board = rules.new_board("8/4k3/8/4K3/4P3/8/8/8 w - - 0 1")
    ev = endgames.evaluate_objective(limit_cfg, limit_board, ["e4e5", "e7e6", "e5e6", "e6e5"], None)
    assert ev["status"] == "failed" and ev["reason"] == "limit"

    win_cfg = {"id": "w", "goal": "win", "player_color": "white", "max_moves": 40}
    win_board = rules.new_board("6k1/8/8/8/8/8/2Q5/6K1 b - - 0 1")
    ev = endgames.evaluate_objective(win_cfg, win_board, ["d1d2", "g8h8", "d2c2"], "d2c2")
    assert ev["status"] == "success" and ev["reason"] == "material_win"


def test_builtin_engine_finds_mate_in_one():
    engine = BuiltinEngine()
    lines = engine.analyse("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", depth=2, multipv=1, movetime_ms=2000)
    assert lines
    assert lines[0]["move_uci"] == "a1a8"
    assert lines[0]["mate"] == 1


def test_builtin_engine_choose_move_is_legal():
    engine = BuiltinEngine()
    choice = engine.choose_move(chess.STARTING_FEN, level=2, rng=__import__("random").Random(1), time_limit_ms=400)
    move = chess.Move.from_uci(choice["move_uci"])
    assert move in chess.Board().legal_moves
    assert choice["engine"] == "builtin"


def test_eval_helpers_and_classification():
    assert analysis.win_prob_white(0, None) == 50.0
    assert analysis.win_prob_white(None, 3) == 100.0
    assert analysis.win_prob_white(None, -2) == 0.0
    assert analysis.eval_to_white_cp(None, 1) > 9000
    assert analysis.eval_to_white_cp(None, -1) < -9000

    best = analysis.classify_move_from_evals(
        "e2e4",
        {"score_cp": 20, "mate": None},
        {"score_cp": 20, "mate": None},
        "e2e4",
        "e4",
        chess.WHITE,
    )
    assert best["classification"] == "best"
    assert best["cp_loss"] == 0
    assert best["accuracy"] >= 99

    blunder = analysis.classify_move_from_evals(
        "f2f3",
        {"score_cp": 20, "mate": None},
        {"score_cp": -380, "mate": None},
        "e2e4",
        "e4",
        chess.WHITE,
    )
    assert blunder["classification"] == "blunder"
    assert blunder["cp_loss"] == 400
    assert blunder["accuracy"] < 30


class StubEngine:
    def __init__(self, values):
        self.values = values

    def analyse(self, fen, depth=None, movetime_ms=None, multipv=1, use_cache=True):
        value = self.values.get(fen, {"score_cp": 0, "mate": None, "move_uci": "e2e4"})
        line = {
            "move_uci": value["move_uci"],
            "move_san": value["move_uci"],
            "score_cp": value.get("score_cp"),
            "mate": value.get("mate"),
            "pv_uci": [value["move_uci"]],
            "pv_san": [value["move_uci"]],
            "depth": 2,
        }
        return {
            "fen": fen,
            "engine": "stub",
            "engine_name": "Stub",
            "depth": 2,
            "lines": [line],
            "best_move": line,
            "cached": False,
        }


def test_review_positions_with_stub_engine():
    board = chess.Board()
    start = board.fen()
    board.push_san("e4")
    after_e4 = board.fen()
    board.push_san("e5")
    after_e5 = board.fen()
    engine = StubEngine({
        start: {"score_cp": 20, "mate": None, "move_uci": "e2e4"},
        after_e4: {"score_cp": 20, "mate": None, "move_uci": "e7e5"},
        after_e5: {"score_cp": 25, "mate": None, "move_uci": "g1f3"},
    })
    review = analysis.review_positions(start, ["e2e4", "e7e5"], depth=2, movetime_ms=50, engine=engine)
    assert len(review["moves"]) == 2
    assert review["moves"][0]["classification"] == "best"
    assert review["moves"][1]["classification"] == "best"
    assert review["summary"]["accuracy_white"] == 100.0
    assert review["summary"]["accuracy_black"] == 100.0
    assert len(review["eval_graph"]) == 3
    assert review["opening"]["id"] == "italian-game" or review["opening"] is not None

    b_after_f3 = chess.Board()
    b_after_f3.push_san("f3")
    engine2 = StubEngine({
        start: {"score_cp": 20, "mate": None, "move_uci": "e2e4"},
        b_after_f3.fen(): {"score_cp": -400, "mate": None, "move_uci": "e7e5"},
    })
    bad_review = analysis.review_positions(
        start, ["f2f3"], depth=2, movetime_ms=50, engine=engine2
    )
    assert bad_review["moves"][0]["classification"] == "blunder"
    assert bad_review["summary"]["counts"]["white"]["blunder"] == 1
    assert bad_review["summary"]["accuracy_white"] < 50
