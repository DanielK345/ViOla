import hashlib
import json

from fastapi import APIRouter, Body, Header, HTTPException, Query, status

from src.backend.api.routes.auth import service as auth_service
from src.backend.api.routes.maps import _get_maps_service
from src.backend.controllers.handoff_controller import HandoffController
from src.backend.hitl.errors import HandoffError
from src.backend.maps.contracts import MapsDomainError, OutOfServiceAreaError, PlaceNotFoundError
from src.backend.schemas.handoff import (
    HandoffAcceptanceDTO,
    HandoffBookingRequestDTO,
    HandoffBookingResponseDTO,
    HandoffDTO,
    HandoffMessageDTO,
    HandoffMessageSendDTO,
    HandoffQuoteRequestDTO,
    HandoffResolveDTO,
    HandoffResponseDTO,
)
from src.backend.schemas.quote import QuoteResponseDTO
from src.backend.services.booking_service import BookingService
from src.backend.services.quote_service import QuoteService
from src.backend.services.session_service import SessionService
from src.core.domain.schedule import RideSchedule

router = APIRouter(prefix="/handoffs", tags=["handoffs"])
controller = HandoffController()


async def _authenticated_user(authorization: str | None) -> dict[str, object]:
    token = authorization.removeprefix("Bearer ") if authorization else ""
    user = await auth_service.get_user_for_token_durable(token)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Yêu cầu xác thực")
    return user


def _http_error(error: HandoffError) -> HTTPException:
    # `msg` is what the frontend's error parser shows; `error` is the stable code for callers that branch on it.
    return HTTPException(status_code=error.status, detail={"msg": error.message, "error": error.code})


