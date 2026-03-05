"""
main.py – Stensul RAG Entrypoint
---------------------------------
Demonstrates:
  1. Document ingestion
  2. Two MLflow experiment runs (different prompt + config)
  3. Langfuse traces per question
  4. CLI-style interactive Q&A

Usage:
    python main.py                     # run demo experiments
    python main.py --interactive       # interactive Q&A mode
    python main.py --question "..."    # single question
"""

import argparse
import os
import sys

from dotenv import load_dotenv

from common.config.settings import get_config

load_dotenv()


from controllers.rag_controller import RAGController
from common.logger import get_logger

logger = get_logger("main")

# ── Test questions with manual quality scores (1–5 scale) ──────────────────
TEST_QUESTIONS = [
    {
        "question": "What are the key macro themes discussed in the JPMorgan weekly outlook?",
        "score": None,  # to be filled after review
    },
    {
        "question": "What credit calls did JPMorgan make for November 2025?",
        "score": None,
    },
    {
        "question": "What does the daily financial market monitor say about equity markets?",
        "score": None,
    },
]


def run_experiment(cfg, prompt_version: str, top_k: int, temperature: float,
                   run_label: str):
    """Run a full experiment with given parameters."""
    logger.info(
        "=== EXPERIMENT: %s | prompt=%s top_k=%d temp=%.1f ===",
        run_label, prompt_version, top_k, temperature,
    )

    # Override config for this run
    cfg.retrieval.top_k = top_k
    cfg.llm.temperature = temperature

    controller = RAGController(cfg)
    n_chunks = controller.ingest()
    logger.info("Indexed %d chunks.", n_chunks)
    controller.build_pipeline(prompt_version=prompt_version)

    responses = []
    for item in TEST_QUESTIONS:
        logger.info("Q: %s", item["question"])
        resp = controller.ask(
            question=item["question"],
            track_mlflow=True,
            quality_score=item["score"],
        )
        logger.info("A: %s\n", resp.answer[:300])
        responses.append(resp)

    controller.flush_observability()
    return responses


def run_demo():
    """Run two MLflow experiments with different configurations."""
    logger.info("Starting Stensul RAG Demo – 2 MLflow experiment runs")

    # ── Experiment Run 1: v1 prompt, top_k=3, temp=0.0 ────────────────────
    cfg1 = get_config()
    run_experiment(cfg1, prompt_version="v1", top_k=3,
                   temperature=0.0, run_label="EXP_1_baseline")

    # ── Experiment Run 2: v2 prompt, top_k=5, temp=0.3 ────────────────────
    cfg2 = get_config()
    run_experiment(cfg2, prompt_version="v2", top_k=5,
                   temperature=0.3, run_label="EXP_2_improved")

    logger.info("Demo complete. Check MLflow UI: mlflow ui --host 0.0.0.0")
    logger.info("Check Langfuse UI: https://us.cloud.langfuse.com")


def run_single(question: str):
    """Answer a single question."""
    cfg = get_config()
    controller = RAGController(cfg)
    controller.ingest()
    controller.build_pipeline()

    resp = controller.ask(question=question)
    print(f"\nQuestion: {resp.query.question}")
    print(f"Answer:   {resp.answer}")
    print(f"Sources:  {[rc.chunk.source for rc in resp.retrieved_chunks]}")
    print(f"Latency:  {resp.latency_ms:.1f}ms")
    print(f"Trace ID: {resp.trace_id}")
    controller.flush_observability()


def run_interactive():
    """Simple interactive Q&A loop."""
    cfg = get_config()
    controller = RAGController(cfg)
    controller.ingest()
    controller.build_pipeline()

    print("\nStensul RAG – Interactive Mode (type 'exit' to quit)\n")
    while True:
        try:
            question = input("Question: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question or question.lower() in ("exit", "quit"):
            break
        resp = controller.ask(question=question, track_mlflow=False)
        print(f"\nAnswer: {resp.answer}")
        print(f"Sources: {list({rc.chunk.source for rc in resp.retrieved_chunks})}")
        print(f"Latency: {resp.latency_ms:.1f}ms | Trace: {resp.trace_id}\n")

    controller.flush_observability()
    print("Goodbye!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stensul RAG")
    parser.add_argument("--interactive", action="store_true",
                        help="Run interactive Q&A mode")
    parser.add_argument("--question", type=str, default=None,
                        help="Answer a single question")
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY environment variable is not set.")
        sys.exit(1)

    if args.interactive:
        run_interactive()
    elif args.question:
        run_single(args.question)
    else:
        run_demo()