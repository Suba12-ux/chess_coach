"""DeepSeek-powered chess coach commentary with local fallback and SQLite caching."""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Optional

import chess
import httpx

from app.db import connect, dumps, get_setting, loads, now_iso
from app.errors import ServiceError
from app.services import analysis, rules

CLASSIFICATIONS = ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")

_STRENGTH_TEMPLATES: dict[str, dict[str, str]] = {
    "ru": {
        "best": "Лучший ход: движок не нашёл ничего сильнее, потеря оценки {loss:.2f} пешки.",
        "excellent": "Очень сильный ход: потеря всего {loss:.2f} пешки от лучшей линии.",
        "good": "Хороший ход, но он немного уступает лучшему: потеря около {loss:.2f} пешки.",
        "inaccuracy": "Неточность: потеря примерно {loss:.2f} пешки.",
        "mistake": "Ошибка: потеря около {loss:.2f} пешки.",
        "blunder": "Грубая ошибка: потеря примерно {loss:.2f} пешки.",
    },
    "en": {
        "best": "Best move: the engine found nothing stronger, with a loss of {loss:.2f} pawns.",
        "excellent": "Very strong move: only {loss:.2f} pawns lost compared to the best line.",
        "good": "Good move, but slightly below the best: about {loss:.2f} pawns lost.",
        "inaccuracy": "Inaccuracy: roughly {loss:.2f} pawns lost.",
        "mistake": "Mistake: about {loss:.2f} pawns lost.",
        "blunder": "Blunder: roughly {loss:.2f} pawns lost.",
    },
}

_PROSPECT_TEMPLATES: dict[str, dict[str, str]] = {
    "ru": {
        "winning": "Позиция выигрышная: у вас большой перевес, можно спокойно реализовывать его.",
        "better": "У вас приятный перевес: продолжайте усиливать давление и улучшать фигуры.",
        "equal": "Позиция примерно равная: ключ к успеху — активность фигур и контроль центра.",
        "worse": "Соперник получил перевес: ищите контратаку или упрощения.",
        "losing": "Позиция тяжёлая: нужно искать практические шансы и цепляться за ничью.",
        "mate": "Ход ставит мат — партия завершена.",
    },
    "en": {
        "winning": "The position is winning: you have a large advantage and can convert calmly.",
        "better": "You have a pleasant advantage: keep increasing the pressure and improving pieces.",
        "equal": "The position is roughly equal: activity and control of the centre are key.",
        "worse": "Your opponent has an edge: look for counterplay or simplifying trades.",
        "losing": "The position is difficult: look for practical chances and fight for a draw.",
        "mate": "The move delivers checkmate and ends the game.",
    },
}

_IDEA_TEMPLATES: dict[str, dict[str, str]] = {
    "ru": {
        "castling": "Рокировка уводит короля в безопасность и подключает ладью к игре.",
        "promotion": "Превращение пешки даёт решающий материальный плюс.",
        "mate": "Мат — идеальное завершение атаки.",
        "capture": "Взятие меняет материальный баланс и упрощает игру.",
        "check": "Шах захватывает инициативу и заставляет соперника реагировать.",
        "opening": "Ход соответствует идеям дебюта и борется за центр.",
        "default": "Ход улучшает позицию фигуры и борется за ключевые поля доски.",
        "better_move": "Лучше было сыграть {best}.",
        "plan": "План движка: {line}.",
    },
    "en": {
        "castling": "Castling tucks the king away safely and brings the rook into play.",
        "promotion": "Promotion gives a decisive material gain.",
        "mate": "Checkmate is the perfect finish to the attack.",
        "capture": "The capture changes the material balance and simplifies the game.",
        "check": "The check seizes the initiative and forces the opponent to react.",
        "opening": "The move follows the opening's ideas and fights for the centre.",
        "default": "The move improves a piece and fights for key squares.",
        "better_move": "It was better to play {best}.",
        "plan": "Engine plan: {line}.",
    },
}

_SYSTEM_PROMPT = (
    "You are a friendly chess coach giving concise spoken commentary on one move. "
    "Return ONLY a valid json object with exactly these keys: "
    '{"strength": "...", "prospects": "...", "key_idea": "..."}. '
    "strength: how strong the move is, using the classification, centipawn loss and accuracy. "
    "prospects: what the resulting position promises, plans, threats and who stands better. "
    "key_idea: the main chess idea or pattern behind the move, or the better idea if the move was a mistake. "
    "Write in {language_name}. Keep each field to one or two short sentences (under 220 characters), "
    "natural for text-to-speech: no markdown, no emoji, no line breaks, no extra keys."
)


