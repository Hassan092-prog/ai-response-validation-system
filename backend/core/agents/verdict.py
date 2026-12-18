"""Verdict step: combines the four judge results into the final evaluation object.

The number and the Pass/Fail decision are computed in Python (backend/core/scoring.py),
so they are reproducible from the four sub-scores. The LLM is only asked to write the
human-readable summary.
"""
from backend.core.scoring import compute_final_score, decide_verdict

from .utils import _call_llm_json, logger

SUMMARY_SYSTEM_PROMPT = (
    "You are the Lead Verdict Judge for an AI Evaluation system. "
    "You will be provided with the raw reasoning notes from four sub-agents (Relevance, Accuracy, Completeness, Hallucination). "
    "Your job is to read their notes and synthesize a clear, executive summary of the AI's overall performance. "
    "Output JSON exactly in this format:\n"
    "{\n"
    "  \"major_issues\": [\"Issue 1\", \"Issue 2\"],\n"
    "  \"consolidated_reasoning\": \"<A 2-3 sentence executive summary explaining why it passed or failed based on the sub-agent notes>\"\n"
    "}"
)


def generate_verdict(
    question: str,
    ai_response: str,
    relevance_res: dict,
    accuracy_res: dict,
    completeness_res: dict,
    hallucination_res: dict,
) -> dict:
    """Returns {final_score, verdict, major_issues, consolidated_reasoning, breakdown}.

    A missing score counts as 0. If anything here raises, the result is a Fail with
    final_score 0 and an "error" key.
    """
    try:
        r_score = relevance_res.get("score", 0)
        a_score = accuracy_res.get("score", 0)
        c_score = completeness_res.get("score", 0)
        h_score = hallucination_res.get("score", 0)

        final_score = compute_final_score(r_score, a_score, c_score, h_score)
        verdict = decide_verdict(final_score, accuracy=a_score, hallucination=h_score)

        # One more LLM call, only for the written summary (the score is already decided).
        user_prompt = f"""
Question: {question}
AI Response: {ai_response}

[Sub-Agent Notes]
Relevance (Score {r_score}/5): {relevance_res.get('reasoning', '')}
Accuracy (Score {a_score}/5): {accuracy_res.get('reasoning', '')}
Completeness (Score {c_score}/5): {completeness_res.get('reasoning', '')}
Hallucination Penalty (Score {h_score}/5): {hallucination_res.get('reasoning', '')}
"""
        llm_summary = _call_llm_json(SUMMARY_SYSTEM_PROMPT, user_prompt)

        # The UI shows one reasoning text per judge, so fold the accuracy judge's quoted
        # evidence and the completeness judge's missing aspects into those texts (Markdown).
        a_reasoning = accuracy_res.get("reasoning", "")
        supporting_evidence = accuracy_res.get("supporting_evidence", "")
        if supporting_evidence:
            a_reasoning += f"\n\n**Supporting Evidence:**\n> {supporting_evidence}"

        c_reasoning = completeness_res.get("reasoning", "")
        missing = completeness_res.get("missing_aspects", [])
        if missing:
            c_reasoning += "\n\n**Missing Aspects:**\n- " + "\n- ".join(missing)

        return {
            "final_score": final_score,
            "verdict": verdict,
            "major_issues": llm_summary.get("major_issues", []),
            "consolidated_reasoning": llm_summary.get("consolidated_reasoning", "Evaluation complete."),
            "breakdown": {
                "relevance": {"score": r_score, "reasoning": relevance_res.get("reasoning", "")},
                "accuracy": {"score": a_score, "reasoning": a_reasoning},
                "completeness": {"score": c_score, "reasoning": c_reasoning},
                "hallucination": {
                    "score": h_score,
                    "reasoning": hallucination_res.get("reasoning", ""),
                    "flagged_claims": hallucination_res.get("flagged_claims", []),
                },
            },
        }
    except Exception as e:
        logger.error(f"Error computing verdict agent: {e}")
        return {"final_score": 0, "verdict": "Fail", "error": "Failed to compute verdict."}
