"""Private online room manager with WebSocket play."""

from __future__ import annotations

import secrets
import time
from typing import Any, Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.db import now_iso
from app.errors import ServiceError
from app.services import games, rules

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def _now() -> float:
    return time.time()


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ REST helpers
    def _cleanup(self) -> None:
        cutoff = _now() - 6 * 3600
        for code in list(self.rooms):
            room = self.rooms[code]
            if not room["connections"] and room["created_ts"] < cutoff:
                self.rooms.pop(code, None)

    def create_room(
        self,
        player_name: str = "Player",
        player_id: Optional[str] = None,
        color: str = "white",
        time_control: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        with_lock = None  # single event loop / thread, no lock needed for sync dict ops
        _ = with_lock
        self._cleanup()
        tc = games._normalize_time_control(time_control)
        if color == "random":
            host_color = secrets.choice(["white", "black"])
        elif color in ("white", "black"):
            host_color = color
        else:
            raise ServiceError("Некорректный выбор цвета", 400, "invalid_color")
        code = _new_code()
        while code in self.rooms:
            code = _new_code()
        name = (player_name or "Player").strip()[:40] or "Player"
        token = secrets.token_urlsafe(24)
        room = {
            "code": code,
            "host_token": token,
            "guest_token": None,
            "host_name": name,
            "guest_name": None,
            "host_player_id": player_id,
            "guest_player_id": None,
            "host_color": host_color,
            "guest_color": "black" if host_color == "white" else "white",
            "time_control": tc,
            "status": "waiting",
            "game": None,
            "game_id": None,
            "draw_offer": None,
            "rematch_votes": set(),
            "connections": {},
            "created_at": now_iso(),
            "created_ts": _now(),
        }
        self.rooms[code] = room
        return {
            "code": code,
            "host_token": token,
            "host_color": host_color,
            "guest_color": room["guest_color"],
            "room": self.public_room(room),
        }

    def get_room(self, code: str) -> dict[str, Any]:
        room = self.rooms.get((code or "").upper())
        if not room:
            raise ServiceError("Комната не найдена", 404, "room_not_found")
        return room

    def public_room(self, room: dict[str, Any]) -> dict[str, Any]:
        connected = {"white": False, "black": False}
        for conn in room["connections"].values():
            if conn["role"] == "host":
                connected[room["host_color"]] = True
            elif conn["role"] == "guest":
                connected[room["guest_color"]] = True
        return {
            "code": room["code"],
            "status": room["status"],
            "host_name": room["host_name"],
            "guest_name": room["guest_name"],
            "host_color": room["host_color"],
            "guest_color": room["guest_color"],
            "time_control": room["time_control"],
            "game_id": room["game_id"],
            "draw_offer_by": room["draw_offer"],
            "rematch_requested": sorted(room["rematch_votes"]),
            "players_connected": connected,
            "created_at": room["created_at"],
        }

    def get_room_info(self, code: str) -> dict[str, Any]:
        room = self.get_room(code)
        return self.public_room(room)

    # ------------------------------------------------------------------ WebSocket
    async def _send(self, ws: WebSocket, payload: dict[str, Any]) -> None:
        try:
            await ws.send_json(payload)
        except Exception:  # noqa: BLE001
            pass

    async def _broadcast_state(self, room: dict[str, Any]) -> None:
        game_payload = None
        if room["game"] is not None:
            games._sync_timeout(room["game"])
            if room["game"]["status"] != "active" and room["status"] == "playing":
                room["status"] = "finished"
            game_payload = games._serialize(room["game"])
        state = {
            "type": "state",
            "room": self.public_room(room),
            "game": game_payload,
            "server_time": games.now_ms(),
        }
        for conn in list(room["connections"].values()):
            await self._send(conn["ws"], state)

    async def _send_error(self, ws: WebSocket, message: Any, code: str = "error") -> None:
        await self._send(ws, {"type": "error", "code": code, "message": message})

    def _role_side(self, room: dict[str, Any], role: str) -> Optional[str]:
        if role == "host":
            return room["host_color"]
        if role == "guest":
            return room["guest_color"]
        return None

    def _start_initial_game(self, room: dict[str, Any]) -> None:
        if room["game"] is not None:
            return
        white_id = black_id = None
        if room["host_color"] == "white":
            white_id, black_id = room["host_player_id"], room["guest_player_id"]
        else:
            white_id, black_id = room["guest_player_id"], room["host_player_id"]
        white_name = room["host_name"] if room["host_color"] == "white" else room["guest_name"]
        black_name = room["host_name"] if room["host_color"] == "black" else room["guest_name"]
        game = games.create_online_game(
            white_name or "White",
            black_name or "Black",
            white_id,
            black_id,
            room["time_control"],
        )
        room["game_id"] = game["id"]
        room["game"] = games._decode(games._load_row(game["id"]))
        room["status"] = "playing"

    def _finish_internal(self, room: dict[str, Any], result: str, reason: str) -> None:
        game = room["game"]
        if game["status"] == "active":
            games._finish(game, result, reason)
            games._refresh_pgn(game)
            games._persist(game)
        room["status"] = "finished"
        room["draw_offer"] = None

    async def _handle_message(self, room: dict[str, Any], conn: dict[str, Any], data: dict[str, Any]) -> None:
        ws = conn["ws"]
        msg_type = data.get("type")
        role = conn["role"]
        side = self._role_side(room, role)
        game = room["game"]

        if msg_type == "ping":
            await self._send(ws, {"type": "pong"})
            return

        if msg_type == "state":
            await self._broadcast_state(room)
            return

        if msg_type == "timeout_check":
            if game is not None:
                games._sync_timeout(game)
                if game["status"] != "active":
                    room["status"] = "finished"
                await self._broadcast_state(room)
            return

        if role not in ("host", "guest"):
            await self._send_error(ws, {"ru": "Наблюдатели не могут ходить", "en": "Spectators cannot act"}, "spectator")
            return

        if msg_type == "move":
            if game is None or room["status"] != "playing":
                await self._send_error(ws, {"ru": "Партия ещё не активна", "en": "Game is not active"}, "not_playing")
                return
            uci = str(data.get("uci") or "").strip().lower()
            try:
                games._online_move(game, side, uci)
            except ServiceError as exc:
                await self._send_error(ws, exc.message, exc.code)
                return
            if game["status"] != "active":
                room["status"] = "finished"
            room["draw_offer"] = None
            await self._broadcast_state(room)
            return

        if msg_type == "resign":
            if game is not None and game["status"] == "active":
                board = games._board(game)
                self._finish_internal(room, rules.winner_for_resign(board, side), "resignation")
            await self._broadcast_state(room)
            return

        if msg_type == "claim_draw":
            if game is not None and game["status"] == "active":
                board = games._board(game)
                reason = rules.claimable_draw_reason(board)
                if reason:
                    self._finish_internal(room, rules.RESULT_DRAW, reason)
                    await self._broadcast_state(room)
                else:
                    await self._send_error(
                        ws,
                        {"ru": "Сейчас нельзя заявить ничью", "en": "Draw cannot be claimed now"},
                        "no_claim",
                    )
            return

        if msg_type == "draw_offer":
            if game is not None and game["status"] == "active":
                room["draw_offer"] = side
                await self._broadcast_state(room)
            return

        if msg_type == "draw_decline":
            if room["draw_offer"] is not None:
                room["draw_offer"] = None
                await self._broadcast_state(room)
            return

        if msg_type == "draw_accept":
            if game is not None and game["status"] == "active" and room["draw_offer"] and room["draw_offer"] != side:
                self._finish_internal(room, rules.RESULT_DRAW, "agreement")
                await self._broadcast_state(room)
            return

        if msg_type == "rematch":
            if room["status"] != "finished":
                await self._send_error(
                    ws,
                    {"ru": "Рематч доступен после окончания партии", "en": "Rematch is available after the game"},
                    "not_finished",
                )
                return
            room["rematch_votes"].add(role)
            if {"host", "guest"}.issubset(room["rematch_votes"]):
                room["host_color"], room["guest_color"] = room["guest_color"], room["host_color"]
                room["game"] = None
                room["game_id"] = None
                room["draw_offer"] = None
                room["rematch_votes"] = set()
                self._start_initial_game(room)
            await self._broadcast_state(room)
            return

        await self._send_error(ws, {"ru": "Неизвестное действие", "en": "Unknown action"}, "unknown_action")

    async def handle_websocket(
        self,
        ws: WebSocket,
        code: str,
        name: str = "",
        token: str = "",
        player_id: Optional[str] = None,
    ) -> None:
        await ws.accept()
        room = self.rooms.get((code or "").upper())
        if not room:
            await self._send_error(ws, {"ru": "Комната не найдена", "en": "Room not found"}, "room_not_found")
            await ws.close(code=4404)
            return

        clean_name = (name or "").strip()[:40]
        assigned_role = "spectator"
        assigned_token = None
        if token and token == room["host_token"]:
            assigned_role = "host"
            assigned_token = room["host_token"]
            if clean_name:
                room["host_name"] = clean_name
            if player_id and not room["host_player_id"]:
                room["host_player_id"] = player_id
        elif token and room.get("guest_token") and token == room["guest_token"]:
            assigned_role = "guest"
            assigned_token = room["guest_token"]
            if clean_name:
                room["guest_name"] = clean_name
            if player_id and not room["guest_player_id"]:
                room["guest_player_id"] = player_id
        elif room.get("guest_token") is None:
            assigned_role = "guest"
            assigned_token = secrets.token_urlsafe(24)
            room["guest_token"] = assigned_token
            room["guest_name"] = clean_name or "Guest"
            room["guest_player_id"] = player_id
            self._start_initial_game(room)
        else:
            assigned_role = "spectator"
            clean_name = clean_name or "Spectator"

        conn_id = id(ws)
        conn = {"ws": ws, "role": assigned_role, "name": clean_name, "token": assigned_token, "player_id": player_id}
        room["connections"][conn_id] = conn

        await self._send(ws, {
            "type": "joined",
            "role": assigned_role,
            "token": assigned_token,
            "code": room["code"],
            "name": conn["name"],
            "player_id": player_id,
        })
        room["last_activity_ts"] = _now()
        await self._broadcast_state(room)

        try:
            while True:
                data = await ws.receive_json()
                if not isinstance(data, dict):
                    continue
                await self._handle_message(room, conn, data)
        except WebSocketDisconnect:
            pass
        except Exception:  # noqa: BLE001
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass
        finally:
            room["connections"].pop(conn_id, None)
            if room["connections"]:
                await self._broadcast_state(room)


_manager: Optional[RoomManager] = None


def get_rooms() -> RoomManager:
    global _manager
    if _manager is None:
        _manager = RoomManager()
    return _manager
