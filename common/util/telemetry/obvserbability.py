"""
Langfuse Observability Layer
----------------------------
Provides tracing for the RAG pipeline: one trace per question,
with spans for ingestion, retrieval, and LLM generation.

Falls back gracefully to console/file logging if Langfuse is not configured.
"""

import json
import logging
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

from common.config.settings import LangfuseConfig

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Stub span/trace objects (used when Langfuse SDK is unavailable)
# ---------------------------------------------------------------------------

class _StubSpan:
    """Mirrors the Langfuse Span interface for offline/stub mode."""

    def __init__(self, name: str, trace_id: str, parent_id: Optional[str] = None):
        self.span_id = str(uuid.uuid4())
        self.name = name
        self.trace_id = trace_id
        self.parent_id = parent_id
        self._start = time.time()
        self._metadata: Dict[str, Any] = {}
        self._input: Any = None
        self._output: Any = None
        self._level: str = "DEFAULT"

    # -- Langfuse-compatible API --

    def update(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, f"_{k}", v)
        return self

    def end(self, output: Any = None, **kwargs):
        duration_ms = (time.time() - self._start) * 1000
        if output is not None:
            self._output = output
        self._log_to_console(duration_ms)

    def _log_to_console(self, duration_ms: float):
        record = {
            "event": "span_end",
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "name": self.name,
            "duration_ms": round(duration_ms, 2),
            "input": self._input,
            "output": self._output,
            "metadata": self._metadata,
        }
        logger.info("[LANGFUSE-STUB] %s", json.dumps(record, default=str))


class _StubGeneration(_StubSpan):
    """Mirrors Langfuse Generation for LLM calls."""

    def __init__(self, name: str, trace_id: str, parent_id: Optional[str] = None,
                 model: str = "", prompt_tokens: int = 0):
        super().__init__(name, trace_id, parent_id)
        self._model = model
        self._prompt_tokens = prompt_tokens
        self._completion_tokens = 0
        self._usage: Dict[str, int] = {}

    def end(self, output: Any = None, usage: Optional[Dict] = None, **kwargs):
        if usage:
            self._usage = usage
        super().end(output=output)


class _StubTrace:
    """Mirrors the Langfuse Trace interface."""

    def __init__(self, trace_id: str, name: str, user_id: Optional[str] = None,
                 session_id: Optional[str] = None, metadata: Optional[Dict] = None):
        self.trace_id = trace_id
        self.name = name
        self.user_id = user_id
        self.session_id = session_id
        self.metadata = metadata or {}
        self._start = time.time()

        record = {
            "event": "trace_start",
            "trace_id": self.trace_id,
            "name": self.name,
            "session_id": self.session_id,
            "metadata": self.metadata,
            "timestamp": datetime.utcnow().isoformat(),
        }
        logger.info("[LANGFUSE-STUB] %s", json.dumps(record, default=str))

    def span(self, name: str, input: Any = None, metadata: Optional[Dict] = None,
             **kwargs) -> _StubSpan:
        s = _StubSpan(name, self.trace_id)
        s._input = input
        s._metadata = metadata or {}
        return s

    def generation(self, name: str, model: str = "", input: Any = None,
                   metadata: Optional[Dict] = None, **kwargs) -> _StubGeneration:
        g = _StubGeneration(name, self.trace_id, model=model)
        g._input = input
        g._metadata = metadata or {}
        return g

    def update(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, f"_{k}", v)
        return self

    def end(self, output: Any = None):
        duration_ms = (time.time() - self._start) * 1000
        record = {
            "event": "trace_end",
            "trace_id": self.trace_id,
            "name": self.name,
            "duration_ms": round(duration_ms, 2),
            "output": output,
        }
        logger.info("[LANGFUSE-STUB] %s", json.dumps(record, default=str))


# ---------------------------------------------------------------------------
# Real Langfuse wrapper
# ---------------------------------------------------------------------------

class _RealTrace:
    """Thin wrapper around a real langfuse Trace object."""

    def __init__(self, lf_trace, trace_id: str):
        self._lf = lf_trace
        self.trace_id = trace_id

    def span(self, name: str, input: Any = None, metadata: Optional[Dict] = None,
             **kwargs):
        return self._lf.span(name=name, input=input, metadata=metadata, **kwargs)

    def generation(self, name: str, model: str = "", input: Any = None,
                   metadata: Optional[Dict] = None, **kwargs):
        return self._lf.generation(name=name, model=model, input=input,
                                   metadata=metadata, **kwargs)

    def update(self, **kwargs):
        self._lf.update(**kwargs)
        return self

    def end(self, output: Any = None):
        self._lf.update(output=output)


