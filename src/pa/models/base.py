from __future__ import annotations

from typing import Protocol
from typing import Optional

from pydantic import BaseModel, Field


class ModelMessage(BaseModel):
    role: str
    content: str


class ModelRequest(BaseModel):
    messages: list[ModelMessage]
    temperature: float = 0.1
    max_tokens: Optional[int] = None


class ModelResponse(BaseModel):
    content: str
    provider: str
    model: str
    raw: dict = Field(default_factory=dict)


class ModelProvider(Protocol):
    name: str
    model: str

    def generate(self, request: ModelRequest) -> ModelResponse:
        ...
