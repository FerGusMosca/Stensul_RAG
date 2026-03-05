# Stensul RAG – Senior MLOps Engineer Assessment

A minimal but production-minded RAG (Retrieval-Augmented Generation) system built with LangChain, MLflow, and Langfuse.

---

## Architecture Overview

### 1. Document Ingestion

Documents (`.txt`, `.md`, `.pdf`) are loaded from the `docs/` directory using LangChain's document loaders. Each document is split into overlapping chunks via `RecursiveCharacterTextSplitter` (default: 500 chars, 50 overlap). Chunks are embedded using OpenAI's `text-embedding-ada-002` and stored in an in-memory **FAISS** index. The index can optionally be persisted to disk for reuse.

```
docs/ → Loader → Splitter → Embeddings → FAISS index
```

### 2. Retrieval & Generation

The LangChain **LCEL** (LangChain Expression Language) chain composes retrieval and generation:

```
question → FAISS similarity_search(top_k) → context assembly → PromptTemplate → ChatOpenAI → answer
```

Three versioned prompt templates (`v1` basic, `v2` structured with source citation, `v3` chain-of-thought) are registered in `logic/prompt_templates.py`. Any version can be selected at runtime.

### 3. Experimentation (MLflow)

Two experiments are tracked by default, varying **prompt version**, **top_k**, and **temperature**:

| Run | Prompt | top_k | temperature |
|-----|--------|-------|-------------|
| EXP_1_baseline | v1 | 3 | 0.0 |
| EXP_2_improved | v2 | 5 | 0.3 |

**Logged per run:**
- **Parameters**: `prompt_version`, `model_name`, `top_k`, `temperature`, `chunk_size`, `chunk_overlap`, `trace_id`
- **Metrics**: `latency_ms`, `n_chunks_retrieved`, `top_chunk_score`, `avg_chunk_score`, `quality_score` (manual 1–5)
- **Artifacts**: JSON snapshot of question, answer, and retrieved chunk previews

### 4. Observability (Langfuse)

**One trace per question**, structured as:

```
Trace: rag_query
├── Span: retrieval        → {question, top_k} → {n_chunks, sources, top_score}
└── Generation: llm_generation → {prompt_version, full_prompt} → {answer}
    metadata: latency_ms, model, prompt_version
```

Each trace carries: `trace_id`, `session_id`, `question`, `answer`, `retrieved_context`, `latency_ms`.

If Langfuse credentials are not set, the system **automatically falls back to stub mode**, printing structured JSON logs to console — mirroring the exact same interface so no code changes are needed to switch modes.

---

## Project Structure

```
Stensul_RAG/
├── main.py                         # Entrypoint (demo / interactive / single-question)
├── requirements.txt
├── .env.example
├── docs/                           # Local corpus (JPM PDFs)
├── config/
│   └── settings.py                 # Typed config via dataclasses + env vars
├── business_entities/
│   └── rag_entities.py             # DocumentChunk, RAGQuery, RAGResponse, etc.
├── common/
│   ├── observability.py            # Langfuse client + stub fallback
│   └── logger.py
├── data_access_layer/
│   └── vector_store_dal.py         # Ingestion, chunking, FAISS store
├── logic/
│   ├── rag_pipeline.py             # LangChain LCEL pipeline
│   └── prompt_templates.py         # v1 / v2 / v3 versioned prompts
├── controllers/
│   ├── rag_controller.py           # Orchestrates ingest + pipeline + mlflow
│   └── mlflow_controller.py        # MLflow experiment tracking
└── tests/
    └── test_rag.py                 # Smoke tests (no API calls needed)
```

---

## Setup & Run

### 1. Clone and enter the project

```bash
git clone https://github.com/FerGusMosca/Stensul_RAG.git
cd Stensul_RAG
```

### 2. Create virtual environment

```bash
python -m venv .venv

# Activate
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
# Edit .env and fill in your OPENAI_API_KEY and Langfuse keys
```

### 5. Run the demo (2 MLflow experiments)

```bash
python main.py
```

### 6. Single question

