"""Online room REST and WebSocket endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, WebSocket
from fastapi.params import Query

from app.schemas import RoomCreateIn
from app.services.rooms import get_rooms

router = APIRouter(tags=["rooms"])


@router.post("/api/rooms")
def create_room(body: RoomCreateIn) -> dict[str, Any]:
    return get_rooms().create_room(
        player_name=body.player_name,
        player_id=body.player_id,
        color=body.color,
        time_control=body.time_control.model_dump(),
    )


@router.get("/api/rooms/{code}")
def get_room(code: str) -> dict[str, Any]:
    return get_rooms().get_room_info(code)


@router.websocket("/ws/rooms/{code}")
async def room_websocket(
    websocket: WebSocket,
    code: str,
    name: str = Query(default=""),
    token: str = Query(default=""),
    player_id: Optional[str] = Query(default=None),
) -> None:
    await get_rooms().handle_websocket(
        websocket,
        code,
        name=name,
        token=token,
        player_id=player_id,
    )
