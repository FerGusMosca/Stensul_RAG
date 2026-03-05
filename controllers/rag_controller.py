"""
RAG Controller
--------------
Orchestrates document ingestion, vector store building,
pipeline execution, and MLflow tracking.
"""

import os
from typing import List, Optional

from business_entities.rag_entities import RAGQuery, RAGResponse
from common.config.settings import AppConfig
from common.logger import get_logger

#from config.settings import AppConfig

from common.util.telemetry.obvserbability import ObservabilityClient
from controllers.mlflow_controller import MLflowController
from data_access_layer.vectorstore_dal import DocumentIngestionDAL, VectorStoreDAL
#from data_access_layer.vector_store_dal import DocumentIngestionDAL, VectorStoreDAL
from logic.rag_pipeline import RAGPipeline

logger = get_logger(__name__)


class RAGController:
    """
    Top-level controller.

    Responsibilities
    ----------------
    - Ingest and index documents (once per session)
    - Run RAG queries
    - Log results to MLflow
    """

    def __init__(self, cfg: AppConfig):
        self._cfg = cfg

        self._obs = ObservabilityClient(cfg.langfuse)
        self._mlflow = MLflowController(cfg.mlflow)

        self._ingestion_dal = DocumentIngestionDAL(cfg.embedding)
        self._vs_dal = VectorStoreDAL(
            cfg.embedding, cfg.retrieval, cfg.llm.openai_api_key
        )

        self._pipeline: Optional[RAGPipeline] = None
        self._is_ready = False

    # ------------------------------------------------------------------

    def ingest(self, docs_path: Optional[str] = None) -> int:
        """Load, chunk, embed and index documents. Returns chunk count."""
        path = docs_path or self._cfg.docs_path
        logger.info("Starting document ingestion from: %s", path)

        documents = self._ingestion_dal.load_documents(path)
        chunks = self._ingestion_dal.chunk_documents(documents)
        self._vs_dal.build_from_chunks(chunks)
        self._is_ready = True

        logger.info("Ingestion complete: %d chunks indexed.", len(chunks))
        return len(chunks)

    def build_pipeline(self, prompt_version: str = "v2") -> None:
        """Instantiate the RAG pipeline with a given prompt version."""
        if not self._is_ready:
            raise RuntimeError("Call ingest() before building the pipeline.")
        self._pipeline = RAGPipeline(
            cfg=self._cfg,
            vector_store_dal=self._vs_dal,
            observability=self._obs,
            prompt_version=prompt_version,
        )
        logger.info("RAG pipeline built with prompt version '%s'.", prompt_version)

    def ask(
        self,
        question: str,
        session_id: Optional[str] = None,
        track_mlflow: bool = True,
        quality_score: Optional[float] = None,
    ) -> RAGResponse:
        """Ask a question through the RAG pipeline."""
        if not self._pipeline:
            raise RuntimeError("Call build_pipeline() before asking questions.")

        query = RAGQuery(question=question, session_id=session_id)
        response = self._pipeline.run(query)

        if track_mlflow:
            self._mlflow.log_run(
                response,
                quality_score=quality_score,
                extra_params={
                    "temperature": self._cfg.llm.temperature,
                    "chunk_size": self._cfg.embedding.chunk_size,
                    "chunk_overlap": self._cfg.embedding.chunk_overlap,
                    "retrieval_top_k": self._cfg.retrieval.top_k,
                },
            )

        return response

    def flush_observability(self):
        """Flush any pending Langfuse events."""
        self._obs.flush()