# ---------------------------------------------------------------------------
# Main ObservabilityClient
# ---------------------------------------------------------------------------

class ObservabilityClient:
    """
    Unified observability client.

    Usage
    -----
    client = ObservabilityClient(cfg)

    with client.trace("rag_query", question="...") as trace:
        with client.span(trace, "retrieval", input=question) as span:
            chunks = retrieve(question)
            span.end(output={"n_chunks": len(chunks)})

        with client.generation_span(trace, model="gpt-3.5-turbo",
                                     prompt=prompt, input=question) as gen:
            answer = llm(prompt)
            gen.end(output=answer)
    """

    def __init__(self, cfg: LangfuseConfig):
        self._cfg = cfg
        self._lf_client = None
        self._stub_mode = True

        if cfg.enabled and cfg.secret_key and cfg.public_key:
            try:
                from langfuse import Langfuse  # type: ignore
                self._lf_client = Langfuse(
                    secret_key=cfg.secret_key,
                    public_key=cfg.public_key,
                    host=cfg.base_url,
                )
                self._stub_mode = False
                logger.info("Langfuse connected → %s", cfg.base_url)
            except ImportError:
                logger.warning("langfuse package not installed; running in stub mode.")
            except Exception as exc:
                logger.warning("Could not connect to Langfuse (%s); stub mode.", exc)
        else:
            logger.info("Langfuse not configured; running in stub mode.")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start_trace(
        self,
        name: str,
        trace_id: Optional[str] = None,
        question: Optional[str] = None,
        session_id: Optional[str] = None,
        metadata: Optional[Dict] = None,
    ):
        """Start a new trace. Returns a trace object (real or stub)."""
        tid = trace_id or str(uuid.uuid4())
        meta = metadata or {}

        if self._stub_mode:
            return _StubTrace(
                trace_id=tid,
                name=name,
                session_id=session_id,
                metadata={**meta, "question": question},
            )

        lf_trace = self._lf_client.trace(
            id=tid,
            name=name,
            input={"question": question},
            session_id=session_id,
            metadata=meta,
        )
        return _RealTrace(lf_trace, trace_id=tid)

    @contextmanager
    def retrieval_span(self, trace, question: str, top_k: int):
        """Context manager for the retrieval span."""
        if self._stub_mode:
            span = trace.span(
                name="retrieval",
                input={"question": question, "top_k": top_k},
                metadata={"component": "vector_store"},
            )
        else:
            span = trace.span(
                name="retrieval",
                input={"question": question, "top_k": top_k},
                metadata={"component": "vector_store"},
            )
        t0 = time.time()
        try:
            yield span
        finally:
            latency = round((time.time() - t0) * 1000, 2)
            if hasattr(span, "_metadata"):
                span._metadata["latency_ms"] = latency

    @contextmanager
    def llm_generation_span(
        self,
        trace,
        model: str,
        prompt: str,
        question: str,
        retrieved_context: str,
        prompt_version: str,
    ):
        """Context manager for the LLM generation span."""
        if self._stub_mode:
            gen = trace.generation(
                name="llm_generation",
                model=model,
                input={
                    "prompt_version": prompt_version,
                    "question": question,
                    "context_preview": retrieved_context[:300] + "...",
                    "full_prompt": prompt,
                },
                metadata={"prompt_version": prompt_version},
            )
        else:
            gen = trace.generation(
                name="llm_generation",
                model=model,
                input={
                    "prompt_version": prompt_version,
                    "question": question,
                    "context_preview": retrieved_context[:300] + "...",
                    "full_prompt": prompt,
                },
                metadata={"prompt_version": prompt_version},
            )
        t0 = time.time()
        try:
            yield gen
        finally:
            latency = round((time.time() - t0) * 1000, 2)
            if hasattr(gen, "_metadata"):
                gen._metadata["latency_ms"] = latency

    def finish_trace(
        self,
        trace,
        answer: str,
        latency_ms: float,
        n_chunks: int,
        error: Optional[str] = None,
    ):
        """Finalize and flush the trace."""
        output = {
            "answer": answer,
            "latency_ms": latency_ms,
            "n_chunks_retrieved": n_chunks,
        }
        if error:
            output["error"] = error

        trace.end(output=output)

        # Flush to ensure delivery
        if not self._stub_mode and self._lf_client:
            try:
                self._lf_client.flush()
            except Exception:
                pass

    def flush(self):
        """Explicit flush (useful at process end)."""
        if not self._stub_mode and self._lf_client:
            self._lf_client.flush()