import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class LLMConfig:
    model_name: str = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
    temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.0"))
    max_tokens: int = int(os.getenv("LLM_MAX_TOKENS", "512"))
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: Optional[str] = os.getenv("OPENAI_BASE_URL", None)


@dataclass
class EmbeddingConfig:
    model_name: str = os.getenv("EMBEDDING_MODEL", "text-embedding-ada-002")
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "50"))


@dataclass
class RetrievalConfig:
    top_k: int = int(os.getenv("RETRIEVAL_TOP_K", "3"))
    score_threshold: float = float(os.getenv("RETRIEVAL_SCORE_THRESHOLD", "0.0"))


@dataclass
class LangfuseConfig:
    secret_key: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    public_key: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    base_url: str = os.getenv("LANGFUSE_BASE_URL", "https://us.cloud.langfuse.com")
    enabled: bool = bool(os.getenv("LANGFUSE_SECRET_KEY", ""))


@dataclass
class MLflowConfig:
    tracking_uri: str = os.getenv("MLFLOW_TRACKING_URI", "mlruns")
    experiment_name: str = os.getenv("MLFLOW_EXPERIMENT_NAME", "stensul_rag")


@dataclass
class AppConfig:
    docs_path: str = os.getenv("DOCS_PATH", "docs")
    llm: LLMConfig = field(default_factory=LLMConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    langfuse: LangfuseConfig = field(default_factory=LangfuseConfig)
    mlflow: MLflowConfig = field(default_factory=MLflowConfig)


def get_config() -> AppConfig:
    return AppConfig()