"""The scoring model shared by the single-evaluation and batch pipelines.

Each judge returns a score from 1 to 5. The final score scales each one to its weight
and adds them up, so with the default weights the maximum is 100:

    final_score = sum((score_d / 5) * weight_d)   for d in the four dimensions

The verdict then applies hard "veto" rules on top of the weighted score, so a strong
dimension can't hide a fatal one (for example a fluent but fabricated answer).
"""
from backend.core.config_weights import get_global_weights

PASS = "Pass"
NEEDS_IMPROVEMENT = "Needs Improvement"
FAIL = "Fail"

PASS_THRESHOLD = 80        # final_score at or above this (and no veto) is a Pass
FAIL_THRESHOLD = 50        # final_score below this is a Fail
HALLUCINATION_VETO = 2     # hallucination score at or below this is always a Fail (5 = no hallucination)
ACCURACY_VETO = 1          # accuracy score at or below this is always a Fail


def compute_final_score(relevance: float, accuracy: float, completeness: float, hallucination: float) -> float:
    """Weighted score out of 100 (with the default weights), rounded to one decimal place."""
    weights = get_global_weights()
    total = (
        (relevance / 5.0) * weights.get("relevance", 20)
        + (accuracy / 5.0) * weights.get("accuracy", 40)
        + (completeness / 5.0) * weights.get("completeness", 20)
        + (hallucination / 5.0) * weights.get("hallucination", 20)
    )
    return round(total, 1)


def decide_verdict(final_score: float, accuracy: float, hallucination: float) -> str:
    """Pass / Needs Improvement / Fail, with the veto rules checked first."""
    if final_score < FAIL_THRESHOLD or hallucination <= HALLUCINATION_VETO or accuracy <= ACCURACY_VETO:
        return FAIL
    if final_score < PASS_THRESHOLD:
        return NEEDS_IMPROVEMENT
    return PASS
