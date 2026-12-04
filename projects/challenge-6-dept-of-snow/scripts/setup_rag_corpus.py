"""Create the ADS policy RAG corpus in Vertex AI RAG Engine and load docs_corpus/ into it.

    uv run python scripts/setup_rag_corpus.py                 # create (or reuse) the corpus, sync the docs
    uv run python scripts/setup_rag_corpus.py --query "..."   # just run a retrieval test
    uv run python scripts/setup_rag_corpus.py --delete        # cleanup: delete the corpus

Safe to re-run: it reuses the corpus with the same display name and replaces each
document with its current version. It prints the corpus resource name and writes it
to .env as RAG_CORPUS, which the agent's policy tool reads.

Uses the agentplatform client (the successor to the deprecated vertexai.rag module).
"""

import argparse
import os
import re
from pathlib import Path

import agentplatform
from agentplatform import types
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = PROJECT_DIR / "docs_corpus"
ENV_FILE = PROJECT_DIR / ".env"
load_dotenv(ENV_FILE)

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
# RAG Engine is regional (unlike the Gemini model, which runs at "global").
RAG_LOCATION = os.getenv("RAG_LOCATION", "us-central1")
DISPLAY_NAME = "ads-policy-corpus"

# Chunking from the design: 512-token chunks with a 100-token overlap, so a rule that
# straddles a chunk boundary still appears whole in at least one chunk.
CHUNKING = types.RagFileChunkingConfig(
    fixed_length_chunking=types.RagFileChunkingConfigFixedLengthChunking(chunk_size=512, chunk_overlap=100)
)

client = agentplatform.Client(project=PROJECT, location=RAG_LOCATION)


def find_corpus() -> types.RagCorpus | None:
    """The corpus with our display name, if it exists."""
    for corpus in client.rag.list_corpora().rag_corpora or []:
        if corpus.display_name == DISPLAY_NAME:
            return corpus
    return None


def ensure_serverless_mode() -> None:
    """Switch this project's RAG Engine (in RAG_LOCATION) to Serverless mode.

    New projects can't use the default Spanner mode in us-central1 ("restricted to only
    allowlisted projects"). Serverless mode is allowed, needs no provisioned instance and
    bills per use, which also suits a lab.
    """
    config = client.rag.get_config()
    if config.rag_managed_db_config and config.rag_managed_db_config.serverless is not None:
        return
    print(f"Switching RAG Engine in {RAG_LOCATION} to Serverless mode ...")
    client.rag.update_config(
        updated_config=types.RagEngineConfig(
            name=config.name,
            rag_managed_db_config=types.RagManagedDbConfig(serverless=types.RagManagedDbConfigServerless()),
        )
    )


def create_or_get_corpus() -> types.RagCorpus:
    ensure_serverless_mode()
    corpus = find_corpus()
    if corpus:
        print(f"Reusing corpus {corpus.name}")
        return corpus
    print(f"Creating corpus '{DISPLAY_NAME}' in {RAG_LOCATION} ...")
    corpus = client.rag.create_corpus(
        rag_corpus=types.RagCorpus(
            display_name=DISPLAY_NAME,
            description="Alaska Department of Snow (fictional) policies and procedures for storm response.",
        )
    )
    print(f"Created corpus {corpus.name}")
    return corpus


def sync_documents(corpus_name: str) -> None:
    """Upload every docs_corpus/*.md file, replacing any older copy with the same name."""
    existing = {f.display_name: f.name for f in client.rag.list_files(name=corpus_name).rag_files or []}
    for path in sorted(DOCS_DIR.glob("*.md")):
        if path.name in existing:
            client.rag.delete_file(name=existing[path.name])
        rag_file = client.rag.upload_file(
            corpus_name=corpus_name,
            path=str(path),
            display_name=path.name,
            upload_rag_file_config=types.UploadRagFileConfig(
                rag_file_transformation_config=types.RagFileTransformationConfig(rag_file_chunking_config=CHUNKING)
            ),
        )
        print(f"  uploaded {path.name} -> {rag_file.name}")


def retrieve(corpus_name: str, query: str, top_k: int = 3) -> None:
    """Print the top chunks for a query: the same call the agent's RAG tool makes."""
    response = client.rag.retrieve_contexts(
        vertex_rag_store={"rag_corpora": [corpus_name], "vector_distance_threshold": 0.5},
        query=types.RagQuery(text=query, similarity_top_k=top_k),
    )
    contexts = response.contexts.contexts if response.contexts else []
    print(f"\nQ: {query}  ({len(contexts)} chunks)")
    for c in contexts:
        snippet = re.sub(r"\s+", " ", c.text or "")[:220]
        # Serverless mode reports a relevance score; Spanner mode reports a vector distance.
        relevance = f"score {c.score:.3f}" if c.score is not None else f"distance {c.distance:.3f}"
        print(f"  [{c.source_display_name}  {relevance}] {snippet}")


def save_to_env(corpus_name: str) -> None:
    """Write RAG_CORPUS=<resource name> into .env (replacing an older value)."""
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if not line.startswith("RAG_CORPUS=")]
    lines.append(f"RAG_CORPUS={corpus_name}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    print(f"\nSaved RAG_CORPUS={corpus_name} to .env")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", help="run one retrieval test against the existing corpus")
    parser.add_argument("--delete", action="store_true", help="delete the corpus (cleanup)")
    args = parser.parse_args()

    if args.delete:
        corpus = find_corpus()
        if corpus:
            client.rag.delete_corpus(name=corpus.name)
            print(f"Deleted {corpus.name}")
        else:
            print("No corpus to delete.")
        return

    if args.query:
        corpus = find_corpus()
        if not corpus:
            raise SystemExit("No corpus yet: run this script without --query first.")
        retrieve(corpus.name, args.query)
        return

    corpus = create_or_get_corpus()
    sync_documents(corpus.name)
    save_to_env(corpus.name)

    # A quick check that each document is retrievable.
    for q in [
        "What are the mandatory closure triggers for wind and visibility?",
        "How many consecutive hours may a plow operator work?",
        "What fields must a 511 bulletin contain?",
    ]:
        retrieve(corpus.name, q)


if __name__ == "__main__":
    main()
