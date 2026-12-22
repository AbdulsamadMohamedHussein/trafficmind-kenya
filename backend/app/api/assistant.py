"""Assistant (RAG) endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import KnowledgeDocument
from app.rag import assistant

router = APIRouter(tags=["assistant"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=10)


class IngestRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    source: str | None = Field(default=None, max_length=255)
    publication_date: date | None = None


@router.post("/assistant/ask")
async def ask_question(request: AskRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    return await assistant.ask(session, request.question, top_k=request.top_k)


@router.post("/assistant/documents")
def ingest_document(request: IngestRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    return assistant.ingest_document(
        session,
        name=request.name,
        content=request.content,
        source=request.source,
        publication_date=request.publication_date,
    )


@router.get("/assistant/documents")
def list_documents(session: Session = Depends(get_db)) -> dict[str, Any]:
    rows = session.execute(
        select(
            KnowledgeDocument.id,
            KnowledgeDocument.document_name,
            KnowledgeDocument.document_source,
            KnowledgeDocument.publication_date,
        ).order_by(KnowledgeDocument.id)
    ).all()
    documents = [
        {
            "id": row.id,
            "document_name": row.document_name,
            "document_source": row.document_source,
            "publication_date": row.publication_date.isoformat() if row.publication_date else None,
        }
        for row in rows
    ]
    return {"count": len(documents), "documents": documents}
