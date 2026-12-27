"""Create a Pinecone document index and ingest the prepared knowledge base."""

import json
import time
from collections import Counter

from rag import (
    BASE_DIR, DEMO_KIND, EMBEDDING_MODEL, INDEX_NAME, NAMESPACE,
    OFFICIAL_KINDS, get_client,
)

KB_PATH = BASE_DIR / "data" / "restaurant_kb.json"
BATCH_SIZE = 50


def prepare_documents(path=KB_PATH):
    """Transform local JSON records into Pinecone Documents API records."""
    with path.open("r", encoding="utf-8") as file:
        knowledge = json.load(file)

    if knowledge.get("data_kind") != "rag_documents":
        raise ValueError("Expected restaurant RAG knowledge base.")

    records = knowledge["documents"]
    if not records or len(records) != knowledge["document_count"]:
        raise ValueError("Document count is missing or incorrect.")
    if len({record["id"] for record in records}) != len(records):
        raise ValueError("Duplicate knowledge base IDs.")

    documents = []
    for record in records:
        kind = record["data_kind"]

        if kind == DEMO_KIND:
          continue
        elif kind in OFFICIAL_KINDS:
            scope = "official"
        else:
            raise ValueError(f"Unrecognized data kind: {kind}")

        document = {
            "_id": record["id"],
            "title": record["title"],
            "chunk_text": record["chunk_text"],
            "data_kind": kind,
            "source": record["source"],
            "scope": scope,
        }

        # Include optional metadata if present. Never upload null fields.
        for key in ("item_id", "category", "price_pkr",
                    "description_source_url"):
            if record.get(key) is not None:
                document[key] = record[key]

        if not document["chunk_text"].strip():
            raise ValueError(f"Empty text: {record['id']}")
        documents.append(document)

    return documents


def ensure_index(pc):
    """Create the document index if absent; never delete an existing index."""
    from pinecone import SchemaBuilder

    if not pc.indexes.exists(name=INDEX_NAME):
        print(f"[INDEX] Creating {INDEX_NAME}...")
        schema = (
            SchemaBuilder()
            .add_string_field(
                name="chunk_text",
                embed={"model": EMBEDDING_MODEL, "metric": "cosine"},
            )
            .build()
        )
        pc.indexes.create(name=INDEX_NAME, schema=schema)
    else:
        print(f"[INDEX] Using existing index {INDEX_NAME}.")
        print("Existing index must be a document index with embedded chunk_text.")

    deadline = time.monotonic() + 180
    while not pc.indexes.describe(name=INDEX_NAME).status.ready:
        if time.monotonic() > deadline:
            raise TimeoutError("Index not ready. Check Pinecone console.")
        time.sleep(2)

    return pc.index(name=INDEX_NAME)


def main():
    documents = prepare_documents()
    counts = Counter(doc["scope"] for doc in documents)
    print(f"[DATA] Loaded {len(documents)} documents.")
    print(f"[DATA] Official/limitations: {counts['official']}")
    print(f"[DATA] Simulated policies: {counts['demo']}")
    print(f"[INDEX] {INDEX_NAME} | Namespace: {NAMESPACE}")

    pc = get_client()
    index = ensure_index(pc)

    uploaded = 0
    for offset in range(0, len(documents), BATCH_SIZE):
        batch = documents[offset:offset + BATCH_SIZE]
        response = index.documents.upsert(
            namespace=NAMESPACE,
            documents=batch,
        )
        count = response.upserted_count
        if count != len(batch):
            raise RuntimeError(
                f"Expected {len(batch)} upserts; server reported {count}."
            )
        uploaded += count
        print(f"[UPLOAD] {uploaded}/{len(documents)} accepted.")

    print(f"Knowledge base upload accepted: {uploaded} documents.")
    print("Allow about a minute for indexing, then run python rag.py.")
    print("Re-running uses the same IDs; existing records are replaced.")


if __name__ == "__main__":
    main()
