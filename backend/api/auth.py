"""Optional API-key check for the batch and benchmark endpoints.

This is separate from the web sign-in (backend/api/security.py). Scripts and CI can send
the key in the X-API-KEY header instead of signing in.
"""
import hmac
import os

from fastapi import HTTPException, Request

API_KEY_HEADER = "X-API-KEY"


def require_api_key(request: Request) -> bool:
    """FastAPI dependency comparing the X-API-KEY header with ARVS_API_KEY.

    If ARVS_API_KEY is unset or empty, every request passes (the web sign-in still
    applies). Otherwise the header must match, or the request gets 403.
    """
    expected = os.getenv("ARVS_API_KEY", "").strip()
    if not expected:
        return True

    provided = request.headers.get(API_KEY_HEADER)
    # compare_digest takes the same time however many characters match, so the key
    # can't be guessed one character at a time from response timings.
    if not provided or not hmac.compare_digest(provided.strip(), expected):
        raise HTTPException(
            status_code=403,
            detail="Invalid or missing API key. Please provide a valid 'X-API-KEY' header.",
        )
    return True
