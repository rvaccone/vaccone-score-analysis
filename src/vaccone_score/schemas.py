from typing import Literal

from pydantic import BaseModel, Field

LambdaSource = Literal["provided", "cross_validated", "default"]


class Match(BaseModel):
    id: str  # Should be UUID v4
    teamA: list[str]
    teamB: list[str]
    scoreA: int = Field(ge=0)
    scoreB: int = Field(ge=0)
    createdAt: str


class AnalyzeRequest(BaseModel):
    matches: list[Match]
    # The regularization strength is always chosen automatically via
    # cross-validation; there is no client-facing knob for it.


class ParticipantRating(BaseModel):
    participant: str
    rating: float
    matchesPlayed: int = Field(ge=0)
    wins: int = Field(ge=0)
    losses: int = Field(ge=0)
    pointDifferential: int


class AnalyzeResponse(BaseModel):
    participantOrder: list[str]
    ratings: dict[str, float]
    ranking: list[ParticipantRating]
    lambda_: float
    lambdaSource: LambdaSource
    matchCount: int
    rmse: float
    mae: float