```bash
python main.py --question "What macro themes does JPMorgan highlight?"
```

### 7. Interactive mode

```bash
python main.py --interactive
```

### 8. View MLflow UI

```bash
mlflow ui --host 0.0.0.0 --port 5000
# Open http://localhost:5000
```

### 9. Run tests (no API key needed)

```bash
python -m pytest tests/ -v
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | **required** | OpenAI API key |
| `OPENAI_BASE_URL` | None | Override for Azure or local LLMs |
| `LLM_MODEL` | `gpt-3.5-turbo` | Model name |
| `LLM_TEMPERATURE` | `0.0` | Generation temperature |
| `LLM_MAX_TOKENS` | `512` | Max output tokens |
| `EMBEDDING_MODEL` | `text-embedding-ada-002` | Embedding model |
| `CHUNK_SIZE` | `500` | Document chunk size |
| `CHUNK_OVERLAP` | `50` | Chunk overlap |
| `RETRIEVAL_TOP_K` | `3` | Chunks retrieved per query |
| `LANGFUSE_SECRET_KEY` | — | Langfuse secret key |
| `LANGFUSE_PUBLIC_KEY` | — | Langfuse public key |
| `LANGFUSE_BASE_URL` | `https://us.cloud.langfuse.com` | Langfuse host |
| `MLFLOW_TRACKING_URI` | `mlruns` | MLflow tracking URI |
| `MLFLOW_EXPERIMENT_NAME` | `stensul_rag` | MLflow experiment name |
| `DOCS_PATH` | `docs` | Directory of corpus documents |

---

## Part 3 – Production Thinking

### Quality & Metrics

**Detecting quality degradation over time:**
The most reliable signal is a continuous sample of human or LLM-judged quality scores on a held-out golden test set, tracked as a metric in MLflow over time. Complementary automated signals include retrieval precision (do the top-k chunks contain the answer?), answer length distribution drift (very short answers often indicate refusals or retrieval misses), and semantic similarity between answer and expected answer using an embedding-based scorer. Sudden changes in these metrics after a deployment — combined with Langfuse trace diffs — make root-causing straightforward.

**5 metrics to monitor in production:**

| Metric | Category | Why |
|---|---|---|
| `p95_latency_ms` | Reliability + Latency | Detects slow retrievals or LLM throttling |
| `error_rate` | Reliability | Pipeline exceptions, API timeouts |
| `tokens_per_query` | Cost | Spike = prompt blowup or context stuffing |
| `quality_score_avg` | Quality | Human/LLM-judged rolling average on test set |
| `retrieval_hit_rate` | Quality | % of queries where top-k contains relevant context |

---

### Incident Scenario – Token Cost Spike + Worse Answers

**Diagnosis approach:**

First, I would pull the Langfuse traces from before and after the release and diff the `full_prompt` field in the `llm_generation` span — a prompt template change is the most common cause of token blowup. Second, I would compare the MLflow run parameters for `top_k` and `chunk_size`: if either increased, context length (and thus tokens) would grow proportionally. Third, I would check if a different model was deployed — some model upgrades have higher per-token pricing. Fourth, I would review the retrieval scores; if average chunk score dropped, the retriever is pulling noisier, longer context, which degrades answer quality and inflates costs.

**Quick mitigation:** roll back the release via a feature flag or config change (no redeploy needed if config is environment-variable-driven). Revert `top_k` and `chunk_size` to previous values, and pin the prompt version explicitly.

**Preventative measures:**
1. Add a **pre-deployment prompt regression test** that asserts token count per query stays within a budget threshold across the golden test set.
2. Set a **Langfuse alert** on average `latency_ms` and `tokens_used` metrics with a 20% change threshold, triggering a Slack notification before the issue impacts all users.

---

## Dependencies

- `langchain`, `langchain-openai`, `langchain-community` – orchestration and LLM calls
- `faiss-cpu` – in-memory vector store
- `mlflow` – experiment tracking
- `langfuse` – observability and tracing
- `pypdf`, `unstructured` – document loading
- `python-dotenv` – environment variable management