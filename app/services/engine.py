"""Unified chess engine service: Stockfish UCI with built-in fallback and caching."""

from __future__ import annotations

import random
import threading
from typing import Any, Optional

import chess
import chess.engine

from app.config import find_stockfish
from app.db import connect, dumps, get_setting, loads, now_iso
from app.errors import ServiceError
from app.services.builtin_engine import BuiltinEngine, _pv_san
from app.services.rules import legal_moves_uci, new_board

SKILL_BY_LEVEL = {1: 0, 2: 2, 3: 4, 4: 6, 5: 8, 6: 10, 7: 12, 8: 14, 9: 17, 10: 20}
MOVETIME_BY_LEVEL_MS = {1: 60, 2: 90, 3: 130, 4: 180, 5: 250, 6: 320, 7: 420, 8: 550, 9: 700, 10: 900}


class EngineService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sf: Optional[chess.engine.SimpleEngine] = None
        self._sf_path: Optional[str] = None
        self._sf_name: Optional[str] = None
        self._sf_error: Optional[str] = None
        self._sf_disabled = False
        self._builtin = BuiltinEngine()

    # ------------------------------------------------------------------ engine lifecycle
    def _read_extra_path(self) -> str:
        try:
            return str(get_setting("stockfish_path", "") or "")
        except Exception:  # DB may not be initialized when module is imported in tests
            return ""

    def _ensure_stockfish(self) -> Optional[chess.engine.SimpleEngine]:
        with self._lock:
            if self._sf is not None:
                return self._sf
            if self._sf_disabled:
                return None
            path = find_stockfish(self._read_extra_path() or None)
            if not path:
                self._sf_error = "Stockfish не найден"
                return None
            self._sf_path = path
            try:
                engine = chess.engine.SimpleEngine.popen_uci(path, timeout=5.0)
            except Exception as exc:  # noqa: BLE001
                self._sf_error = f"Не удалось запустить Stockfish: {exc}"
                self._sf_disabled = True
                return None
            try:
                engine.configure({"Threads": 1})
                engine.configure({"Hash": 64})
                engine.configure({"Skill Level": 20})
            except chess.engine.EngineError:
                pass
            self._sf = engine
            self._sf_name = str(engine.id.get("name", "Stockfish"))
            self._sf_error = None
            return engine

    def reset(self) -> None:
        with self._lock:
            self._close_stockfish_locked()
            self._sf_error = None
            self._sf_disabled = False
            self._sf_path = None

    def _close_stockfish_locked(self) -> None:
        if self._sf is not None:
            try:
                self._sf.quit()
            except Exception:  # noqa: BLE001
                try:
                    self._sf.close()
                except Exception:  # noqa: BLE001
                    pass
        self._sf = None
        self._sf_name = None

    def close(self) -> None:
        with self._lock:
            self._close_stockfish_locked()

    def _handle_engine_failure(self, exc: Exception) -> None:
        self._sf_error = f"Ошибка Stockfish: {exc}"
        self._sf_disabled = True
        self._close_stockfish_locked()

    # ------------------------------------------------------------------ utils
    def _settings_limits(self) -> tuple[int, int]:
        try:
            depth = int(get_setting("engine_depth", 12) or 12)
        except (TypeError, ValueError):
            depth = 12
        try:
            movetime = int(get_setting("engine_movetime_ms", 300) or 300)
        except (TypeError, ValueError):
            movetime = 300
        return max(1, min(depth, 30)), max(20, min(movetime, 10000))

    @staticmethod
    def _parse_stockfish_infos(infos: Any, board: chess.Board) -> list[dict[str, Any]]:
        if isinstance(infos, dict):
            infos = [infos]
        lines: list[dict[str, Any]] = []
        for info in infos or []:
            pv = list(info.get("pv") or [])
            if not pv:
                continue
            score_obj = info.get("score")
            score_cp: Optional[int] = None
            mate: Optional[int] = None
            if score_obj is not None:
                white_score = score_obj.white()
                if white_score.is_mate():
                    mate = white_score.mate()
                else:
                    score_cp = white_score.score()
            pv_uci = [move.uci() for move in pv[:14]]
            first = pv[0]
            lines.append({
                "move_uci": first.uci(),
                "move_san": board.san(first),
                "score_cp": score_cp,
                "mate": mate,
                "pv_uci": pv_uci,
                "pv_san": _pv_san(board, pv_uci),
                "depth": info.get("depth"),
                "seldepth": info.get("seldepth"),
                "nodes": info.get("nodes"),
                "nps": info.get("nps"),
            })
        return lines

    @staticmethod
    def _cache_key(kind: str, fen: str, depth: Optional[int], movetime_ms: Optional[int], multipv: int) -> str:
        return f"{kind}|{fen}|depth={depth}|time={movetime_ms}|multipv={multipv}"

    def _cache_get(self, key: str) -> Optional[dict[str, Any]]:
        try:
            conn = connect()
            try:
                row = conn.execute("SELECT result FROM engine_cache WHERE cache_key = ?", (key,)).fetchone()
                if row:
                    data = loads(row["result"], None)
                    if isinstance(data, dict):
                        data["cached"] = True
                        return data
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 - cache must never break analysis
            pass
        return None

    def _cache_put(self, key: str, result: dict[str, Any]) -> None:
        try:
            conn = connect()
            try:
                conn.execute(
                    "INSERT INTO engine_cache (cache_key, result, created_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(cache_key) DO UPDATE SET result = excluded.result, created_at = excluded.created_at",
                    (key, dumps(result), now_iso()),
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        with self._lock:
            sf = self._ensure_stockfish()
            depth, movetime = self._settings_limits()
            if sf is not None:
                return {
                    "kind": "stockfish",
                    "stockfish_available": True,
                    "name": self._sf_name or "Stockfish",
                    "path": self._sf_path,
                    "error": None,
                    "depth": depth,
                    "movetime_ms": movetime,
                }
            return {
                "kind": "builtin",
                "stockfish_available": False,
                "name": "Встроенный Python-движок",
                "path": self._sf_path,
                "error": self._sf_error or "Stockfish не найден",
                "depth": depth,
                "movetime_ms": movetime,
            }

    # ------------------------------------------------------------------ analysis
    def analyse(
        self,
        fen: str,
        depth: Optional[int] = None,
        movetime_ms: Optional[int] = None,
        multipv: int = 3,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        board = new_board(fen)
        multipv = max(1, min(int(multipv), 5))
        legal = legal_moves_uci(board)
        if not legal:
            return {
                "fen": fen,
                "engine": "none",
                "engine_name": "none",
                "depth": 0,
                "lines": [],
                "best_move": None,
                "cached": False,
            }
        with self._lock:
            sf = self._ensure_stockfish()
            setting_depth, setting_time = self._settings_limits()
            if sf is not None:
                eff_depth = depth
                eff_time = movetime_ms
                if eff_depth is None and eff_time is None:
                    eff_depth = setting_depth
                    eff_time = setting_time
                eff_depth = max(1, min(eff_depth, 40)) if eff_depth is not None else None
                eff_time = max(10, min(eff_time, 15000)) if eff_time is not None else None
                kind = "stockfish"
                cache_key = self._cache_key(kind, board.fen(), eff_depth, eff_time, multipv)
                if use_cache:
                    cached = self._cache_get(cache_key)
                    if cached is not None:
                        return cached
                limit_kwargs: dict[str, Any] = {}
                if eff_depth is not None:
                    limit_kwargs["depth"] = eff_depth
                if eff_time is not None:
                    limit_kwargs["time"] = eff_time / 1000.0
                try:
                    try:
                        sf.configure({"Skill Level": 20})
                    except chess.engine.EngineError:
                        pass
                    infos = sf.analyse(
                        board,
                        chess.engine.Limit(**limit_kwargs),
                        multipv=min(multipv, len(legal)),
                    )
                    lines = self._parse_stockfish_infos(infos, board)
                except Exception as exc:  # noqa: BLE001
                    self._handle_engine_failure(exc)
                    return self._analyse_builtin(board, depth, movetime_ms, multipv, use_cache)
                result = {
                    "fen": fen,
                    "engine": "stockfish",
                    "engine_name": self._sf_name or "Stockfish",
                    "depth": max((line.get("depth") or 0 for line in lines), default=0),
                    "lines": lines,
                    "best_move": lines[0] if lines else None,
                    "cached": False,
                    "error": None,
                }
                if use_cache:
                    self._cache_put(cache_key, result)
                return result
            return self._analyse_builtin(board, depth, movetime_ms, multipv, use_cache)

    def _analyse_builtin(
        self,
        board: chess.Board,
        depth: Optional[int],
        movetime_ms: Optional[int],
        multipv: int,
        use_cache: bool,
    ) -> dict[str, Any]:
        eff_depth = min(depth if depth is not None else 2, 3)
        eff_depth = max(1, eff_depth)
        if movetime_ms is not None:
            eff_time: Optional[int] = max(10, min(movetime_ms, 10000))
        elif depth is None:
            eff_time = 250
        else:
            eff_time = 1500
        cache_key = self._cache_key("builtin", board.fen(), eff_depth, eff_time, multipv)
        if use_cache:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached
        raw_lines = self._builtin.analyse(
            board.fen(),
            depth=eff_depth,
            multipv=multipv,
            movetime_ms=eff_time,
        )
        lines = []
        for line in raw_lines:
            lines.append({
                "move_uci": line["move_uci"],
                "move_san": line["move_san"],
                "score_cp": line["score_cp"],
                "mate": line["mate"],
                "pv_uci": line["pv_uci"],
                "pv_san": line["pv_san"],
                "depth": line.get("depth"),
            })
        result = {
            "fen": board.fen(),
            "engine": "builtin",
            "engine_name": "Встроенный Python-движок",
            "depth": max((line.get("depth") or 0 for line in lines), default=0),
            "lines": lines,
            "best_move": lines[0] if lines else None,
            "cached": False,
            "error": self._sf_error,
        }
        if use_cache:
            self._cache_put(cache_key, result)
        return result

    def choose_move(
        self,
        fen: str,
        level: int = 3,
        rng: Optional[random.Random] = None,
    ) -> dict[str, Any]:
        board = new_board(fen)
        if not legal_moves_uci(board):
            raise ServiceError("В позиции нет доступных ходов", 400, "no_moves")
        level = max(1, min(10, int(level)))
        with self._lock:
            sf = self._ensure_stockfish()
            if sf is not None:
                try:
                    try:
                        sf.configure({"Skill Level": SKILL_BY_LEVEL[level]})
                    except chess.engine.EngineError:
                        pass
                    movetime = MOVETIME_BY_LEVEL_MS[level] / 1000.0
                    play = sf.play(board, chess.engine.Limit(time=movetime))
                    try:
                        sf.configure({"Skill Level": 20})
                    except chess.engine.EngineError:
                        pass
                    if play.move is not None and play.move in board.legal_moves:
                        return {
                            "move_uci": play.move.uci(),
                            "move_san": board.san(play.move),
                            "score_cp": None,
                            "mate": None,
                            "pv_uci": [play.move.uci()],
                            "pv_san": [board.san(play.move)],
                            "depth": None,
                            "engine": "stockfish",
                            "engine_name": self._sf_name or "Stockfish",
                        }
                except Exception as exc:  # noqa: BLE001
                    self._handle_engine_failure(exc)
            try:
                move = self._builtin.choose_move(
                    board.fen(),
                    level=level,
                    rng=rng,
                    time_limit_ms=min(1400, max(80, MOVETIME_BY_LEVEL_MS[level] + 80)),
                )
                move["engine_name"] = "Встроенный Python-движок"
                return move
            except Exception as exc:  # noqa: BLE001
                self._handle_engine_failure(exc)
                fallback = random.Random().choice(list(board.legal_moves))
                return {
                    "move_uci": fallback.uci(),
                    "move_san": board.san(fallback),
                    "score_cp": None,
                    "mate": None,
                    "pv_uci": [fallback.uci()],
                    "pv_san": [board.san(fallback)],
                    "depth": 1,
                    "engine": "builtin",
                    "engine_name": "Встроенный Python-движок",
                }


_engine_singleton: Optional[EngineService] = None
_engine_singleton_lock = threading.Lock()


def get_engine() -> EngineService:
    global _engine_singleton
    with _engine_singleton_lock:
        if _engine_singleton is None:
            _engine_singleton = EngineService()
        return _engine_singleton


def shutdown_engine() -> None:
    global _engine_singleton
    with _engine_singleton_lock:
        if _engine_singleton is not None:
            _engine_singleton.close()
            _engine_singleton = None
