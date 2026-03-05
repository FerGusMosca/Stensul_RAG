"""
Flask Web UI for Stensul RAG
Run with: python app.py
"""

import os
import sys
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv

from common.config.settings import get_config

load_dotenv()

# Add parent to path if running from templates/static folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


from controllers.rag_controller import RAGController
from common.logger import get_logger

logger = get_logger("app")
app = Flask(__name__, template_folder="templates", static_folder="static")

# ── Singleton controller ──────────────────────────────────────────────────
_controller: RAGController = None


def get_controller():
    global _controller
    if _controller is None:
        cfg = get_config()
        _controller = RAGController(cfg)
        _controller.ingest()
        _controller.build_pipeline(prompt_version=os.getenv("PROMPT_VERSION", "v2"))
    return _controller


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/ask", methods=["POST"])
def ask():
    data = request.get_json()
    question = (data or {}).get("question", "").strip()
    if not question:
        return jsonify({"error": "Question is required"}), 400
    try:
        ctrl = get_controller()
        resp = ctrl.ask(question=question, track_mlflow=False)
        return jsonify({
            "answer": resp.answer,
            "sources": list({rc.chunk.source for rc in resp.retrieved_chunks}),
            "chunks": [
                {"source": rc.chunk.source, "score": round(rc.score, 4),
                 "preview": rc.chunk.content[:200]}
                for rc in resp.retrieved_chunks
            ],
            "latency_ms": resp.latency_ms,
            "trace_id": resp.trace_id,
            "prompt_version": resp.prompt_version,
        })
    except Exception as e:
        logger.error("Error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "docs_path": os.getenv("DOCS_PATH", "docs")})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5001)