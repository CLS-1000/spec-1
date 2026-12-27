"""POST /api/v1/signals/ingest, LLM_GATE path: a scored signal becomes an intel record.

routers/signals.py called generate_investigation(signal, parsed, opportunity),
but the signature is (opportunity, signal, parsed), so every signal that passed
the scoring gates was stored as PIPELINE_ERROR.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from spec1_api.routers import signals as mod
from spec1_core.investigation.verifier import _fallback_outcome
from spec1_core.schemas.models import Opportunity


def test_scored_signal_is_investigated_and_stored_as_intel() -> None:
    def fake_score(signal, parsed, run_id=""):
        return Opportunity(
            opportunity_id="opp-test-1",
            signal_id=signal.signal_id,
            score=0.8,
            priority="STANDARD",
            gate_results=dict.fromkeys(
                ("credibility", "volume", "velocity", "novelty"), True
            ),
            run_id=run_id,
        )

    store = MagicMock()
    record = {
        "signal_id": "sig-test-1",
        "source": "example-feed",
        "text": "The county board approved a new parks contract on Tuesday.",
        "url": "https://example.org/a",
        "published_at": "2026-11-20T10:00:00+00:00",
    }
    with (
        patch.object(mod, "score_signal", side_effect=fake_score),
        # No model call in tests: the rule-based outcome the verifier falls back to.
        patch.object(mod, "verify_investigation", return_value=_fallback_outcome()),
    ):
        mod._run_llm_pipeline(record, store, "run_t")

    (stored,), _ = store.append.call_args
    assert stored.get("classification") != "PIPELINE_ERROR", stored.get("error")
    assert stored["signal_id"] == "sig-test-1"
    assert stored["route"] == "LLM_GATE"
    assert stored["run_id"] == "run_t"
