from dataclasses import dataclass, field
from typing import List, Optional
from datetime import datetime
import uuid


@dataclass
class DocumentChunk:
    """A chunk of a document with its metadata."""
    content: str
    source: str
    chunk_index: int
    doc_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    metadata: dict = field(default_factory=dict)


@dataclass
class RetrievedChunk:
    """A retrieved chunk with its similarity score."""
    chunk: DocumentChunk
    score: float


@dataclass
class RAGQuery:
    """A user query to the RAG pipeline."""
    question: str
    query_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = field(default_factory=datetime.utcnow)
    session_id: Optional[str] = None


@dataclass
class RAGResponse:
    """The full response from the RAG pipeline."""
    query: RAGQuery
    answer: str
    retrieved_chunks: List[RetrievedChunk]
    llm_model: str
    prompt_version: str
    latency_ms: float
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    error: Optional[str] = None

    @property
    def context_text(self) -> str:
        return "\n\n---\n\n".join(
            [f"[Source: {rc.chunk.source}]\n{rc.chunk.content}"
             for rc in self.retrieved_chunks]
        )