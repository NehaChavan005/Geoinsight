"""Environmental LLM assistant API."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.assistant.service import ask_assistant


router = APIRouter(prefix="/api/v1/assistant", tags=["Environmental Assistant"])


class AssistantRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1200)
    district: str | None = None
    state: str | None = None
    month: str | None = None


@router.post("/chat")
def chat(request: AssistantRequest):
    try:
        result = ask_assistant(
            request.question,
            {
                "district": request.district,
                "state": request.state,
                "month": request.month,
            },
        )
        return {
            "question": request.question,
            "context": {
                "district": request.district,
                "state": request.state,
                "month": request.month,
            },
            **result,
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ASSISTANT_INPUT", "message": str(exc)},
        )