async def _require_operator(authorization: str | None) -> dict[str, object]:
    user = await _authenticated_user(authorization)
    if user.get("role") not in {"OPERATOR", "ADMIN"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ tổng đài viên được truy cập")
    return user


async def _assigned_handoff(handoff_id: str, operator: dict[str, object]) -> HandoffResponseDTO:
    record = await controller.get_handoff(handoff_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy yêu cầu chuyển")
    if record.operator_id != operator.get("user_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cuộc gọi đang do operator khác xử lý")
    if record.status not in {"accepted", "connected"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Operator cần nhận handoff trước")
    return record


async def _handoff_for_chat(
    handoff_id: str,
    user: dict[str, object],
    authorization: str | None,
) -> tuple[HandoffResponseDTO, str]:
    record = await controller.get_handoff(handoff_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy yêu cầu chuyển")
    if user.get("role") in {"OPERATOR", "ADMIN"}:
        if record.operator_id != user.get("user_id"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cuộc gọi đang do operator khác xử lý")
        return record, record.session_id
    token = authorization.removeprefix("Bearer ") if authorization else ""
    bound_session_id = await auth_service.get_session_for_token_durable(token)
    if bound_session_id != record.session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền xem handoff này")
    return record, record.session_id


def _schedule_from_handoff(handoff: HandoffResponseDTO) -> dict[str, object] | None:
    context = handoff.context_snapshot or {}
    snapshot = context.get("snapshot")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("schedule"), dict):
        return None
    try:
        return RideSchedule.model_validate(snapshot["schedule"]).model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lịch đặt xe trong handoff không hợp lệ") from exc


def _booking_request_fingerprint(
    handoff_id: str,
    operator_id: str,
    idempotency_key: str,
    request: HandoffBookingRequestDTO,
) -> str:
    payload = {
        "handoff_id": handoff_id,
        "operator_id": operator_id,
        "idempotency_key": idempotency_key,
        "quote_id": request.quote_id,
        "pickup_place_id": request.pickup_place_id,
        "destination_place_id": request.destination_place_id,
        "vehicle_type": request.vehicle_type,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _booking_response_from_outcome(
    handoff: HandoffResponseDTO,
    outcome: dict[str, object],
) -> HandoffBookingResponseDTO:
    eta = outcome.get("eta_minutes")
    return HandoffBookingResponseDTO(
        booking_id=str(outcome["booking_id"]),
        handoff_id=handoff.handoff_id,
        status=str(outcome.get("booking_status") or "SEARCHING_DRIVER"),
        eta_minutes=int(eta) if eta is not None else None,
        estimated_fare=int(outcome.get("estimated_fare") or outcome.get("fare_amount") or 0),
        currency=str(outcome.get("currency") or "VND"),
        schedule=_schedule_from_handoff(handoff),
    )


@router.post("", response_model=HandoffResponseDTO, status_code=status.HTTP_201_CREATED)
async def create_handoff(
    request: HandoffDTO,
    authorization: str | None = Header(default=None),
) -> HandoffResponseDTO:
    user = await _authenticated_user(authorization)
    try:
        session = await SessionService().get_session_durable(request.session_id)
    except KeyError:
        session = None
    if session is None or session.get("user_id") != user.get("user_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền với phiên này")
    return await controller.create_handoff(request)


@router.get("", response_model=list[HandoffResponseDTO])
async def list_pending_handoffs(
    handoff_status: str = Query(default="pending", alias="status"),
    authorization: str | None = Header(default=None),
) -> list[HandoffResponseDTO]:
    await _require_operator(authorization)
    try:
        return await controller.list_handoffs(handoff_status)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Trạng thái handoff không hợp lệ"
        ) from exc


@router.get("/{handoff_id}", response_model=HandoffResponseDTO)
async def get_handoff(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> HandoffResponseDTO:
    user = await _authenticated_user(authorization)
    record = await controller.get_handoff(handoff_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy yêu cầu chuyển")
    if user.get("role") not in {"OPERATOR", "ADMIN"} and record.session_id != await auth_service.get_session_for_token_durable(
        authorization.removeprefix("Bearer ") if authorization else ""
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền xem yêu cầu này")
    return record


@router.get("/{handoff_id}/messages", response_model=list[HandoffMessageDTO])
async def list_handoff_messages(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> list[HandoffMessageDTO]:
    user = await _authenticated_user(authorization)
    record, session_id = await _handoff_for_chat(handoff_id, user, authorization)
    rows = await controller.service.list_handoff_messages_durable(session_id=session_id, handoff_id=handoff_id)
    return [HandoffMessageDTO(**row) for row in rows]


@router.post("/{handoff_id}/messages", response_model=HandoffMessageDTO, status_code=status.HTTP_201_CREATED)
async def send_handoff_message(
    handoff_id: str,
    request: HandoffMessageSendDTO,
    authorization: str | None = Header(default=None),
) -> HandoffMessageDTO:
    user = await _authenticated_user(authorization)
    record, session_id = await _handoff_for_chat(handoff_id, user, authorization)
    is_operator = user.get("role") in {"OPERATOR", "ADMIN"}
    if record.status not in {"pending", "accepted", "connected"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Handoff đã kết thúc")
    if is_operator and record.status not in {"accepted", "connected"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Hãy nhận handoff trước khi nhắn tin")
    try:
        row = await controller.service.send_handoff_message_durable(
            session_id=session_id,
            handoff_id=handoff_id,
            role="operator" if is_operator else "customer",
            text=request.text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return HandoffMessageDTO(**row)


@router.post("/{handoff_id}/quotes", response_model=QuoteResponseDTO, status_code=status.HTTP_201_CREATED)
async def quote_handoff_fare(
    handoff_id: str,
    request: HandoffQuoteRequestDTO,
    authorization: str | None = Header(default=None),
) -> QuoteResponseDTO:
    operator = await _require_operator(authorization)
    handoff = await _assigned_handoff(handoff_id, operator)
    try:
        customer_session = await SessionService().get_session_durable(handoff.session_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phiên của khách không còn hoạt động") from exc
    if customer_session.get("status") != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phiên của khách đã kết thúc")

    maps = _get_maps_service()
    try:
        pickup = await maps.resolve_place(
            provider=request.pickup.provider,
            provider_place_id=request.pickup.provider_place_id,
            session_id=handoff.session_id,
            candidate_data=request.pickup.model_dump(),
        )
        destination = await maps.resolve_place(
            provider=request.destination.provider,
            provider_place_id=request.destination.provider_place_id,
            session_id=handoff.session_id,
            candidate_data=request.destination.model_dump(),
        )
        if pickup.serviceable is False or destination.serviceable is False:
            raise OutOfServiceAreaError("Location is outside the service area")
        quotes = QuoteService()
        quote = await quotes.issue_quote(
            user_id=str(customer_session["user_id"]),
            session_id=handoff.session_id,
            pickup_place_id=pickup.place_id,
            destination_place_id=destination.place_id,
            vehicle_type=request.vehicle_type,
        )
        catalog_vehicle = quotes.pricing.catalog.vehicles.get(request.vehicle_type)
        return QuoteResponseDTO(
            **quote,
            pickup_place_id=pickup.place_id,
            destination_place_id=destination.place_id,
            vehicle_label=catalog_vehicle.display_name if catalog_vehicle else request.vehicle_type,
        )
    except OutOfServiceAreaError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.message) from exc
    except PlaceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    except MapsDomainError as exc:
        code = status.HTTP_503_SERVICE_UNAVAILABLE if exc.retryable else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(status_code=code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{handoff_id}/bookings", response_model=HandoffBookingResponseDTO, status_code=status.HTTP_201_CREATED)
async def book_handoff_for_customer(
    handoff_id: str,
    request: HandoffBookingRequestDTO,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    authorization: str | None = Header(default=None),
) -> HandoffBookingResponseDTO:
    if not idempotency_key or len(idempotency_key) > 255:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Thiếu Idempotency-Key hợp lệ")
    if not request.pickup_confirmed or not request.destination_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cần xác nhận cả hai địa chỉ với khách",
        )
    operator = await _require_operator(authorization)
    handoff = await controller.get_handoff(handoff_id)
    if handoff is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy yêu cầu chuyển")
    if handoff.operator_id != operator.get("user_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cuộc gọi đang do operator khác xử lý")
    fingerprint = _booking_request_fingerprint(
        handoff_id,
        str(operator["user_id"]),
        idempotency_key,
        request,
    )
    if handoff.status == "resolved":
        outcome = handoff.outcome_json or {}
        if outcome.get("request_fingerprint") == fingerprint:
            return _booking_response_from_outcome(handoff, outcome)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Handoff đã kết thúc")
    if handoff.status not in {"accepted", "connected"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Operator cần nhận handoff trước")
    try:
        customer_session = await SessionService().get_session_durable(handoff.session_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phiên của khách không còn hoạt động") from exc
    if customer_session.get("status") != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phiên của khách đã kết thúc")

    quotes = QuoteService()
    quote = await quotes.repository.get_quote(request.quote_id)
    if quote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy báo giá")
    if (
        quote.get("user_id") != customer_session.get("user_id")
        or quote.get("session_id") != handoff.session_id
        or quote.get("pickup_place_id") != request.pickup_place_id
        or quote.get("destination_place_id") != request.destination_place_id
        or quote.get("vehicle_type") != request.vehicle_type
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Báo giá không thuộc handoff này hoặc đã thay đổi",
        )

    maps = _get_maps_service()
    pickup = await maps.get_place(request.pickup_place_id)
    destination = await maps.get_place(request.destination_place_id)
    if pickup is None or destination is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Địa điểm báo giá không còn hợp lệ")
    if pickup.serviceable is False or destination.serviceable is False:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Địa chỉ nằm ngoài khu vực phục vụ",
        )

    schedule = _schedule_from_handoff(handoff)
    try:
        booking = await BookingService().create_booking_from_quote(
            {
                "quote_id": request.quote_id,
                "user_id": str(customer_session["user_id"]),
                "session_id": handoff.session_id,
                "idempotency_key": idempotency_key,
                "pickup_place_id": request.pickup_place_id,
                "destination_place_id": request.destination_place_id,
                "vehicle_type": request.vehicle_type,
                "schedule": schedule,
                "pickup": {
                    "place_id": pickup.place_id,
                    "name": pickup.display_name,
                    "display_name": pickup.display_name,
                    "lat": pickup.latitude,
                    "lng": pickup.longitude,
                },
                "destination": {
                    "place_id": destination.place_id,
                    "name": destination.display_name,
                    "display_name": destination.display_name,
                    "lat": destination.latitude,
                    "lng": destination.longitude,
                },
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    pricing = quote.get("pricing_snapshot") if isinstance(quote.get("pricing_snapshot"), dict) else {}
    catalog = quotes.pricing.catalog.vehicles.get(request.vehicle_type)
    operator_name = str(operator.get("full_name") or operator.get("phone") or "Tổng đài viên")
    response = HandoffBookingResponseDTO(
        booking_id=str(booking["booking_id"]),
        handoff_id=handoff_id,
        status=str(booking.get("status") or "SEARCHING_DRIVER"),
        eta_minutes=int(booking["eta_minutes"]) if booking.get("eta_minutes") is not None else None,
        estimated_fare=int(booking.get("estimated_fare") or 0),
        currency=str(booking.get("currency") or "VND"),
        schedule=booking.get("schedule") if isinstance(booking.get("schedule"), dict) else None,
    )
    outcome = {
        "booking_id": str(booking["booking_id"]),
        "request_fingerprint": fingerprint,
        "booking_status": response.status,
        "eta_minutes": response.eta_minutes,
        "estimated_fare": response.estimated_fare,
        "currency": response.currency,
        "vehicle_type": request.vehicle_type,
        "vehicle_label": str(pricing.get("vehicle_label") or (catalog.display_name if catalog else request.vehicle_type)),
        "fare_amount": int(booking.get("estimated_fare") or quote.get("fare_amount") or 0),
        "pickup_address": pickup.display_name,
        "destination_address": destination.display_name,
        "booked_by_operator": operator_name,
    }
    try:
        await controller.complete_booking(handoff_id, str(operator["user_id"]), outcome)
    except KeyError as exc:
        latest = await controller.get_handoff(handoff_id)
        latest_outcome = latest.outcome_json if latest is not None else None
        if (
            latest is not None
            and latest.status == "resolved"
            and latest_outcome is not None
            and latest_outcome.get("request_fingerprint") == fingerprint
        ):
            return _booking_response_from_outcome(latest, latest_outcome)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return response


@router.post("/{handoff_id}/accept", response_model=HandoffAcceptanceDTO)
async def accept_handoff(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> HandoffAcceptanceDTO:
    operator = await _require_operator(authorization)
    try:
        return await controller.accept_handoff(handoff_id, operator.get("user_id"))
    except HandoffError as exc:
        raise _http_error(exc) from exc
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{handoff_id}/resolve", response_model=HandoffResponseDTO)
async def resolve_handoff(
    handoff_id: str,
    resolution: HandoffResolveDTO | None = Body(default=None),
    authorization: str | None = Header(default=None),
) -> HandoffResponseDTO:
    operator = await _require_operator(authorization)
    try:
        return await controller.resolve_handoff(handoff_id, str(operator["user_id"]), resolution)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{handoff_id}/connect", response_model=HandoffResponseDTO)
async def connect_handoff(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> HandoffResponseDTO:
    operator = await _require_operator(authorization)
    try:
        return await controller.connect_handoff(handoff_id, str(operator["user_id"]))
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{handoff_id}/release", response_model=HandoffResponseDTO)
async def release_handoff(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> HandoffResponseDTO:
    """Give an accepted call back to the queue, before joining the room."""
    operator = await _require_operator(authorization)
    try:
        return await controller.release_handoff(handoff_id, str(operator["user_id"]))
    except HandoffError as exc:
        raise _http_error(exc) from exc


@router.post("/{handoff_id}/customer-left", response_model=list[HandoffResponseDTO])
async def customer_left(
    handoff_id: str,
    authorization: str | None = Header(default=None),
) -> list[HandoffResponseDTO]:
    """The operator's console saw the customer leave the room. Frees the seat; the operator then closes the call."""
    operator = await _require_operator(authorization)
    record = await controller.get_handoff(handoff_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy yêu cầu chuyển")
    if operator.get("role") != "ADMIN" and record.operator_id != operator.get("user_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cuộc gọi đang do tổng đài viên khác xử lý")
    records = await controller.service.mark_customer_left_durable(handoff_id=handoff_id)
    return [HandoffResponseDTO(**item) for item in records]
