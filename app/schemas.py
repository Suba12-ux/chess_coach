"""Pydantic schemas for API requests."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MoveIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_square: str = Field(alias="from", pattern=r"^[a-h][1-8]$")
    to_square: str = Field(alias="to", pattern=r"^[a-h][1-8]$")
    promotion: Optional[str] = Field(default=None, pattern=r"^[qrbnQRBN]$")

    def to_uci(self) -> str:
        promotion = self.promotion.lower() if self.promotion else ""
        return f"{self.from_square}{self.to_square}{promotion}"


class TimeControlIn(BaseModel):
    initial_ms: Optional[int] = Field(default=300000, ge=100, le=6 * 3600 * 1000)
    increment_ms: int = Field(default=0, ge=0, le=60000)
    label: str = Field(default="5+0", max_length=32)

    @field_validator("label", mode="before")
    @classmethod
    def _label(cls, value) -> str:
        if value is None:
            return ""
        return str(value)[:32]


class CreateGameIn(BaseModel):
    mode: Literal["bot", "local"] = "bot"
    color: Literal["white", "black", "random"] = "white"
    bot_level: int = Field(default=3, ge=1, le=10)
    time_control: TimeControlIn = Field(default_factory=TimeControlIn)
    player_name: str = Field(default="Player", max_length=40)
    player_id: Optional[str] = Field(default=None, max_length=64)


class EndgameStartIn(BaseModel):
    player_name: str = Field(default="Player", max_length=40)
    player_id: Optional[str] = Field(default=None, max_length=64)


class RoomCreateIn(BaseModel):
    player_name: str = Field(default="Player", max_length=40)
    player_id: Optional[str] = Field(default=None, max_length=64)
    color: Literal["white", "black", "random"] = "white"
    time_control: TimeControlIn = Field(default_factory=TimeControlIn)


class ResignIn(BaseModel):
    side: Optional[Literal["white", "black"]] = None


class DrawIn(BaseModel):
    action: Literal["offer", "accept", "decline"] = "offer"
    side: Optional[Literal["white", "black"]] = None


class EngineEvalIn(BaseModel):
    fen: str = Field(min_length=10, max_length=200)
    depth: Optional[int] = Field(default=None, ge=1, le=40)
    movetime_ms: Optional[int] = Field(default=None, ge=10, le=15000)
    multipv: int = Field(default=3, ge=1, le=5)


class MoveQualityIn(BaseModel):
    fen_before: str = Field(min_length=10, max_length=200)
    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    depth: Optional[int] = Field(default=None, ge=1, le=30)
    movetime_ms: Optional[int] = Field(default=None, ge=10, le=10000)


class EvalSummary(BaseModel):
    text: Optional[str] = Field(default=None, max_length=32)
    raw_cp: Optional[float] = None
    score_cp: Optional[int] = None
    mate: Optional[int] = None


class MoveQualitySummary(BaseModel):
    classification: Optional[Literal["best", "excellent", "good", "inaccuracy", "mistake", "blunder"]] = None
    cp_loss: Optional[float] = Field(default=None, ge=0, le=100000)
    accuracy: Optional[float] = Field(default=None, ge=0, le=100)
    eval_before: Optional[EvalSummary] = None
    eval_after: Optional[EvalSummary] = None
    best_move_san: Optional[str] = Field(default=None, max_length=32)
    best_line_pv_san: list[str] = Field(default_factory=list, max_length=20)


class MoveCommentaryIn(BaseModel):
    fen_before: str = Field(min_length=10, max_length=200)
    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    ply: int = Field(default=0, ge=0, le=2000)
    move_number: int = Field(default=1, ge=1, le=1000)
    side: Literal["white", "black"] = "white"
    language: Literal["ru", "en"] = "ru"
    opening_name: Optional[str] = Field(default=None, max_length=120)
    quality: Optional[MoveQualitySummary] = None


class CoachTestIn(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=300)


class TtsSpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["ru", "en"] = "ru"
    voice: Optional[str] = Field(default=None, max_length=80)


class ReviewIn(BaseModel):
    game_id: Optional[str] = None
    pgn: Optional[str] = Field(default=None, max_length=200000)
    fen: Optional[str] = Field(default=None, max_length=200)
    depth: Optional[int] = Field(default=None, ge=1, le=30)
    movetime_ms: Optional[int] = Field(default=None, ge=10, le=10000)


class PuzzleMoveIn(BaseModel):
    ply: int = Field(ge=0, le=100)
    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    elapsed_ms: Optional[int] = Field(default=None, ge=0)


class LessonCheckIn(BaseModel):
    step: int = Field(ge=0, le=200)
    uci: Optional[str] = Field(default=None, max_length=5)
    answer: Optional[str] = Field(default=None, max_length=100)


class OpeningCheckIn(BaseModel):
    ply: int = Field(ge=0, le=100)
    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")


class ImportPgnIn(BaseModel):
    pgn: str = Field(min_length=2, max_length=200000)
    white_name: str = Field(default="White", max_length=40)
    black_name: str = Field(default="Black", max_length=40)
    player_id: Optional[str] = Field(default=None, max_length=64)


class OpeningIdentifyIn(BaseModel):
    moves_uci: list[str] = Field(default_factory=list, max_length=500)
    moves_san: list[str] = Field(default_factory=list, max_length=500)

    @field_validator("moves_uci")
    @classmethod
    def _uci(cls, value: list[str]) -> list[str]:
        for item in value:
            if len(item) not in (4, 5) or any(ch not in "abcdefgh12345678qrbn" for ch in item.lower()):
                raise ValueError("invalid uci move")
        return [item.lower() for item in value]
