"""Retrieval step of RAG: finds the knowledge-base passages closest to a question."""
import logging

from backend.kb import vector_store

logger = logging.getLogger(__name__)


def retrieve_context(question: str, top_k: int = 3) -> str:
    """Returns the `top_k` nearest chunks as one text block for the judges' prompts.

    Never raises: if the store is unavailable, empty or errors, it returns a short
    explanatory sentence instead, and that sentence becomes the judges' "context".
    There is no similarity cut-off, so the nearest chunks are used even if they are
    only loosely related to the question.
    """
    try:
        collection = vector_store.get_kb_collection("knowledge_base")
        if not collection:
            return "Knowledge base vector store is running in lightweight cloud mode. Please provide reference context or upload a source document."

        total_count = collection.count()
        if total_count == 0:
            return "No relevant context found in the knowledge base."

        model = vector_store.get_embedding_model()
        if not model:
            return "Knowledge base embedding model is not initialized."

        # Embed the question with the same model used for the stored chunks.
        query_embedding = model.encode(question).tolist()

        # Never ask for more results than the collection holds (Chroma errors otherwise).
        k = min(top_k, total_count)
        results = collection.query(query_embeddings=[query_embedding], n_results=k)

        # Results are nested one level per query; we sent a single query, hence [0].
        context_chunks = []
        if results and "documents" in results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                context_chunks.append(f"--- Document {i + 1} ---\n{doc}")

        if not context_chunks:
            return "No relevant context found in the knowledge base."

        return "\n\n".join(context_chunks)

    except Exception as e:
        logger.error(f"Failed to retrieve context from ChromaDB: {e}")
        return "Failed to retrieve context from the knowledge base due to an error."