def _api_key() -> str:
    try:
        stored = str(get_setting("deepseek_api_key", "") or "").strip()
    except Exception:  # noqa: BLE001 - DB may be unavailable in some call paths
        stored = ""
    return stored or os.getenv("DEEPSEEK_API_KEY", "").strip()


def _model_name() -> str:
    return os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat"


def _deepseek_url() -> str:
    base = (os.getenv("DEEPSEEK_API_BASE_URL", "") or "https://api.deepseek.com").strip().rstrip("/")
    return f"{base or 'https://api.deepseek.com'}/chat/completions"


def _extract_json(text: str) -> Optional[dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    for candidate in (cleaned, text):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError):
            pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError):
            pass
    return None


def _normalize_comment(raw: Optional[dict[str, Any]]) -> Optional[dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    aliases = {
        "strength": ("strength", "move_strength", "power"),
        "prospects": ("prospects", "perspectives", "future"),
        "key_idea": ("key_idea", "idea", "keyIdea"),
    }
    result: dict[str, str] = {}
    for field, keys in aliases.items():
        value = ""
        for key in keys:
            if isinstance(raw.get(key), str) and raw[key].strip():
                value = raw[key]
                break
        value = re.sub(r"\s+", " ", value.replace("**", "").replace("`", "")).strip()
        result[field] = value[:600]
    if not all(result.values()):
        return None
    return result


def _eval_cp(eval_info: dict[str, Any]) -> float:
    raw = eval_info.get("raw_cp")
    if isinstance(raw, (int, float)):
        return float(raw)
    mate = eval_info.get("mate")
    if mate is not None:
        return analysis.eval_to_white_cp(None, int(mate))
    score = eval_info.get("score_cp")
    return float(score) if isinstance(score, (int, float)) else 0.0


def _normalize_quality(fen_before: str, uci: str, quality: Optional[dict[str, Any]]) -> dict[str, Any]:
    source: dict[str, Any]
    if isinstance(quality, dict) and quality.get("classification"):
        source = quality
    else:
        source = analysis.analyze_move_quality(fen_before, uci, movetime_ms=200)
    eval_before = source.get("eval_before") if isinstance(source.get("eval_before"), dict) else {}
    eval_after = source.get("eval_after") if isinstance(source.get("eval_after"), dict) else {}
    best_line = source.get("best_line") if isinstance(source.get("best_line"), dict) else {}
    pv_san = source.get("best_line_pv_san") or best_line.get("pv_san") or []
    classification = str(source.get("classification") or "good")
    if classification not in CLASSIFICATIONS:
        classification = "good"
    return {
        "classification": classification,
        "cp_loss": round(float(source.get("cp_loss") or 0.0), 1),
        "accuracy": round(float(source.get("accuracy") or 0.0), 1),
        "eval_before_text": str(eval_before.get("text") or format_eval_text(eval_before)),
        "eval_before_cp": _eval_cp(eval_before),
        "eval_after_text": str(eval_after.get("text") or format_eval_text(eval_after)),
        "eval_after_cp": _eval_cp(eval_after),
        "best_move_san": source.get("best_move_san") or best_line.get("move_san"),
        "best_line_pv_san": [str(item) for item in pv_san[:8]],
    }


def format_eval_text(eval_info: dict[str, Any]) -> str:
    if not eval_info:
        return "0.00"
    mate = eval_info.get("mate")
    if mate is not None:
        try:
            return analysis.format_eval(None, int(mate))
        except (TypeError, ValueError):
            return "0.00"
    score = eval_info.get("score_cp")
    return analysis.format_eval(int(score) if isinstance(score, (int, float)) else 0, None)


def _board_facts(fen_before: str, uci: str, side: str, move_number: int, opening_name: Optional[str]) -> dict[str, Any]:
    board = rules.new_board(fen_before)
    move = rules.parse_uci_move(board, uci)
    san = board.san(move)
    piece = board.piece_at(move.from_square)
    captured = board.piece_at(move.to_square) if board.is_capture(move) else None
    flags = {
        "is_capture": bool(board.is_capture(move)),
        "is_castling": bool(board.is_castling(move)),
        "is_en_passant": bool(board.is_en_passant(move)),
        "promotion": chess.piece_name(move.promotion) if move.promotion else None,
    }
    board.push(move)
    material = 0
    values = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    for square in chess.SQUARES:
        occupant = board.piece_at(square)
        if not occupant:
            continue
        value = values.get(occupant.piece_type, 0)
        material += value if occupant.color == chess.WHITE else -value
    return {
        "san": san,
        "side": side,
        "move_number": move_number,
        "piece": chess.piece_name(piece.piece_type) if piece else None,
        "captured_piece": chess.piece_name(captured.piece_type) if captured else None,
        **flags,
        "gives_check": bool(board.is_check()),
        "is_checkmate": bool(board.is_checkmate()),
        "is_stalemate": bool(board.is_stalemate()),
        "material_white_minus_black": material,
        "fen_after": board.fen(),
        "opening": opening_name,
    }


def _cache_key(fen_before: str, uci: str, language: str, quality: dict[str, Any]) -> str:
    raw = "|".join([
        fen_before,
        uci,
        language,
        quality["classification"],
        f"{quality['cp_loss']:.1f}",
        str(quality.get("best_move_san") or ""),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_get(key: str) -> Optional[dict[str, Any]]:
    try:
        conn = connect()
        try:
            row = conn.execute("SELECT result FROM coach_cache WHERE cache_key = ?", (key,)).fetchone()
            if row:
                data = loads(row["result"], None)
                if isinstance(data, dict):
                    return data
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - cache must never break commentary
        pass
    return None


def _cache_put(key: str, result: dict[str, Any]) -> None:
    try:
        conn = connect()
        try:
            conn.execute(
                "INSERT INTO coach_cache (cache_key, result, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cache_key) DO UPDATE SET result = excluded.result, created_at = excluded.created_at",
                (key, dumps(result), now_iso()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _build_messages(
    language: str,
    facts: dict[str, Any],
    quality: dict[str, Any],
) -> list[dict[str, str]]:
    language_name = "English" if language == "en" else "Russian"
    payload = {
        "move_san": facts["san"],
        "move_number": facts["move_number"],
        "side": facts["side"],
        "classification": quality["classification"],
        "centipawn_loss": quality["cp_loss"],
        "accuracy_percent": quality["accuracy"],
        "eval_before_white": quality["eval_before_text"],
        "eval_after_white": quality["eval_after_text"],
        "best_move_san": quality["best_move_san"],
        "best_line_pv_san": quality["best_line_pv_san"],
        "opening": facts.get("opening"),
        "piece": facts.get("piece"),
        "captured_piece": facts.get("captured_piece"),
        "is_capture": facts["is_capture"],
        "is_castling": facts["is_castling"],
        "is_en_passant": facts["is_en_passant"],
        "promotion": facts["promotion"],
        "gives_check": facts["gives_check"],
        "is_checkmate": facts["is_checkmate"],
        "is_stalemate": facts["is_stalemate"],
        "material_white_minus_black": facts["material_white_minus_black"],
        "fen_after": facts["fen_after"],
    }
    return [
        {"role": "system", "content": _SYSTEM_PROMPT.replace("{language_name}", language_name)},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _call_deepseek(messages: list[dict[str, str]], max_tokens: int = 400, api_key: Optional[str] = None) -> str:
    key = (api_key or "").strip() or _api_key()
    if not key:
        raise ServiceError("API-ключ DeepSeek не задан", 400, "deepseek_key_missing")
    payload = {
        "model": _model_name(),
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": max_tokens,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    try:
        timeout = float(os.getenv("DEEPSEEK_TIMEOUT", "25"))
    except ValueError:
        timeout = 25.0
    try:
        response = httpx.post(
            _deepseek_url(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ServiceError("Пустой ответ DeepSeek", 502, "deepseek_bad_response")
        return content
    except ServiceError:
        raise
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ServiceError(f"DeepSeek вернул ошибку {code}", 502, "deepseek_error") from exc
    except Exception as exc:  # noqa: BLE001
        raise ServiceError("Не удалось связаться с DeepSeek", 502, "deepseek_unavailable") from exc


def _local_commentary(
    language: str,
    facts: dict[str, Any],
    quality: dict[str, Any],
) -> dict[str, str]:
    lang = "en" if language == "en" else "ru"
    classification = quality["classification"]
    loss_pawns = quality["cp_loss"] / 100.0
    best = quality.get("best_move_san")
    strength = _STRENGTH_TEMPLATES[lang][classification].format(loss=loss_pawns)
    if classification in ("inaccuracy", "mistake", "blunder") and best:
        hint = _IDEA_TEMPLATES[lang]["better_move"].format(best=best)
        strength = f"{strength} {hint}"

    score = quality["eval_after_cp"] if facts["side"] == "white" else -quality["eval_after_cp"]
    if facts["is_checkmate"]:
        prospects_key = "mate"
    elif score >= 500:
        prospects_key = "winning"
    elif score >= 120:
        prospects_key = "better"
    elif score <= -500:
        prospects_key = "losing"
    elif score <= -120:
        prospects_key = "worse"
    else:
        prospects_key = "equal"
    prospects = _PROSPECT_TEMPLATES[lang][prospects_key]
    extras: list[str] = []
    if facts["is_castling"]:
        extras.append(_IDEA_TEMPLATES[lang]["castling"])
    elif facts["is_capture"]:
        extras.append(_IDEA_TEMPLATES[lang]["capture"])
    elif facts["gives_check"] and not facts["is_checkmate"]:
        extras.append(_IDEA_TEMPLATES[lang]["check"])
    if facts["promotion"]:
        extras.append(_IDEA_TEMPLATES[lang]["promotion"])
    if extras:
        prospects = f"{prospects} {extras[0]}"

    if classification in ("inaccuracy", "mistake", "blunder") and best:
        key_idea = _IDEA_TEMPLATES[lang]["better_move"].format(best=best)
    elif facts["is_checkmate"]:
        key_idea = _IDEA_TEMPLATES[lang]["mate"]
    elif facts["is_castling"]:
        key_idea = _IDEA_TEMPLATES[lang]["castling"]
    elif facts["promotion"]:
        key_idea = _IDEA_TEMPLATES[lang]["promotion"]
    elif facts["gives_check"]:
        key_idea = _IDEA_TEMPLATES[lang]["check"]
    elif facts["is_capture"]:
        key_idea = _IDEA_TEMPLATES[lang]["capture"]
    elif facts.get("opening"):
        key_idea = _IDEA_TEMPLATES[lang]["opening"]
    else:
        key_idea = _IDEA_TEMPLATES[lang]["default"]
    pv = quality.get("best_line_pv_san") or []
    if pv:
        line = " ".join(pv[:4])
        key_idea = f"{key_idea} {_IDEA_TEMPLATES[lang]['plan'].format(line=line)}"

    return {
        "strength": strength[:600],
        "prospects": prospects[:600],
        "key_idea": key_idea[:600],
    }


def generate_commentary(
    fen_before: str,
    uci: str,
    ply: int = 0,
    move_number: int = 1,
    side: str = "white",
    language: str = "ru",
    quality: Optional[dict[str, Any]] = None,
    opening_name: Optional[str] = None,
) -> dict[str, Any]:
    lang = "en" if language == "en" else "ru"
    side = "black" if side == "black" else "white"
    facts = _board_facts(fen_before, uci, side, move_number, opening_name)
    normalized = _normalize_quality(fen_before, uci, quality)
    key = _cache_key(fen_before, uci, lang, normalized)
    cached = _cache_get(key)
    if cached:
        return {**cached, "ply": ply, "san": facts["san"], "uci": uci, "cached": True}

    warning: Optional[str] = None
    generated: Optional[dict[str, str]] = None
    if not _api_key():
        warning = "deepseek_key_missing"
    else:
        try:
            content = _call_deepseek(_build_messages(lang, facts, normalized))
            generated = _normalize_comment(_extract_json(content))
            if not generated:
                warning = "deepseek_bad_response"
        except ServiceError as exc:
            warning = exc.code
        except Exception:  # noqa: BLE001
            warning = "deepseek_unavailable"

    if generated:
        result = {
            "ply": ply,
            "san": facts["san"],
            "uci": uci,
            **generated,
            "source": "deepseek",
            "model": _model_name(),
            "cached": False,
            "warning": None,
        }
        _cache_put(key, result)
        return result

    fallback = _local_commentary(lang, facts, normalized)
    return {
        "ply": ply,
        "san": facts["san"],
        "uci": uci,
        **fallback,
        "source": "local",
        "model": None,
        "cached": False,
        "warning": warning or "deepseek_unavailable",
    }


def test_connection(api_key: Optional[str] = None) -> dict[str, Any]:
    key = (api_key or "").strip() or _api_key()
    if not key:
        return {"ok": False, "code": "deepseek_key_missing", "error": "API-ключ DeepSeek не задан", "model": None}
    try:
        content = _call_deepseek(
            [{"role": "user", "content": 'Reply with JSON {"ok": true}'}],
            max_tokens=20,
            api_key=key,
        )
        return {"ok": True, "code": "ok", "error": None, "model": _model_name(), "reply": content[:120]}
    except ServiceError as exc:
        return {"ok": False, "code": exc.code, "error": exc.message, "model": _model_name()}
