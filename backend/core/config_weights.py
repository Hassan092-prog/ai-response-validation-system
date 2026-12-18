"""Scoring weights for the four judges, stored as a small JSON file.

The weights are read on every verdict, so a change through `POST /api/config/weights`
takes effect immediately without a restart. Docker sets ARVS_WEIGHTS_FILE to a path on
the data volume so the file survives image rebuilds.
"""
import json
import os

WEIGHTS_FILE = os.getenv("ARVS_WEIGHTS_FILE", os.path.join(os.path.dirname(__file__), "weights.json"))

# Used when the file is missing or unreadable. Accuracy counts double; the total is 100.
DEFAULT_WEIGHTS = {"accuracy": 40, "relevance": 20, "completeness": 20, "hallucination": 20}


def get_global_weights() -> dict:
    """Returns the current weights, falling back to DEFAULT_WEIGHTS if the file can't be read."""
    if os.path.exists(WEIGHTS_FILE):
        try:
            with open(WEIGHTS_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return dict(DEFAULT_WEIGHTS)


def set_global_weights(weights: dict) -> None:
    """Overwrites the weights file. The values are stored as given (no validation)."""
    with open(WEIGHTS_FILE, "w") as f:
        json.dump(weights, f)
