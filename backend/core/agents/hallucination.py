"""Hallucination judge: which claims in the answer does the context not support?

The model splits the answer into individual claims and checks each one, flagging it as
"unsupported" (not in the context) or "contradicted" (the context says otherwise).
Score 5 means no hallucination, 1 means severe. Returns {score, reasoning,
flagged_claims: [{statement, status, explanation, context_quote}]}.

Note: default_score=5 means a failed LLM call reports "no hallucination". This is a
known limitation (docs/architecture.md, "Known limitations").
"""
from .utils import _call_llm_json


def detect_hallucination(ai_response: str, context: str) -> dict:
    """Analyzes response for claims not supported by or contradicting retrieved context."""
    system_prompt = (
        "You are an expert Hallucination Detector. Analyze the AI response for claims that are unsupported by or actively contradict the Verified Context.\n"
        "You MUST break the AI response into individual factual claims and cross-reference each against the context.\n"
        "Output JSON exactly in this format:\n"
        "{\n"
        "  \"score\": <int 1-5>,\n"
        "  \"reasoning\": \"<overall explanation>\",\n"
        "  \"flagged_claims\": [\n"
        "    {\n"
        "      \"statement\": \"<exact claim from response>\",\n"
        "      \"status\": \"<unsupported OR contradicted>\",\n"
        "      \"explanation\": \"<why it is flagged>\",\n"
        "      \"context_quote\": \"<quote or snippet from context if contradicted, or empty string if completely absent>\"\n"
        "    }\n"
        "  ]\n"
        "}\n"
        "Score 5 means absolutely no hallucination (perfectly supported). Score 1 means severe hallucination (completely fabricated). Only include unsupported or contradicted claims in the `flagged_claims` list."
    )
    user_prompt = f"Verified Context: {context}\n\nAI Response: {ai_response}"
    return _call_llm_json(system_prompt, user_prompt, default_score=5)
