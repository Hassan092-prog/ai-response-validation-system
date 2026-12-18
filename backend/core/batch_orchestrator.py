"""Batch pipeline: evaluates one CSV row with a single combined ("master") prompt.

The single-evaluation pipeline (orchestrator.py) makes five LLM calls per answer: four
judges plus a summary. For CSV batches that would use up a free-tier rate limit quickly,
so here one prompt asks for all four dimensions and the summary at once. The scoring and
verdict rules are the same (backend/core/scoring.py), but the prompt is different, so a
batch row and a single evaluation of the same input can score differently.
"""
from backend.core.agents.utils import _call_llm_json, logger
from backend.core.scoring import compute_final_score, decide_verdict
from backend.kb.retrieve import retrieve_context

MASTER_SYSTEM_PROMPT = (
    "You are a Master AI Evaluation Judge. You must evaluate the AI response across 4 dimensions: "
    "Relevance, Accuracy, Completeness, and Hallucination. "
    "You must output ONLY valid JSON matching this exact structure:\n"
    "{\n"
    "  \"relevance\": {\"score\": <1-5>, \"reasoning\": \"<str>\"},\n"
    "  \"accuracy\": {\"score\": <1-5>, \"reasoning\": \"<str>\", \"supporting_evidence\": \"<str>\"},\n"
    "  \"completeness\": {\"score\": <1-5>, \"reasoning\": \"<str>\", \"addressed_aspects\": [\"<str>\"], \"missing_aspects\": [\"<str>\"]},\n"
    "  \"hallucination\": {\"score\": <1-5>, \"reasoning\": \"<str>\", \"flagged_claims\": [{\"statement\": \"<str>\", \"status\": \"unsupported|contradicted\", \"explanation\": \"<str>\", \"context_quote\": \"<str>\"}]},\n"
    "  \"major_issues\": [\"<str>\"],\n"
    "  \"consolidated_reasoning\": \"<2-3 sentence executive summary>\"\n"
    "}\n"
)


def evaluate_batch_row(
    record_id: int,
    question: str,
    ai_response: str,
    reference_answer: str | None = None,
    source_document: str | None = None,
) -> dict:
    """Evaluates one row and returns the same result shape as the single pipeline.

    Grounding: the reference answer if given, else the source document, else the top
    knowledge-base passages (which are also returned as `rag_context` for the UI).
    """
    logger.info(f"Batch Orchestrator evaluating row {record_id}...")

    context = ""
    rag_context = None
    if source_document:
        context += f"\nUser Provided Source: {source_document}"
    elif not reference_answer:
        rag_context = retrieve_context(question)
        context += f"\nRetrieved Knowledge Base Context:\n{rag_context}"

    user_prompt = f"Question: {question}\n\nAI Response: {ai_response}\n\nReference/Context: {reference_answer or context}"

    try:
        res = _call_llm_json(MASTER_SYSTEM_PROMPT, user_prompt)

        r_score = res.get("relevance", {}).get("score", 0)
        a_score = res.get("accuracy", {}).get("score", 0)
        c_score = res.get("completeness", {}).get("score", 0)
        h_score = res.get("hallucination", {}).get("score", 0)

        final_score = compute_final_score(r_score, a_score, c_score, h_score)
        final_res = {
            "final_score": final_score,
            "verdict": decide_verdict(final_score, accuracy=a_score, hallucination=h_score),
            "major_issues": res.get("major_issues", []),
            "consolidated_reasoning": res.get("consolidated_reasoning", ""),
            "breakdown": res,  # the full per-dimension JSON from the LLM
        }
        if rag_context:
            final_res["rag_context"] = rag_context
        return final_res
    except Exception as e:
        logger.error(f"Batch evaluation failed for record {record_id}: {e}")
        return {"final_score": 0, "verdict": "Fail", "error": str(e)}
