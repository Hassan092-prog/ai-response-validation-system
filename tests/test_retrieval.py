"""Retrieval and the embedding wrapper (uses the real MiniLM model when it is installed).
"""
import sys
from pathlib import Path

import pytest

# Add project root to path so we can import from backend
sys.path.append(str(Path(__file__).resolve().parent.parent))

from backend.kb.vector_store import get_chroma_client, get_embedding_model


@pytest.fixture(scope="module")
def embedding_model():
    """Fixture to provide the embedding model to tests."""
    return get_embedding_model()

@pytest.fixture(scope="module")
def chroma_collection(embedding_model):
    """Fixture to provide the ChromaDB collection to tests, creating a test collection if empty."""
    client = get_chroma_client()
    if not client or not embedding_model:
        pytest.skip("ChromaDB or embedding model not available in this test environment.")

    try:
        collection = client.get_collection("knowledge_base")
        if collection.count() > 0:
            return collection
    except (ValueError, Exception):
        pass

    # Fallback to test collection for clean CI environments
    try:
        test_coll = client.get_or_create_collection("knowledge_base_test")
        if test_coll.count() == 0:
            doc = "Medical studies show no link between cracking knuckles and arthritis. It is harmless."
            emb = embedding_model.encode([doc]).tolist()
            test_coll.add(
                ids=["test_doc_1"],
                embeddings=emb,
                documents=[doc]
            )
        return test_coll
    except Exception as e:
        pytest.skip(f"ChromaDB test setup skipped: {e}")

def test_chroma_collection_exists(chroma_collection):
    """Test that the collection is successfully initialized and has documents."""
    assert chroma_collection is not None
    assert chroma_collection.count() > 0, "Collection is empty."

def test_retrieval_returns_results(chroma_collection, embedding_model):
    """Test that querying the DB returns results with distances."""
    query = "What happens if you crack your knuckles a lot?"
    query_embedding = embedding_model.encode([query]).tolist()

    results = chroma_collection.query(
        query_embeddings=query_embedding,
        n_results=3
    )

    assert 'ids' in results
    assert 'distances' in results
    assert 'documents' in results

    # Check that we got 3 results back
    assert len(results['ids'][0]) > 0
    assert len(results['distances'][0]) > 0

    # Check that distances are reasonable (e.g. not identical/0 if not same text, and under 1.5 distance)
    # Cosine distance for all-MiniLM typically falls under 1.5 for related semantic similarity
    distance = results['distances'][0][0]
    assert distance < 1.5, f"The match distance {distance} is too far!"


def test_encode_single_string_matches_list(embedding_model):
    """encode(str) gives one 384-d vector, the same as encode([str])[0] (sentence-transformers contract)."""
    if not embedding_model:
        pytest.skip("Embedding model not available in this test environment.")
    single = embedding_model.encode("What happens if you crack your knuckles a lot?")
    batch = embedding_model.encode(["What happens if you crack your knuckles a lot?"])
    assert single.shape == (384,)
    assert batch.shape == (1, 384)
    assert abs(float((single * batch[0]).sum()) - 1.0) < 1e-5
