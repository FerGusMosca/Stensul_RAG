"""
RAG Pipeline Logic
------------------
LangChain-based pipeline:
  1. Retrieve relevant chunks from vector store
  2. Format prompt with context + question
  3. Call LLM
  4. Return structured RAGResponse
"""

import time
import uuid
from typing import Optional

from langchain_openai import ChatOpenAI
from langchain.schema.runnable import RunnablePassthrough
from langchain.schema.output_parser import StrOutputParser

from business_entities.rag_entities import RAGQuery, RAGResponse, RetrievedChunk
from common.config.settings import AppConfig
from common.logger import get_logger
from common.util.telemetry.obvserbability import ObservabilityClient
from data_access_layer.vectorstore_dal import VectorStoreDAL
from prompts.prompts_templates import get_prompt

logger = get_logger(__name__)


class RAGPipeline:
    """
    LangChain-based RAG pipeline.

    Flow
    ----
    question → retrieval (FAISS) → prompt assembly → LLM → answer
    """

    def __init__(
        self,
        cfg: AppConfig,
        vector_store_dal: VectorStoreDAL,
        observability: ObservabilityClient,
        prompt_version: str = "v2",
    ):
        self._cfg = cfg
        self._vs_dal = vector_store_dal
        self._obs = observability
        self._prompt_version = prompt_version

        self._llm = ChatOpenAI(
            model=cfg.llm.model_name,
            temperature=cfg.llm.temperature,
            max_tokens=cfg.llm.max_tokens,
            openai_api_key=cfg.llm.openai_api_key,
            **({"base_url": cfg.llm.openai_base_url} if cfg.llm.openai_base_url else {}),
        )

        self._prompt = get_prompt(prompt_version)
        self._output_parser = StrOutputParser()

        # Build LangChain LCEL chain
        self._chain = (
            {"context": RunnablePassthrough(), "question": RunnablePassthrough()}
            | self._prompt
            | self._llm
            | self._output_parser
        )

    def run(self, query: RAGQuery) -> RAGResponse:
        """Execute the full RAG pipeline for a single question."""
        t_start = time.time()
        trace_id = str(uuid.uuid4())

        trace = self._obs.start_trace(
            name="rag_query",
            trace_id=trace_id,
            question=query.question,
            session_id=query.session_id,
            metadata={
                "prompt_version": self._prompt_version,
                "model": self._cfg.llm.model_name,
                "top_k": self._cfg.retrieval.top_k,
            },
        )

        retrieved_chunks = []
        answer = ""
        error = None

        try:
            # ── 1. Retrieval ──────────────────────────────────────────────
            with self._obs.retrieval_span(
                trace, query.question, self._cfg.retrieval.top_k
            ) as ret_span:
                raw_results = self._vs_dal.similarity_search(
                    query.question, top_k=self._cfg.retrieval.top_k
                )
                retrieved_chunks: list[RetrievedChunk] = self._vs_dal.to_retrieved_chunks(raw_results)
                ret_span.end(
                    output={
                        "n_chunks": len(retrieved_chunks),
                        "sources": list({rc.chunk.source for rc in retrieved_chunks}),
                        "top_score": retrieved_chunks[0].score if retrieved_chunks else None,
                    }
                )
                logger.info(
                    "Retrieved %d chunks for question: '%s'",
                    len(retrieved_chunks), query.question[:80],
                )

            # ── 2. Build context ──────────────────────────────────────────
            context = "\n\n---\n\n".join(
                f"[Source: {rc.chunk.source}]\n{rc.chunk.content}"
                for rc in retrieved_chunks
            )

            # ── 3. Build prompt ───────────────────────────────────────────
            prompt_text = self._prompt.format(
                context=context, question=query.question
            )

            # ── 4. LLM generation ─────────────────────────────────────────
            with self._obs.llm_generation_span(
                trace,
                model=self._cfg.llm.model_name,
                prompt=prompt_text,
                question=query.question,
                retrieved_context=context,
                prompt_version=self._prompt_version,
            ) as gen_span:
                # Use LCEL chain
                answer = self._chain.invoke(
                    {"context": context, "question": query.question}
                )
                gen_span.end(output=answer)
                logger.info("LLM answer generated (%d chars)", len(answer))

        except Exception as exc:
            error = str(exc)
            logger.error("RAG pipeline error: %s", exc, exc_info=True)
            answer = f"Error generating answer: {exc}"

        latency_ms = round((time.time() - t_start) * 1000, 2)

        self._obs.finish_trace(
            trace,
            answer=answer,
            latency_ms=latency_ms,
            n_chunks=len(retrieved_chunks),
            error=error,
        )

        return RAGResponse(
            query=query,
            answer=answer,
            retrieved_chunks=retrieved_chunks,
            llm_model=self._cfg.llm.model_name,
            prompt_version=self._prompt_version,
            latency_ms=latency_ms,
            trace_id=trace_id,
            error=error,
        )