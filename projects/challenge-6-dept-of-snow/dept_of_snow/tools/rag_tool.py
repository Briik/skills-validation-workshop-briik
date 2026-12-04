"""The ADS policy retrieval tool: Vertex AI RAG Engine over docs_corpus/.

scripts/setup_rag_corpus.py creates the corpus and writes its name to .env as RAG_CORPUS.
"""

from google.adk.tools.retrieval.vertex_ai_rag_retrieval import VertexAiRagRetrieval

from ..config import RAG_CORPUS


def ads_policy_retrieval() -> VertexAiRagRetrieval:
    if not RAG_CORPUS:
        raise RuntimeError(
            "RAG_CORPUS is not set. Locally: run `uv run python scripts/setup_rag_corpus.py`. "
            "On Agent Runtime: deploy with ./scripts/deploy.sh, which writes dept_of_snow/.env "
            "(the only .env that `adk deploy` sends to the container)."
        )
    return VertexAiRagRetrieval(
        name="ads_policy_retrieval",
        description="Retrieve passages from the ADS plow dispatch SOP, road closure thresholds and public communications playbook.",
        # rag_resources, not rag_corpora: Vertex AI ignores the older rag_corpora field
        # without an error, and Gemini then answers with no retrieval at all.
        rag_resources=[{"rag_corpus": RAG_CORPUS}],
        similarity_top_k=5,  # the top 5 chunks, so a rule split across chunks still arrives whole
        vector_distance_threshold=0.5,
    )
