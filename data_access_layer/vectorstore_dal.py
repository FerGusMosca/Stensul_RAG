"""
Data Access Layer – Document Ingestion & Vector Store
PDFs read with pdfplumber (handles encrypted/protected JPM reports)
"""

import logging
from pathlib import Path
from typing import List, Tuple

import pdfplumber
from langchain.schema import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import TextLoader, UnstructuredMarkdownLoader
from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings

from business_entities.rag_entities import DocumentChunk, RetrievedChunk
from common.config.settings import EmbeddingConfig, RetrievalConfig

#from config.settings import EmbeddingConfig, RetrievalConfig

logger = logging.getLogger(__name__)


def _load_pdf_with_pdfplumber(file_path: str) -> List[Document]:
    docs = []
    with pdfplumber.open(file_path) as pdf:
        for i, page in enumerate(pdf.pages):
            text = (page.extract_text() or "").strip()
            if text:
                docs.append(Document(
                    page_content=text,
                    metadata={"source": Path(file_path).name, "page": i + 1},
                ))
    return docs


class DocumentIngestionDAL:
    def __init__(self, cfg: EmbeddingConfig):
        self._cfg = cfg
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=cfg.chunk_size,
            chunk_overlap=cfg.chunk_overlap,
            separators=["\n\n", "\n", ".", " ", ""],
        )

    def load_documents(self, docs_path: str) -> List[Document]:
        path = Path(docs_path)
        if not path.exists():
            raise FileNotFoundError(f"Docs path not found: {docs_path}")

        documents: List[Document] = []
        for file in sorted(path.iterdir()):
            suffix = file.suffix.lower()
            try:
                if suffix == ".pdf":
                    docs = _load_pdf_with_pdfplumber(str(file))
                elif suffix == ".txt":
                    loader = TextLoader(str(file), encoding="utf-8")
                    docs = loader.load()
                    for doc in docs:
                        doc.metadata["source"] = file.name
                elif suffix == ".md":
                    loader = UnstructuredMarkdownLoader(str(file))
                    docs = loader.load()
                    for doc in docs:
                        doc.metadata["source"] = file.name
                else:
                    continue

                if docs:
                    documents.extend(docs)
                    logger.info("Loaded %s → %d sections", file.name, len(docs))
                else:
                    logger.warning("No text extracted from %s", file.name)
            except Exception as exc:
                logger.warning("Could not load %s: %s", file.name, exc)

        logger.info("Total documents loaded: %d", len(documents))
        return documents

    def chunk_documents(self, documents: List[Document]) -> List[Document]:
        chunks = self._splitter.split_documents(documents)
        logger.info("Total chunks after splitting: %d", len(chunks))
        return chunks

    def to_business_entities(self, chunks: List[Document]) -> List[DocumentChunk]:
        return [
            DocumentChunk(
                content=chunk.page_content,
                source=chunk.metadata.get("source", "unknown"),
                chunk_index=i,
                metadata=chunk.metadata,
            )
            for i, chunk in enumerate(chunks)
        ]


class VectorStoreDAL:
    def __init__(self, cfg: EmbeddingConfig, retrieval_cfg: RetrievalConfig,
                 openai_api_key: str):
        self._cfg = cfg
        self._retrieval_cfg = retrieval_cfg
        self._embeddings = OpenAIEmbeddings(
            model=cfg.model_name,
            openai_api_key=openai_api_key,
        )
        self._store: FAISS = None

    def build_from_chunks(self, chunks: List[Document]) -> None:
        if not chunks:
            raise ValueError("No chunks to index. Check that docs/ has readable files.")
        logger.info("Building FAISS index from %d chunks...", len(chunks))
        self._store = FAISS.from_documents(chunks, self._embeddings)
        logger.info("FAISS index built successfully.")

    def save_local(self, path: str) -> None:
        if self._store:
            self._store.save_local(path)

    def load_local(self, path: str) -> None:
        self._store = FAISS.load_local(
            path, self._embeddings, allow_dangerous_deserialization=True
        )

    def similarity_search(self, query: str, top_k: int = None) -> List[Tuple[Document, float]]:
        if self._store is None:
            raise RuntimeError("Vector store not initialized.")
        k = top_k or self._retrieval_cfg.top_k
        return self._store.similarity_search_with_score(query, k=k)

    def to_retrieved_chunks(self, results: List[Tuple[Document, float]]) -> List[RetrievedChunk]:
        retrieved = []
        for doc, score in results:
            chunk = DocumentChunk(
                content=doc.page_content,
                source=doc.metadata.get("source", "unknown"),
                chunk_index=doc.metadata.get("chunk_index", 0),
                metadata=doc.metadata,
            )
            retrieved.append(RetrievedChunk(chunk=chunk, score=float(score)))
        return retrieved