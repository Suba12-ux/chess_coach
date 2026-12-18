"""Chess coach commentary endpoints."""

from typing import Any, Optional

from fastapi import APIRouter

from app.schemas import CoachTestIn, MoveCommentaryIn
from app.services import coach

router = APIRouter(prefix="/api/coach", tags=["coach"])


@router.post("/commentary")
def commentary(body: MoveCommentaryIn) -> dict[str, Any]:
    return coach.generate_commentary(
        fen_before=body.fen_before,
        uci=body.uci,
        ply=body.ply,
        move_number=body.move_number,
        side=body.side,
        language=body.language,
        quality=body.quality.model_dump() if body.quality else None,
        opening_name=body.opening_name,
    )


@router.post("/test")
def test_connection(body: Optional[CoachTestIn] = None) -> dict[str, Any]:
    return coach.test_connection(body.api_key if body else None)
