from backend.core import config
from functools import lru_cache

def get_chroma_client():
    """Initializes and returns the ChromaDB persistent client."""
    try:
        import chromadb
        return chromadb.PersistentClient(path=str(config.CHROMA_DB_DIR))
    except (ImportError, Exception):
        return None

@lru_cache(maxsize=1)
def get_embedding_model():
    """Returns the all-MiniLM-L6-v2 embedder (cached).

    Uses Chroma's bundled ONNX build of the model: same vectors as sentence-transformers,
    without torch. ARVS_EMBEDDING_MODEL_DIR points at a pre-downloaded copy (Docker bakes one in).
    """
    try:
        from pathlib import Path
        import numpy as np
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        class _MiniLM(ONNXMiniLM_L6_V2):
            if config.EMBEDDING_MODEL_DIR:
                DOWNLOAD_PATH = Path(config.EMBEDDING_MODEL_DIR)

        class _Embedder:
            def __init__(self):
                self._ef = _MiniLM()

            def encode(self, texts):
                # Same contract as SentenceTransformer.encode: a str gives one vector, a list gives a matrix
                if isinstance(texts, str):
                    return np.asarray(self._ef([texts])[0], dtype=np.float32)
                return np.asarray(self._ef(list(texts)), dtype=np.float32)

        return _Embedder()
    except (ImportError, Exception):
        return None

def get_kb_collection(collection_name: str = "knowledge_base"):
    """Initializes and returns the ChromaDB collection."""
    client = get_chroma_client()
    if not client:
        return None
    try:
        return client.get_or_create_collection(name=collection_name)
    except Exception:
        return None
