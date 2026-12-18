"""Loads the demo knowledge base from two public Hugging Face datasets (used by scripts/setup_kb.py).

- SQuAD v1.1: reading-comprehension questions over Wikipedia paragraphs.
- TruthfulQA: questions built around common misconceptions, with a "best answer".

Requires the `datasets` package, which is not in requirements.txt or the Docker image:
`pip install datasets` before running scripts/setup_kb.py.

Each function returns (ids, documents, metadatas), three parallel lists ready for
`collection.add`.
"""
from datasets import load_dataset

from backend.kb.chunking import chunk_text


def process_squad(limit: int = 50) -> tuple[list[str], list[str], list[dict]]:
    """First `limit` SQuAD training items, as "Question / Answer / Context" texts.

    Several questions share one paragraph, so the same paragraph is stored once per
    question (the first 100 items come from 21 paragraphs).
    """
    print("Loading SQuAD dataset...")
    dataset = load_dataset("squad", split=f"train[:{limit}]")

    docs, metadatas, ids = [], [], []
    for item in dataset:
        context = item["context"]
        question = item["question"]
        answer = item["answers"]["text"][0] if item["answers"]["text"] else ""

        for j, chunk in enumerate(chunk_text(context)):
            ids.append(f"squad_{item['id']}_chunk_{j}")
            docs.append(f"Question: {question}\nAnswer: {answer}\nContext: {chunk}")
            metadatas.append({"dataset": "squad", "question": question, "chunk_id": j})

    return ids, docs, metadatas


def process_truthfulqa(limit: int = 50) -> tuple[list[str], list[str], list[dict]]:
    """First `limit` TruthfulQA validation items, as "Question / Answer" texts (not chunked)."""
    print("Loading TruthfulQA dataset...")
    dataset = load_dataset("truthful_qa", "generation", split=f"validation[:{limit}]")

    docs, metadatas, ids = [], [], []
    for i, item in enumerate(dataset):
        question = item["question"]
        ids.append(f"truthfulqa_{i}")
        docs.append(f"Question: {question}\nAnswer: {item['best_answer']}")
        metadatas.append({"dataset": "truthful_qa", "question": question})

    return ids, docs, metadatas
