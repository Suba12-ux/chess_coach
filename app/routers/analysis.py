"""Analysis and game review endpoints."""

from typing import Any

from fastapi import APIRouter

from app.schemas import ReviewIn
from app.services import analysis

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.post("/review")
def start_review(body: ReviewIn) -> dict[str, Any]:
    return analysis.start_review_job(
        game_id=body.game_id,
        pgn=body.pgn,
        fen=body.fen,
        depth=body.depth,
        movetime_ms=body.movetime_ms,
    )


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    return analysis.get_job(job_id)
