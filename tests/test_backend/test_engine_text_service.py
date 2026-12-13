"""The text chat (REST) runs on the same conversation engine as the voice worker.

The six scripted flows (AGENT-001..006) live in ``eval_cases/engine_workflow_evals.py`` so the
offline load test can reuse them; each runs here as its own test.
"""

from __future__ import annotations

import pytest

from eval_cases.engine_workflow_evals import CASE_DEFINITIONS, Harness, execute_case
from src.backend.services.session_service import SessionService


@pytest.mark.parametrize("definition", CASE_DEFINITIONS, ids=lambda d: f"{d.case_id}-{d.slug}")
async def test_scripted_workflow(definition) -> None:  # type: ignore[no-untyped-def]
    result = await execute_case(definition)
    assert result["status"] == "passed", result["error"]


async def test_state_survives_between_requests_and_reset_starts_over() -> None:
    h = Harness()
    await h.say("Đặt xe từ Hồ Gươm đến Times City")
    session = SessionService.sessions[h.session_id]
    assert session["agent_state"]["engine"]["snapshot"]["pickup"]["raw"] == "Hồ Gươm"
    h.service.reset_conversation(h.session_id)
    assert SessionService.sessions[h.session_id]["agent_state"] is None


async def test_a_yes_with_an_extra_request_does_not_book_over_rest_either() -> None:
    h = Harness()
    await h.until_confirm()
    turn = await h.say("Tôi xác nhận đặt xe, nhưng hãy đón tôi cách đó 2km")
    assert turn["booking"] is None and not h.bookings.created
