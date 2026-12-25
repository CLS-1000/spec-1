# @domain:   intelligence
# @module:   intelligence_ranking
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core/config/calibration.py

"""One order for "most worth reading first".

``confidence`` says how sure the check is of its label, not how much a story
matters, so an item that surely belongs in ARCHIVE scores high. Anything that
picks the top records has to put the label first and confidence second.
"""

from __future__ import annotations

from typing import Any, Mapping

from spec1_core.config.calibration import CLASSIFICATION_WEIGHTS
from spec1_labels import OUTCOME_ARCHIVE


def classification_of(record: Mapping[str, Any]) -> str:
    return str(record.get("outcome_classification") or record.get("classification") or "")


def is_archived(record: Mapping[str, Any]) -> bool:
    return classification_of(record) == OUTCOME_ARCHIVE


def reading_order(record: Mapping[str, Any], default: float = 0.0) -> tuple[float, float]:
    """Sort key, highest first: the label's weight, then confidence.

    Records from other modules carry no label. They get the middle weight and
    fall back to ``reach_score`` or ``score``, then ``default``.
    """
    value: Any = default
    for key in ("confidence", "outcome_confidence", "reach_score", "score"):
        if record.get(key) is not None:
            value = record[key]
            break
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        confidence = default
    return CLASSIFICATION_WEIGHTS.get(classification_of(record), 0.5), confidence
