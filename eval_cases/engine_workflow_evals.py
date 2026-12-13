"""Six scripted booking conversations, run through the text path on the real engine.

No network and no API key: geocoder, router and the booking services are fakes. Used by
``tests/test_backend/test_engine_text_service.py`` and ``scripts/load_test_offline.py``;
``python -m eval_cases.engine_workflow_evals`` runs them and prints a summary.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from src.backend.maps.contracts import PlaceCandidate, RouteResult
from src.backend.services.engine_gateway import DurableEngineGateway
from src.backend.services.engine_text_service import EngineTextService
from src.backend.services.engine_tools import EngineTools
from src.backend.services.session_service import SessionService

PLACES = {
    "hồ gươm": ("hg-1", "Hồ Gươm, Hoàn Kiếm, Hà Nội, Việt Nam", 21.0285, 105.8542),
    "times city": ("tc-1", "Times City, Hai Bà Trưng, Hà Nội, Việt Nam", 20.9954, 105.8674),
}


def _place(key: str, provider: str = "fake") -> PlaceCandidate:
    place_id, address, lat, lng = PLACES[key]
    return PlaceCandidate(
        provider_place_id=place_id,
        display_name=address.split(",")[0],
        formatted_address=address,
        latitude=lat,
        longitude=lng,
        provider=provider,
    )


class FakeGeocoder:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return [_place(key) for key in PLACES if key in query.lower()][:limit]

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        return None

    async def health_check(self) -> dict[str, Any]:
        return {}


class FakeRouter:
    def __init__(self, distance_m: float = 8_460, error: Exception | None = None) -> None:
        self.distance_m, self.error, self.calls = distance_m, error, 0

    async def route(self, *args: Any, **kwargs: Any) -> RouteResult:
        self.calls += 1
        if self.error:
            raise self.error
        return RouteResult(
            route_id="r",
            pickup_place_id="",
            destination_place_id="",
            distance_meters=self.distance_m,
            duration_seconds=1_140,
        )

    async def health_check(self) -> dict[str, Any]:
        return {}


class FakeMaps:
    def __init__(self, serviceable: bool = True) -> None:
        self.serviceable, self.resolved = serviceable, []

    async def resolve_place(self, **kw: Any) -> Any:
        self.resolved.append(kw)
        return SimpleNamespace(place_id=f"plc_{kw['provider_place_id']}", serviceable=self.serviceable)


class FakeQuotes:
    def __init__(self) -> None:
        self.issued: list[dict[str, Any]] = []

    async def issue_quote(self, **kw: Any) -> dict[str, Any]:
        self.issued.append(kw)
        return {"quote_id": f"quote_{len(self.issued)}"}


class FakeBookings:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []

    async def create_booking_from_quote(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.created.append(payload)
        return {"booking_id": "book_1", "status": "SEARCHING_DRIVER"}


EXTRA = {"keangnam": ("kn-1", "Keangnam, Nam Từ Liêm, Hà Nội, Việt Nam", 21.0170, 105.7840)}


class Geocoder(FakeGeocoder):
    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        found = await super().search(query, limit=limit)
        for key, (place_id, address, lat, lng) in EXTRA.items():
            if key in query.lower():
                found.append(
                    PlaceCandidate(
                        provider_place_id=place_id,
                        display_name=address.split(",")[0],
                        formatted_address=address,
                        latitude=lat,
                        longitude=lng,
                        provider="fake",
                    )
                )
        return found[:limit]


class Harness:
    def __init__(self) -> None:
        self.bookings = FakeBookings()
        SessionService.sessions.clear()
        self.service = SessionService()
        self.service._durable = False
        self.service._engine = EngineTextService(tools_factory=self._tools)
        self.session_id = str(self.service.create_session("usr_text", "WEB_VOICE", phone="0901234567")["session_id"])

    def _tools(self, session_id: str, user_id: str, create_handoff: Any, issued: Any) -> EngineTools:
        gateway = DurableEngineGateway(
            session_id=session_id,
            user_id=user_id,
            maps=FakeMaps(),  # type: ignore[arg-type]
            quotes=FakeQuotes(),  # type: ignore[arg-type]
            bookings=self.bookings,  # type: ignore[arg-type]
            create_handoff=create_handoff,
            issued=issued,
        )
        return EngineTools(
            geocoder=Geocoder(),  # type: ignore[arg-type]
            router=FakeRouter(8_460),  # type: ignore[arg-type]
            create_booking=gateway.create_booking,
            request_handoff=gateway.request_handoff,
            on_quote=gateway.on_quote,
            alias=lambda q: None,
        )

    async def say(self, text: str) -> dict[str, Any]:
        return await self.service.process_message(self.session_id, text, source="TEXT")  # type: ignore[return-value]

    async def until_confirm(self) -> dict[str, Any]:
        turn = await self.say("Đặt xe từ Hồ Gươm đến Times City")
        for line in ("đúng rồi", "đúng rồi", "xe 4 chỗ", "đi luôn"):
            turn = await self.say(line)
        return turn


async def case_happy_path() -> None:
    h = Harness()
    confirm = await h.until_confirm()
    progress = confirm["state"]["booking_progress"]
    assert confirm["state"]["current_step"] == "CONFIRM" and confirm["action"] == "ASK_USER"
    assert progress["pickup"] == {"label": "Hồ Gươm", "resolved": True, "place_id": "fake:hg-1"}
    assert progress["destination"]["label"] == "Times City" and progress["vehicle_type"] == "CAR_4"
    assert progress["missing_field"] is None and progress["fare_amount"] > 0
    done = await h.say("Xác nhận.")
    assert done["booking"]["booking_id"] and done["state"]["booking_lifecycle_status"] == "SUCCESS"
    assert len(h.bookings.created) == 1


async def case_change_pickup() -> None:
    h = Harness()
    first = (await h.until_confirm())["state"]["booking_progress"]["fare_amount"]
    changed = await h.say("đổi điểm đón thành Keangnam")
    assert changed["state"]["booking_progress"]["pickup"]["label"] != "Hồ Gươm"
    assert not h.bookings.created  # nothing is booked off a stale quote
    await h.say("đúng rồi")
    again = await h.say("Xác nhận.")
    assert len(h.bookings.created) == 1 and again["state"]["booking_lifecycle_status"] == "SUCCESS"
    assert first > 0


async def case_change_destination() -> None:
    h = Harness()
    await h.until_confirm()
    changed = await h.say("đổi điểm đến thành Keangnam")
    assert changed["state"]["booking_progress"]["destination"]["label"] != "Times City"
    assert not h.bookings.created


async def case_change_vehicle() -> None:
    h = Harness()
    await h.until_confirm()
    changed = await h.say("đổi sang xe 7 chỗ")
    assert changed["state"]["booking_progress"]["vehicle_type"] == "CAR_7"
    assert not h.bookings.created


async def case_out_of_scope() -> None:
    h = Harness()
    turn = await h.say("thời tiết hôm nay thế nào")
    assert turn["action"] != "HANDOFF" and turn["booking"] is None and turn["message"]
    assert not h.bookings.created


async def case_operator_handoff() -> None:
    h = Harness()
    await h.say("Đặt xe từ Hồ Gươm đến Times City")
    turn = await h.say("cho tôi gặp tổng đài viên")
    session = SessionService.sessions[h.session_id]
    assert turn["action"] == "HANDOFF" and session["handoff_triggered"] is True and session.get("handoff_id")


@dataclass(frozen=True)
class CaseDefinition:
    slug: str
    case_id: str
    run: Callable[[], Awaitable[None]]


CASE_DEFINITIONS = (
    CaseDefinition("happy-path", "AGENT-001", case_happy_path),
    CaseDefinition("change-pickup", "AGENT-002", case_change_pickup),
    CaseDefinition("change-destination", "AGENT-003", case_change_destination),
    CaseDefinition("change-vehicle", "AGENT-004", case_change_vehicle),
    CaseDefinition("out-of-scope", "AGENT-005", case_out_of_scope),
    CaseDefinition("operator-handoff", "AGENT-006", case_operator_handoff),
)


async def execute_case(definition: CaseDefinition) -> dict[str, Any]:
    started = time.perf_counter()
    status, error = "passed", None
    try:
        await definition.run()
    except AssertionError as exc:
        status, error = "failed", f"AssertionError: {exc}"
    except Exception as exc:
        status, error = "error", f"{type(exc).__name__}: {exc}"
    return {
        "id": definition.case_id,
        "slug": definition.slug,
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
        "error": error,
    }


async def main() -> int:
    results = [await execute_case(definition) for definition in CASE_DEFINITIONS]
    print(json.dumps({"total": len(results), "results": results}, ensure_ascii=False, indent=2))
    return 0 if all(result["status"] == "passed" for result in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
