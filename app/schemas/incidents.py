"""Schémas de validation de l'API incident."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.rag import DiagnosticAnswer


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=20_000)
    service: str = Field(min_length=1, max_length=120)
    severity: Literal["low", "medium", "high", "critical"]


class IncidentUpdate(BaseModel):
    status: Literal["confirmed", "rejected", "unresolved"] | None = None
    feedback: int | None = Field(default=None, ge=1, le=5)


class IncidentResponse(BaseModel):
    id: str
    title: str
    description: str
    service: str
    severity: str
    status: str
    feedback: int | None
    created_at: datetime
    analysis: DiagnosticAnswer | None = None
