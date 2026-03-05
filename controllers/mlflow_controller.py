"""
MLflow Experiment Tracking Controller
--------------------------------------
Tracks RAG pipeline runs with:
  - Parameters: model, prompt version, retrieval config, temperature
  - Metrics: latency, manual quality scores, chunk counts
  - Artifacts: retrieved context snapshots
"""

import json
import os
import tempfile
from typing import Dict, List, Optional

import mlflow
import mlflow.pyfunc

from business_entities.rag_entities import RAGResponse

from common.logger import get_logger

from common.config.settings import MLflowConfig

logger = get_logger(__name__)


class MLflowController:
    """Manages MLflow experiment tracking for RAG runs."""

    def __init__(self, cfg: MLflowConfig):
        self._cfg = cfg
        mlflow.set_tracking_uri(cfg.tracking_uri)
        mlflow.set_experiment(cfg.experiment_name)
        logger.info(
            "MLflow initialized → experiment='%s' uri='%s'",
            cfg.experiment_name, cfg.tracking_uri,
        )

    def log_run(
        self,
        response: RAGResponse,
        quality_score: Optional[float] = None,
        run_name: Optional[str] = None,
        extra_params: Optional[Dict] = None,
        extra_metrics: Optional[Dict] = None,
    ) -> str:
        """
        Log a single RAG response as an MLflow run.

        Returns the MLflow run_id.
        """
        run_name = run_name or f"rag_{response.prompt_version}_{response.llm_model}"

        with mlflow.start_run(run_name=run_name) as run:
            # ── Parameters ─────────────────────────────────────────────
            params = {
                "prompt_version": response.prompt_version,
                "model_name": response.llm_model,
                "top_k": len(response.retrieved_chunks),
                "trace_id": response.trace_id,
            }
            if extra_params:
                params.update(extra_params)
            mlflow.log_params(params)

            # ── Metrics ────────────────────────────────────────────────
            metrics = {
                "latency_ms": response.latency_ms,
                "n_chunks_retrieved": len(response.retrieved_chunks),
            }
            if quality_score is not None:
                metrics["quality_score"] = quality_score
            if response.retrieved_chunks:
                metrics["top_chunk_score"] = response.retrieved_chunks[0].score
                metrics["avg_chunk_score"] = sum(
                    rc.score for rc in response.retrieved_chunks
                ) / len(response.retrieved_chunks)
            if extra_metrics:
                metrics.update(extra_metrics)
            mlflow.log_metrics(metrics)

            # ── Tags ───────────────────────────────────────────────────
            mlflow.set_tags({
                "question": response.query.question[:200],
                "has_error": str(response.error is not None),
            })

            # ── Artifact: context snapshot ─────────────────────────────
            artifact = {
                "question": response.query.question,
                "answer": response.answer,
                "retrieved_chunks": [
                    {
                        "source": rc.chunk.source,
                        "score": rc.score,
                        "content_preview": rc.chunk.content[:200],
                    }
                    for rc in response.retrieved_chunks
                ],
            }
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", delete=False
            ) as f:
                json.dump(artifact, f, indent=2)
                tmp_path = f.name

            mlflow.log_artifact(tmp_path, artifact_path="rag_traces")
            os.unlink(tmp_path)

            run_id = run.info.run_id
            logger.info(
                "MLflow run logged → run_id=%s name='%s' latency=%.1fms score=%s",
                run_id, run_name, response.latency_ms, quality_score,
            )
            return run_id

    def log_experiment_batch(
        self,
        responses: List[RAGResponse],
        scores: Optional[List[float]] = None,
        experiment_label: str = "batch",
    ) -> List[str]:
        """Log multiple runs for comparison."""
        run_ids = []
        scores = scores or [None] * len(responses)
        for i, (resp, score) in enumerate(zip(responses, scores)):
            run_name = f"{experiment_label}_run_{i+1}_{resp.prompt_version}"
            rid = self.log_run(resp, quality_score=score, run_name=run_name)
            run_ids.append(rid)
        return run_ids