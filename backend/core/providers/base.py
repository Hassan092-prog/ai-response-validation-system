"""The provider interface every LLM backend implements, plus the shared JSON parser.

Adding a provider means subclassing BaseLLMProvider and registering it in
providers/__init__.py (the Strategy pattern: callers only ever use `complete_json`).
"""
import json
import re
from abc import ABC, abstractmethod
from typing import Any


def extract_json(raw_text: str) -> dict[str, Any]:
    """Parses the JSON object out of an LLM reply.

    Handles:
    - Pure JSON strings: '{"score": 5}'
    - Markdown code fences: '```json\n{"score": 5}\n```'
    - Chatty text around the object, common with small local models:
      'Certainly! Here is the JSON:\n{"score": 5}\nDone.'

    It checks that the JSON is valid, not that it has the expected keys or value ranges.
    Raises ValueError for an empty reply and json.JSONDecodeError if no object is found.
    """
    if not raw_text:
        raise ValueError("LLM returned empty or null text.")

    text = raw_text.strip()

    # 1. Strip markdown fences if wrapping the entire string
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"\s*```$", "", text, flags=re.MULTILINE).strip()

    # 2. Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 3. Locate outermost curly braces {...} to extract embedded JSON object
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        candidate = text[first_brace : last_brace + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 4. Fallback: raise JSONDecodeError with preview of received text
    raise json.JSONDecodeError(
        f"Failed to extract valid JSON from LLM response: {text[:150]}...",
        doc=raw_text,
        pos=0,
    )


class BaseLLMProvider(ABC):
    """An LLM backend that can answer a system + user prompt with a JSON object."""

    @abstractmethod
    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Sends one chat request in JSON mode and returns the parsed object.

        Raises on any failure; retries and fallback are handled by the caller
        (backend/core/agents/utils.py).
        """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Lowercase identifier: 'groq', 'ollama' or 'openai'."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """The judge model in use, e.g. 'openai/gpt-oss-120b' or 'gpt-4o-mini'."""
