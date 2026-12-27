"""Read-only Pinecone knowledge retrieval for DineTonight AI."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "dinetonight-kb")
NAMESPACE = os.getenv("PINECONE_NAMESPACE", "restaurant-knowledge")
EMBEDDING_MODEL = "multilingual-e5-large"

Scope = Literal["official", "demo"]
OFFICIAL_KINDS = {
    "official_menu_snapshot",
    "official_public_fact",
    "collection_limitation",
}
DEMO_KIND = "simulated_assignment_rule"


def get_client():
    from pinecone import Pinecone

    key = os.getenv("PINECONE_API_KEY")
    if not key:
        raise ValueError("PINECONE_API_KEY is missing in .env")
    return Pinecone(api_key=key)


@lru_cache(maxsize=1)
def get_index():
    """Connect once to the document index and reuse its client."""
    return get_client().index(name=INDEX_NAME)


def search_knowledge_base(query: str, scope: Scope = "official") -> dict:
    """Find restaurant information in the knowledge base.

    Args:
        query: Standalone factual question, without customer private details.
        scope: Use official for published menu, contact, hours and real-world
            facts; use demo for fictional student assignment operating rules.
    """
    query = query.strip()
    if not query:
        return {"status": "invalid_query", "results": []}
    if scope not in ("official", "demo"):
        return {"status": "invalid_scope", "results": []}

    print(f"[RAG] Searching {scope} knowledge base...", flush=True)

    try:
        response = get_index().documents.search(
            namespace=NAMESPACE,
            top_k=5,
            score_by=[
                {"type": "embed", "fields": ["chunk_text"], "query": query}
            ],
            filter={"scope": {"$eq": scope}},
            include_fields=["title", "chunk_text", "data_kind", "source",
                            "scope"],
        )

        allowed = OFFICIAL_KINDS if scope == "official" else {DEMO_KIND}
        results = []
        for match in response.matches:
            # Defense in depth: also check returned metadata.
            if match.scope != scope or match.data_kind not in allowed:
                continue
            results.append({
                "id": match._id,
                "title": match.title,
                "text": match.chunk_text,
                "data_kind": match.data_kind,
                "source": match.source,
                "score": round(float(match._score), 4),
            })

        print(f"[RAG] Retrieved {len(results)} records.", flush=True)
        return {
            "status": "ok" if results else "not_found",
            "scope": scope,
            "results": results,
            "note": (
                "Official source snapshot, not live availability. "
                "Use only directly relevant evidence."
                if scope == "official" else
                "SIMULATED ASSIGNMENT RULES ONLY. Not restaurant policy."
            ),
        }
    except Exception as exc:
        # Keep secret keys and backend error details out of model responses.
        print(f"[RAG ERROR] {type(exc).__name__}")
        return {
            "status": "retrieval_error",
            "scope": scope,
            "results": [],
            "message": (
                "Knowledge base unavailable. Do not invent information. "
                "Check Pinecone API key, index schema, name and namespace."
            ),
        }


if __name__ == "__main__":
    import json

    print("DineTonight RAG test. Type exit to quit.")
    while True:
        question = input("\nQuestion: ").strip()
        if question.lower() == "exit":
            break
        if not question:
            continue
        scope = input("Scope (official/demo) [official]: ").strip() or "official"
        print(json.dumps(search_knowledge_base(question, scope), indent=2,
                         ensure_ascii=False))
