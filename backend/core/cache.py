"""Exact-match result cache: identical inputs reuse an earlier result instead of calling the LLM.

The key is a SHA-256 of the four normalised inputs, stored in the indexed
`evaluations.input_hash` column. Besides saving LLM calls, this makes repeat scores
consistent, because the judges are not fully deterministic.

Known limitation: the key covers only the inputs, not the model, prompts or weights, so
cached results don't change when those do.
"""
import hashlib

from sqlalchemy.orm import Session

from backend.api import models


def normalize_text(text: str | None) -> str:
    """Lowercases, trims and collapses runs of whitespace, so "Paris  " and "paris" match.
    None and "" both become ""."""
    if not text:
        return ""
    return " ".join(str(text).lower().strip().split())


def compute_input_hash(
    question: str,
    ai_response: str,
    reference_answer: str | None = None,
    source_document: str | None = None,
) -> str:
    """SHA-256 (64 hex characters) of the four normalised inputs."""
    norm_q = normalize_text(question)
    norm_a = normalize_text(ai_response)
    norm_ref = normalize_text(reference_answer)
    norm_src = normalize_text(source_document)

    # Join with the ASCII unit separator (\x1f), which never appears in normal text.
    # Plain concatenation would make ("ab", "c") and ("a", "bc") hash the same.
    canonical_payload = f"{norm_q}\x1f{norm_a}\x1f{norm_ref}\x1f{norm_src}"
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


def lookup_cache(
    db: Session,
    input_hash: str,
    exclude_id: int | None = None,
) -> models.EvaluationRecord | None:
    """Returns the newest completed evaluation with this hash and a stored result, or None.

    `exclude_id` stops a batch row (whose hash is set when it is created) from
    matching itself.
    """
    query = db.query(models.EvaluationRecord).filter(
        models.EvaluationRecord.input_hash == input_hash,
        models.EvaluationRecord.status == "completed",
        models.EvaluationRecord.final_score.isnot(None),
        models.EvaluationRecord.result_json.isnot(None),
    )
    if exclude_id is not None:
        query = query.filter(models.EvaluationRecord.id != exclude_id)
    return query.order_by(
        models.EvaluationRecord.created_at.desc(),
        models.EvaluationRecord.id.desc(),
    ).first()


def clone_cached_record(
    cached: models.EvaluationRecord,
    batch_id: str | None = None,
) -> models.EvaluationRecord:
    """Builds a NEW row (not yet added to the session) that copies a cached result.

    A new row, rather than returning the old one, keeps a history entry for every
    request; `is_cached=True` marks it as a replay. All score columns are copied so the
    analytics stay consistent.
    """
    input_hash = cached.input_hash or compute_input_hash(
        cached.question, cached.ai_response, cached.reference_answer, cached.source_document
    )
    return models.EvaluationRecord(
        question=cached.question,
        ai_response=cached.ai_response,
        reference_answer=cached.reference_answer,
        source_document=cached.source_document,
        status="completed",
        input_hash=input_hash,
        is_cached=True,
        result_json=cached.result_json,
        final_score=cached.final_score,
        score_relevance=cached.score_relevance,
        score_accuracy=cached.score_accuracy,
        score_completeness=cached.score_completeness,
        score_hallucination=cached.score_hallucination,
        batch_id=batch_id,
    )
