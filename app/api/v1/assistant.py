"""Environmental LLM assistant API."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from uuid import uuid4
from datetime import datetime, timezone
import json

from app.database import sqlite_transaction

from app.assistant.service import ask_assistant


router = APIRouter(prefix="/api/v1/assistant", tags=["Environmental Assistant"])


class AssistantRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1200)
    district: str | None = None
    state: str | None = None
    month: str | None = None
    conversation_id: str | None = None
    user_id: str | None = None


class ConversationRequest(BaseModel):
    district: str | None = None
    state: str | None = None
    month: str | None = None
    conversation_id: str | None = None
    user_id: str | None = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _init_chat_schema():
    with sqlite_transaction() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversation (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                district_id TEXT,
                state_id TEXT,
                month TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS conversation_message (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tools_json TEXT,
                sources_json TEXT,
                fallback INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_message_conversation
                ON conversation_message(conversation_id);
            """
        )


def _conversation_id(request: AssistantRequest) -> str:
    return request.conversation_id or str(uuid4())


@router.post("/conversations")
def create_conversation(request: ConversationRequest):
    _init_chat_schema()
    conversation_id = _conversation_id(request)
    now = _utc_now()
    with sqlite_transaction() as connection:
        connection.execute(
            "INSERT OR IGNORE INTO conversation "
            "(id,user_id,district_id,state_id,month,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                conversation_id,
                request.user_id,
                request.district,
                request.state,
                request.month,
                now,
                now,
            ),
        )
    return {"conversation_id": conversation_id}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user_id: str | None = None):
    _init_chat_schema()
    with sqlite_transaction() as connection:
        conversation = connection.execute(
            "SELECT * FROM conversation WHERE id=?",
            (conversation_id,),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail={"code": "CONVERSATION_NOT_FOUND", "message": "Unknown conversation"})
        if conversation["user_id"] and user_id and conversation["user_id"] != user_id:
            raise HTTPException(status_code=403, detail={"code": "CONVERSATION_FORBIDDEN", "message": "Conversation belongs to another user"})
        messages = connection.execute(
            "SELECT * FROM conversation_message WHERE conversation_id=? ORDER BY created_at",
            (conversation_id,),
        ).fetchall()
    return {
        "conversation": dict(conversation),
        "messages": [dict(row) for row in messages],
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user_id: str | None = None):
    _init_chat_schema()
    with sqlite_transaction() as connection:
        conversation = connection.execute(
            "SELECT user_id FROM conversation WHERE id=?", (conversation_id,)
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail={"code": "CONVERSATION_NOT_FOUND", "message": "Unknown conversation"})
        if conversation["user_id"] and user_id and conversation["user_id"] != user_id:
            raise HTTPException(status_code=403, detail={"code": "CONVERSATION_FORBIDDEN", "message": "Conversation belongs to another user"})
        connection.execute("DELETE FROM conversation_message WHERE conversation_id=?", (conversation_id,))
        connection.execute("DELETE FROM conversation WHERE id=?", (conversation_id,))
    return {"deleted": True, "conversation_id": conversation_id}


@router.post("/chat")
def chat(request: AssistantRequest):
    try:
        _init_chat_schema()
        conversation_id = _conversation_id(request)
        now = _utc_now()
        with sqlite_transaction() as connection:
            existing = connection.execute(
                "SELECT user_id FROM conversation WHERE id=?", (conversation_id,)
            ).fetchone()
            if existing and existing["user_id"] and request.user_id and existing["user_id"] != request.user_id:
                raise HTTPException(status_code=403, detail={"code": "CONVERSATION_FORBIDDEN", "message": "Conversation belongs to another user"})
            connection.execute(
                "INSERT OR IGNORE INTO conversation "
                "(id,user_id,district_id,state_id,month,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (conversation_id, request.user_id, request.district, request.state, request.month, now, now),
            )
            connection.execute(
                "INSERT INTO conversation_message "
                "(id,conversation_id,role,content,tools_json,sources_json,fallback,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (str(uuid4()), conversation_id, "user", request.question, None, None, 0, now),
            )
        result = ask_assistant(
            request.question,
            {
                "district": request.district,
                "state": request.state,
                "month": request.month,
            },
        )
        response = {
            "question": request.question,
            "conversation_id": conversation_id,
            "context": {
                "district": request.district,
                "state": request.state,
                "month": request.month,
            },
            **result,
        }
        with sqlite_transaction() as connection:
            connection.execute(
                "INSERT INTO conversation_message "
                "(id,conversation_id,role,content,tools_json,sources_json,fallback,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()),
                    conversation_id,
                    "assistant",
                    result["answer"],
                    json.dumps(result.get("tools_called", [])),
                    json.dumps(result.get("sources", [])),
                    int(bool(result.get("fallback", False))),
                    _utc_now(),
                ),
            )
            connection.execute(
                "UPDATE conversation SET updated_at=? WHERE id=?",
                (_utc_now(), conversation_id),
            )
        return response
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ASSISTANT_INPUT", "message": str(exc)},
        )
