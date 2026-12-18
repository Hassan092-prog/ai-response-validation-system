"""Request and response bodies for the single-evaluation endpoints (validated by Pydantic)."""
from pydantic import BaseModel, Field


class EvaluationInput(BaseModel):
    """Body of POST /api/evaluate."""

    question: str = Field(..., description="The original question asked by the user")
    ai_response: str = Field(..., description="The AI generated response to evaluate")
    reference_answer: str | None = Field(None, description="Optional ground truth answer")
    source_document: str | None = Field(None, description="Optional source context")


class EvaluationResponse(BaseModel):
    """Reply to POST /api/evaluate. Poll GET /api/results/{id} for the result."""

    id: int
    message: str
    cached: bool = False  # True when the result was copied from an identical earlier input
