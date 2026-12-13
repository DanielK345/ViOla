"""Test data builders.

Public landmarks and synthetic values only — no real address, name or phone
number reaches a fixture (``AGENTS.md``).
"""

from __future__ import annotations

from src.core.engine.domain import (
    AddressCandidate,
    AddressSlot,
    HandoffPayload,
    HandoffReason,
    Intent,
    RideSchedule,
    TranscriptEntry,
    TranscriptRole,
)

MASKED_PHONE = "0901***567"


def candidate(
    candidate_id: str = "geo-1",
    *,
    lat: float = 21.0287,
    lng: float = 105.8524,
    display_address: str = "Hồ Hoàn Kiếm, Đinh Tiên Hoàng",
) -> AddressCandidate:
    return AddressCandidate(
        id=candidate_id,
        display_address=display_address,
        district="Quận Hoàn Kiếm",
        city="Hà Nội",
        lat=lat,
        lng=lng,
        confidence=0.93,
    )


def confirmed_slot(candidate_id: str = "geo-1", **kwargs) -> AddressSlot:
    chosen = candidate(candidate_id, **kwargs)
    return AddressSlot(raw="hồ gươm", candidates=[chosen], selected=chosen, confirmed=True)


def unconfirmed_slot(candidate_id: str = "geo-1") -> AddressSlot:
    chosen = candidate(candidate_id)
    return AddressSlot(raw="hồ gươm", candidates=[chosen], selected=chosen, confirmed=False)


def ambiguous_slot() -> AddressSlot:
    return AddressSlot(
        raw="lê lợi",
        candidates=[candidate("geo-leloi-hcm"), candidate("geo-leloi-hue")],
        selected=None,
        confirmed=False,
    )


def handoff_payload(
    *,
    call_id: str = "CA-20260807-TEST",
    reason: HandoffReason = HandoffReason.CUSTOMER_REQUESTED,
    customer_id: str | None = None,
    schedule: RideSchedule | None = None,
) -> HandoffPayload:
    return HandoffPayload(
        call_id=call_id,
        customer_phone_masked=MASKED_PHONE,
        customer_id=customer_id,
        reason=reason,
        intent=Intent.BOOK_RIDE,
        intent_confidence=0.92,
        last_stt_confidence=0.88,
        pickup=confirmed_slot("geo-hoankiem"),
        destination=ambiguous_slot(),
        schedule=schedule,
        summary="Khách muốn đặt xe. Điểm đón đã xác nhận. Điểm đến còn mơ hồ.",
        transcript=[
            TranscriptEntry(
                id="t1",
                role=TranscriptRole.CUSTOMER,
                text="Đặt xe từ Hồ Gươm đến Lê Lợi",
                at=1_770_000_000_000,
                final=True,
                confidence=0.88,
            )
        ],
        transcript_cursor=1,
        created_at=1_770_000_000_100,
    )
