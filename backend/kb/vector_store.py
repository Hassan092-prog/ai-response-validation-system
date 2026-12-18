"""Access to the ChromaDB vector store and the embedding model.

ChromaDB and its model are optional at runtime: every function here returns None
instead of raising when they are missing or broken, and callers report the knowledge
base as unavailable (HTTP 503) rather than crashing the app.

Vectors: all-MiniLM-L6-v2, 384 dimensions, normalised to length 1. The collection uses
Chroma's default L2 distance; for unit vectors, squared L2 = 2 - 2 * cosine, so the
nearest-neighbour ranking is the same as with cosine similarity.
"""
from functools import lru_cache

from backend.core import config


def get_chroma_client():
    """Returns a persistent Chroma client stored in config.CHROMA_DB_DIR, or None."""
    try:
        import chromadb
        return chromadb.PersistentClient(path=str(config.CHROMA_DB_DIR))
    except Exception:  # includes ImportError when chromadb isn't installed
        return None


@lru_cache(maxsize=1)
def get_embedding_model():
    """Returns the all-MiniLM-L6-v2 embedder, loaded once per process, or None.

    Uses Chroma's ONNX build of the model, which gives the same vectors as the
    sentence-transformers version without needing PyTorch. ARVS_EMBEDDING_MODEL_DIR
    points at a pre-downloaded copy (the Docker image bakes one in, so nothing is
    downloaded at runtime). The model truncates input to 256 tokens.
    """
    try:
        from pathlib import Path

        import numpy as np
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        class _MiniLM(ONNXMiniLM_L6_V2):
            # Load the model from our folder instead of Chroma's download cache.
            if config.EMBEDDING_MODEL_DIR:
                DOWNLOAD_PATH = Path(config.EMBEDDING_MODEL_DIR)

        class _Embedder:
            """Wraps the ONNX function with the SentenceTransformer-style `encode` API."""

            def __init__(self):
                self._ef = _MiniLM()

            def encode(self, texts):
                # A single string gives one vector; a list gives one row per item.
                # (The ONNX function always expects a list; passing a bare string would
                # embed each character separately.)
                if isinstance(texts, str):
                    return np.asarray(self._ef([texts])[0], dtype=np.float32)
                return np.asarray(self._ef(list(texts)), dtype=np.float32)

        return _Embedder()
    except Exception:
        return None


def get_kb_collection(collection_name: str = "knowledge_base"):
    """Returns the named collection, creating it if needed, or None if Chroma is unavailable."""
    client = get_chroma_client()
    if not client:
        return None
    try:
        return client.get_or_create_collection(name=collection_name)
    except Exception:
        return None
