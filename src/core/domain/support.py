"""Post-booking customer-support state and menu text."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.core.domain.quote import BookingResult
from src.core.domain.types import PostBookingStage


def post_booking_menu_message(booking_id: str, estimated_fare: int, currency: str = "VND") -> str:
    """Return the single authoritative post-booking customer-service prompt."""

    fare = f"{estimated_fare:,}".replace(",", ".")
    return (
        f"Chuyến xe {booking_id} đã được đặt thành công với giá {fare} {currency}. "
        "Tôi có thể hỗ trợ bạn: 1. Chuyển yêu cầu thêm cho tài xế, "
        "2. Theo dõi hành trình chuyến xe, "
        "3. Hủy chuyến xe và đặt lại chuyến mới. "
        "Bạn có cần tôi hỗ trợ gì thêm không hay kết thúc cuộc gọi ở đây?"
    )


class PostBookingSupportState(BaseModel):
    """Durable, user-safe state for assistance after a booking is created."""

    model_config = ConfigDict(extra="forbid")

    booking_id: str
    stage: PostBookingStage = "menu"
    last_driver_request: str | None = Field(default=None, max_length=240)
    driver_request_count: int = Field(default=0, ge=0)
    eta_minutes: int = Field(ge=0)
    distance_to_pickup_km: float = Field(ge=0)
    elapsed_minutes: int = Field(default=0, ge=0)

    @classmethod
    def for_booking(cls, booking: BookingResult) -> PostBookingSupportState:
        return cls(
            booking_id=booking.booking_id,
            eta_minutes=booking.eta_minutes,
            distance_to_pickup_km=round(max(booking.eta_minutes * 0.35, 0.0), 1),
        )

    def record_driver_request(self, request: str) -> None:
        normalized = " ".join(request.split()).strip(" ,.!?;:")
        if not normalized:
            raise ValueError("DRIVER_REQUEST_REQUIRED")
        if len(normalized) > 240:
            raise ValueError("DRIVER_REQUEST_TOO_LONG")
        self.last_driver_request = normalized
        self.driver_request_count += 1
        self.stage = "driver_request_sent"

    def advance_tracking(self, minutes: int) -> None:
        if minutes < 1 or minutes > 30:
            raise ValueError("TRACKING_INTERVAL_OUT_OF_RANGE")
        elapsed = min(minutes, self.eta_minutes)
        self.eta_minutes = max(self.eta_minutes - elapsed, 0)
        self.distance_to_pickup_km = round(max(self.distance_to_pickup_km - elapsed * 0.35, 0.0), 1)
        self.elapsed_minutes += elapsed
        self.stage = "tracking"

    def request_rating(self) -> None:
        self.stage = "rating_requested"

    def request_restart(self) -> None:
        self.stage = "restart_requested"
