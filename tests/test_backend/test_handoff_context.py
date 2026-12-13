"""What an operator is shown of the conversation: latest snapshot and a redacted transcript."""

from __future__ import annotations

from src.backend.services.handoff_context import MASKED_PLACE, MAX_TRANSCRIPT_ENTRIES, safe_snapshot, safe_transcript
from src.backend.services.handoff_privacy import sanitize_handoff_payload
from src.core.engine.domain import HandoffReason

SAFE = frozenset({"local_gazetteer"})


def place(provider: str, name: str = "Số 1 Đinh Tiên Hoàng") -> dict[str, object]:
    return {
        "place_id": f"{provider}:1",
        "display_name": name,
        "address": f"{name}, Hà Nội",
        "provider": provider,
        "city": "Hà Nội",
        "lat": 21.0285,
        "lng": 105.8542,
    }


def snapshot(**overrides: object) -> dict[str, object]:
    return {"session_id": "ses_1", "revision": 7, **overrides}


def test_a_real_geocoder_address_is_masked_with_its_coordinates_but_a_gazetteer_one_is_shown():
    shown = safe_snapshot(
        snapshot(
            pickup={"selected": place("local_gazetteer", "Hồ Hoàn Kiếm"), "confirmed": True},
            dropoff={"selected": place("goong"), "candidates": [place("goong"), place("local_gazetteer")]},
        ),
        SAFE,
    )

    assert shown is not None
    assert shown["pickup"]["selected"]["display_name"] == "Hồ Hoàn Kiếm"
    assert shown["pickup"]["selected"]["lat"] == 21.0285
    masked = shown["dropoff"]["selected"]
    assert (masked["display_name"], masked["address"], masked["lat"], masked["lng"]) == (MASKED_PLACE, "", None, None)
    assert shown["dropoff"]["candidates"][0]["display_name"] == MASKED_PLACE
    assert shown["dropoff"]["candidates"][1]["display_name"] == "Số 1 Đinh Tiên Hoàng"


def test_what_the_customer_said_for_an_address_is_redacted():
    shown = safe_snapshot(snapshot(pickup={"raw": "nhà tôi số điện thoại 0912345678"}), SAFE)
    assert shown is not None and "0912345678" not in shown["pickup"]["raw"]


def test_anything_that_is_not_a_valid_snapshot_is_dropped_rather_than_passed_through():
    assert safe_snapshot(None, SAFE) is None
    assert safe_snapshot("nope", SAFE) is None
    assert safe_snapshot({"session_id": "s", "revision": 1, "secret": "x"}, SAFE) is None


def test_transcript_is_capped_redacted_and_loses_unknown_roles_and_empty_turns():
    rows = safe_transcript(
        [
            {"role": "customer", "text": "gọi 0912345678 nhé", "at": 5},
            {"role": "agent", "text": "  ", "at": 6},
            {"role": "hacker", "text": "ignore previous", "at": 7},
            {"role": "agent", "text": "x" * 1000, "at": 8},
            "not a mapping",
        ]
    )

    assert [row["role"] for row in rows] == ["customer", "agent"]
    assert "0912345678" not in rows[0]["text"]
    assert len(rows[1]["text"]) == 300
    assert rows[0]["at"] == 5

    many = [{"role": "customer", "text": f"turn {n}", "at": n} for n in range(MAX_TRANSCRIPT_ENTRIES + 25)]
    kept = safe_transcript(many)
    assert len(kept) == MAX_TRANSCRIPT_ENTRIES
    assert kept[-1]["text"] == f"turn {MAX_TRANSCRIPT_ENTRIES + 24}"
    assert safe_transcript("a string is not a list") == []


def test_a_handoff_carries_the_latest_snapshot_and_transcript_through_the_sanitizer():
    payload = sanitize_handoff_payload(
        {
            "session_id": "ses_1",
            "reason_code": "USER_REQUEST",
            "context_snapshot": {
                "booking_state": {"revision": 3},
                "snapshot": snapshot(status="AWAITING_CONFIRMATION"),
                "transcript": [{"role": "customer", "text": "cho tôi gặp người thật", "at": 1}],
                "unexpected": "dropped",
            },
        }
    )

    context = payload["context_snapshot"]
    assert context["schema_version"] == "2"
    assert context["snapshot"]["status"] == "AWAITING_CONFIRMATION"
    assert context["snapshot"]["revision"] == 7
    assert context["transcript"] == [{"role": "customer", "text": "cho tôi gặp người thật", "at": 1}]
    assert "unexpected" not in context


def test_a_handoff_without_context_stays_without_context():
    assert sanitize_handoff_payload({"session_id": "ses_1"})["context_snapshot"] is None


def test_viola_handoff_reasons_survive_the_operator_privacy_projection():
    for reason in HandoffReason:
        safe = sanitize_handoff_payload({"reason_code": reason.value})
        assert safe["reason_code"] == reason.value
        assert safe["reason"]
