"""The one function every judge uses to talk to the LLM: `_call_llm_json`.

It adds retries with exponential backoff and an optional fallback provider on top of the
provider classes in backend/core/providers/.

Known limitation: when every attempt fails, it returns a dict of default scores instead
of raising, so the caller saves a normal-looking result (see the interview-prep notes and
docs/architecture.md, "Known limitations").
"""
import os
import time
from typing import Any

from dotenv import load_dotenv

from backend.core.config import logger
from backend.core.providers import get_active_provider, get_provider

load_dotenv()

# The Groq client is created once here, at module level, so tests can patch
# `backend.core.agents.utils.client`. `_call_llm_json` copies it onto the Groq
# provider on every call so the patched client is the one actually used.
groq_provider = get_provider("groq")
client = groq_provider.client


def _call_llm_json(
    system_prompt: str,
    user_prompt: str,
    default_score: int = 0,
    retries: int = 3,
    provider_override: str | None = None,
) -> dict[str, Any]:
    """Calls the active provider and returns its parsed JSON reply.

    Args:
        system_prompt: the judge's instructions and required JSON shape.
        user_prompt: the question, answer and context to judge.
        default_score: score placed in the fallback dict if every attempt fails.
        retries: attempts on the primary provider, waiting 1 s, 2 s, ... between them.
        provider_override: use this provider instead of LLM_PROVIDER.

    Returns:
        The provider's JSON as a dict. If all attempts (and the LLM_FALLBACK_PROVIDER, if
        set) fail, a dict with `default_score` at the top level and under each dimension
        key (so both the single and batch pipelines can read it), plus
        major_issues = ["API Connection Error"].
    """
    active_provider = get_active_provider(provider_override)

    if active_provider.provider_name == "groq":
        active_provider._client = client  # see the module-level comment above

    last_error: Exception | None = None

    for attempt in range(retries):
        try:
            return active_provider.complete_json(system_prompt, user_prompt)
        except Exception as e:  # network errors, rate limits and unparseable JSON are all retried
            last_error = e
            logger.error(
                f"[{active_provider.provider_name.upper()}] LLM Call Failed "
                f"(Attempt {attempt + 1}/{retries}): {e}"
            )
            if attempt < retries - 1:
                sleep_time = 2 ** attempt  # exponential backoff: 1 s, 2 s, 4 s, ...
                logger.info(f"Retrying in {sleep_time} seconds...")
                time.sleep(sleep_time)

    # Primary provider exhausted: try the fallback provider once, if one is configured.
    fallback_name = os.getenv("LLM_FALLBACK_PROVIDER")
    if fallback_name and fallback_name.lower().strip() != active_provider.provider_name:
        fallback_provider = get_provider(fallback_name)
        logger.warning(
            f"Primary provider '{active_provider.provider_name}' exhausted {retries} retries. "
            f"Attempting failover to '{fallback_provider.provider_name}'..."
        )
        try:
            return fallback_provider.complete_json(system_prompt, user_prompt)
        except Exception as fb_err:
            logger.error(f"Fallback provider '{fallback_provider.provider_name}' also failed: {fb_err}")
            last_error = fb_err

    error_msg = f"Evaluation failed after {retries} attempts: {last_error!s}"
    return {
        "score": default_score,
        "reasoning": error_msg,
        "relevance": {"score": default_score, "reasoning": error_msg},
        "accuracy": {"score": default_score, "reasoning": error_msg, "supporting_evidence": ""},
        "completeness": {"score": default_score, "reasoning": error_msg, "addressed_aspects": [], "missing_aspects": []},
        "hallucination": {"score": default_score, "reasoning": error_msg, "flagged_claims": []},
        "major_issues": ["API Connection Error"],
        "consolidated_reasoning": error_msg,
    }
