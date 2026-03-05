"""
Prompt Templates
----------------
Versioned prompt templates for the RAG pipeline.
Each template takes {context} and {question} placeholders.
"""

from langchain.prompts import PromptTemplate

# ------------------------------------------------------------------
# v1 – Basic, minimal
# ------------------------------------------------------------------
RAG_PROMPT_V1 = PromptTemplate(
    input_variables=["context", "question"],
    template="""Use the following context to answer the question.
If you cannot find the answer in the context, say "I don't have enough information to answer that."

Context:
{context}

Question: {question}

Answer:""",
)

# ------------------------------------------------------------------
# v2 – Structured, emphasises sources, more precise instruction
# ------------------------------------------------------------------
RAG_PROMPT_V2 = PromptTemplate(
    input_variables=["context", "question"],
    template="""You are a helpful financial research assistant. Answer the question below
using ONLY the provided context. Be concise and cite the source document when possible.
If the context does not contain enough information, state that clearly.

--- BEGIN CONTEXT ---
{context}
--- END CONTEXT ---

Question: {question}

Answer (cite sources where relevant):""",
)

# ------------------------------------------------------------------
# v3 – Step-by-step reasoning (chain-of-thought style)
# ------------------------------------------------------------------
RAG_PROMPT_V3 = PromptTemplate(
    input_variables=["context", "question"],
    template="""You are an expert financial analyst. Given the context below, reason step-by-step
to answer the question. Only use information present in the context.

Context:
{context}

Question: {question}

Let's think step by step:""",
)

PROMPT_REGISTRY = {
    "v1": RAG_PROMPT_V1,
    "v2": RAG_PROMPT_V2,
    "v3": RAG_PROMPT_V3,
}


def get_prompt(version: str = "v2") -> PromptTemplate:
    if version not in PROMPT_REGISTRY:
        raise ValueError(f"Unknown prompt version '{version}'. "
                         f"Available: {list(PROMPT_REGISTRY.keys())}")
    return PROMPT_REGISTRY[version]