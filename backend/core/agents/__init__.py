"""The four judges and the verdict step.

Each judge is one LLM prompt with its own 1-5 rubric and JSON output format.
backend/core/orchestrator.py runs the four in parallel and passes their results to
generate_verdict.
"""
from .accuracy import evaluate_accuracy
from .completeness import evaluate_completeness
from .hallucination import detect_hallucination
from .relevance import evaluate_relevance
from .verdict import generate_verdict
