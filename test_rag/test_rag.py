"""
Smoke tests for the RAG pipeline (no OpenAI calls required).
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


class TestPromptTemplates(unittest.TestCase):
    def test_all_versions_available(self):
        from logic.prompt_templates import PROMPT_REGISTRY
        self.assertIn("v1", PROMPT_REGISTRY)
        self.assertIn("v2", PROMPT_REGISTRY)
        self.assertIn("v3", PROMPT_REGISTRY)

    def test_prompt_format(self):
        from logic.prompt_templates import get_prompt
        prompt = get_prompt("v2")
        result = prompt.format(context="test context", question="test question")
        self.assertIn("test context", result)
        self.assertIn("test question", result)

    def test_invalid_version_raises(self):
        from logic.prompt_templates import get_prompt
        with self.assertRaises(ValueError):
            get_prompt("v99")


class TestBusinessEntities(unittest.TestCase):
    def test_rag_query_has_uuid(self):
        from business_entities.rag_entities import RAGQuery
        q1 = RAGQuery(question="hello")
        q2 = RAGQuery(question="hello")
        self.assertNotEqual(q1.query_id, q2.query_id)

    def test_rag_response_context_text(self):
        from business_entities.rag_entities import (
            RAGQuery, RAGResponse, RetrievedChunk, DocumentChunk
        )
        chunk = DocumentChunk(content="some content", source="test.pdf", chunk_index=0)
        rc = RetrievedChunk(chunk=chunk, score=0.9)
        query = RAGQuery(question="test?")
        resp = RAGResponse(
            query=query, answer="answer", retrieved_chunks=[rc],
            llm_model="gpt-3.5-turbo", prompt_version="v2",
            latency_ms=100.0,
        )
        self.assertIn("some content", resp.context_text)
        self.assertIn("test.pdf", resp.context_text)


class TestObservabilityStubMode(unittest.TestCase):
    def test_stub_trace_runs_without_langfuse(self):
        from config.settings import LangfuseConfig
        from common.observability import ObservabilityClient

        cfg = LangfuseConfig(secret_key="", public_key="", base_url="", enabled=False)
        client = ObservabilityClient(cfg)

        trace = client.start_trace("test", question="Is this working?")
        self.assertIsNotNone(trace)
        trace.end(output="test output")


class TestConfig(unittest.TestCase):
    def test_config_loads_defaults(self):
        from config.settings import get_config
        cfg = get_config()
        self.assertEqual(cfg.llm.model_name, "gpt-3.5-turbo")
        self.assertEqual(cfg.retrieval.top_k, 3)
        self.assertEqual(cfg.embedding.chunk_size, 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)