"""Pydantic schemas for the public Guest hybrid chatbot endpoint."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatHistoryItem(BaseModel):
    """Single conversation turn supplied as short context (max 6 recent turns)."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Nội dung tin nhắn không được để trống.")
        return cleaned


class GuestChatRequest(BaseModel):
    """Public request payload for POST /api/v1/public/chat."""

    message: str = Field(min_length=1, max_length=400)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=6)

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Vui lòng nhập câu hỏi.")
        return cleaned


class ChatAction(BaseModel):
    """Quick navigation pill returned by the chatbot."""

    label: str
    route: str


class GuestChatResponse(BaseModel):
    """Response payload returned by POST /api/v1/public/chat."""

    reply: str
    mode: Literal["groq", "gemini", "offline"]
    actions: list[ChatAction] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
