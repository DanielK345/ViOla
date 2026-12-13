"""Grounded in-turn handling of booking changes, labeled places and reselection."""

from __future__ import annotations

import logging

from livekit.agents import StopResponse

from src.core.conversation.prompts import (
    _acknowledgement_followup,
    _booking_confirmation_prompt,
    _target_label,
)
from src.core.domain.types import BookingField, BookingTarget
from src.core.domain.vehicle import vehicle_spoken_label
from src.core.nlu.change_detection import (
    _current_booking_surface_field,
    extract_contextual_booking_change,
    extract_explicit_booking_change,
)
from src.core.nlu.place_query import is_valid_place_query
from src.core.nlu.place_selection import (
    can_auto_select_place,
    grounded_candidate_reselection,
    grounded_ordinal_selection_in_labeled_turn,
    is_candidate_reselection_confirmation,
)
from src.core.nlu.route_extraction import (
    extract_labeled_booking_places,
)
from src.core.nlu.vehicle import extract_vehicle_type
from src.voice_agent.persistence import (
    VoiceStateConflictError,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.state_sync import publish_booking_state
from src.voice_agent.tasks.booking_types import (
    _PERSISTENCE_UNAVAILABLE_SPOKEN,
    BookingChangeToken,
)

logger = logging.getLogger("src.voice_agent.tasks.booking")


class BookingTurnHandlersMixin:
    """Grounded in-turn handling of booking changes, labeled places and reselection."""

    async def _respond_after_grounded_change(
        self,
        userdata: AloSMSessionData,
        *,
        acknowledgement: str,
        followup: str | None,
        change_token: BookingChangeToken | None = None,
    ) -> None:
        """Persist one deterministic slot change and speak acknowledgement first."""

        self._raise_if_stale_booking_change(change_token)
        draft = userdata.booking_draft
        response = followup
        if (
            response is None
            and draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
            and self._persistence_unavailable(userdata)
        ):
            # Fail closed: do not create a quote row that the session state
            # cannot reference. The customer is told the truth instead.
            response = f"{acknowledgement} {_PERSISTENCE_UNAVAILABLE_SPOKEN}"
        if (
            response is None
            and draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
        ):
            try:
                quote = await self._quotes.estimate(
                    user_id=userdata.user_id,
                    app_session_id=userdata.app_session_id,
                    draft=draft,
                )
                self._raise_if_stale_booking_change(change_token)
                draft.set_quote(quote)
                draft.request_confirmation()
                response = _booking_confirmation_prompt(draft)
                userdata.clear_failure()
            except ValueError:
                self._raise_if_stale_booking_change(change_token)
                userdata.record_failure(
                    "QUOTE_UNAVAILABLE",
                    "Chưa thể tính báo giá từ thông tin mới.",
                    fallback_action="retry",
                )
                response = f"{acknowledgement} Hiện chưa thể tính báo giá, bạn vui lòng thử lại."
        self._raise_if_stale_booking_change(change_token)
        try:
            await self._state_store.save(userdata)
        except VoiceStateConflictError:
            self._raise_if_stale_booking_change(change_token)
            userdata.record_failure(
                "STATE_CONFLICT",
                "Phiên này vừa được cập nhật ở kết nối khác.",
                retryable=False,
                fallback_action="handoff",
            )
            await publish_booking_state(self.session)
            raise StopResponse() from None
        self._raise_if_stale_booking_change(change_token)
        await publish_booking_state(self.session)
        self._raise_if_stale_booking_change(change_token)
        self.session.say(response or acknowledgement, allow_interruptions=True)
        raise StopResponse()

    async def _next_booking_change_token(self, field: BookingField) -> BookingChangeToken:
        """Issue one ordered token while allowing newer work to stale pending I/O."""

        async with self._booking_change_generation_lock:
            generation = self._booking_change_generations[field] + 1
            self._booking_change_generations[field] = generation
            return field, generation

    def _raise_if_stale_booking_change(self, token: BookingChangeToken | None) -> None:
        if token is None:
            return
        field, generation = token
        current = self._booking_change_generations[field]
        if generation != current:
            logger.info(
                "Ignoring stale booking change field=%s generation=%d current=%d",
                field,
                generation,
                current,
            )
            raise StopResponse()

    async def _force_barge_in_interrupt(self) -> None:
        """Cancel speech that may resume after a false-interruption window."""

        try:
            await self.session.interrupt(force=True)
        except RuntimeError:
            # Speech may already be fully interrupted by LiveKit VAD.
            return

    async def _handle_explicit_booking_change(
        self,
        userdata: AloSMSessionData,
        user_text: str,
    ) -> None:
        explicit_change = extract_explicit_booking_change(user_text)
        previous_value: str | None = None
        if explicit_change is not None:
            field, replacement = explicit_change
        else:
            draft_snapshot = userdata.booking_draft.model_copy(deep=True)
            contextual_change = extract_contextual_booking_change(draft_snapshot, user_text)
            if contextual_change is None:
                return
            field, replacement, previous_value = contextual_change
        if field in {"pickup", "destination"} and not is_valid_place_query(replacement):
            logger.info(
                "Ignoring invalid booking place change session=%s field=%s replacement=%r",
                userdata.app_session_id,
                field,
                replacement,
            )
            return
        change_token = await self._next_booking_change_token(field)
        await self._force_barge_in_interrupt()
        logger.info(
            "Booking barge-in change detected session=%s field=%s replacement=%r",
            userdata.app_session_id,
            field,
            replacement,
        )

        if field == "vehicle_type":
            async with self._booking_change_transaction_lock:
                self._raise_if_stale_booking_change(change_token)
                draft = userdata.booking_draft
                if previous_value is not None and _current_booking_surface_field(draft, previous_value) != field:
                    raise StopResponse()
                vehicle_type = extract_vehicle_type(replacement)
                if vehicle_type is None:
                    draft.mark_vehicle_needs_clarification(replacement)
                    acknowledgement = f"Đã ghi nhận yêu cầu đổi loại xe thành {replacement}."
                    await self._respond_after_grounded_change(
                        userdata,
                        acknowledgement=acknowledgement,
                        followup=_acknowledgement_followup(draft, acknowledgement),
                        change_token=change_token,
                    )
                    return
                draft.set_vehicle_type(vehicle_type)
                acknowledgement = f"Đã đổi loại xe thành {vehicle_spoken_label(vehicle_type)}."
                await self._respond_after_grounded_change(
                    userdata,
                    acknowledgement=acknowledgement,
                    followup=_acknowledgement_followup(draft, acknowledgement),
                    change_token=change_token,
                )
            return

        target: BookingTarget = "pickup" if field == "pickup" else "destination"
        async with self._booking_change_transaction_lock:
            self._raise_if_stale_booking_change(change_token)
            if (
                previous_value is not None
                and _current_booking_surface_field(userdata.booking_draft, previous_value) != field
            ):
                raise StopResponse()
            candidates = tuple(await self._places.search_async(replacement))
            self._raise_if_stale_booking_change(change_token)
            draft = userdata.booking_draft
            draft.set_candidates(target, replacement, list(candidates))
            acknowledgement = f"Đã cập nhật {_target_label(target)} thành {replacement}."
            if not candidates:
                userdata.record_failure(
                    "PLACE_NOT_FOUND",
                    f"Không tìm thấy {_target_label(target)} phù hợp với {replacement}.",
                    fallback_action="repeat_or_text",
                )
                await self._respond_after_grounded_change(
                    userdata,
                    acknowledgement=acknowledgement,
                    followup=_acknowledgement_followup(
                        draft,
                        f"{acknowledgement} Chưa tìm thấy địa điểm phù hợp.",
                    ),
                    change_token=change_token,
                )
                return
            if can_auto_select_place(candidates):
                selected = draft.select_place(target, candidates[0].place_id)
                userdata.clear_failure()
                acknowledgement = f"Đã đổi {_target_label(target)} thành {selected.display_name}."
                await self._respond_after_grounded_change(
                    userdata,
                    acknowledgement=acknowledgement,
                    followup=_acknowledgement_followup(draft, acknowledgement),
                    change_token=change_token,
                )
                return

            userdata.clear_failure()
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=acknowledgement,
                followup=_acknowledgement_followup(draft, acknowledgement),
                change_token=change_token,
            )

    async def _handle_labeled_booking_places(
        self,
        userdata: AloSMSessionData,
        user_text: str,
    ) -> None:
        labelled = extract_labeled_booking_places(user_text)
        if not labelled:
            return

        await self._force_barge_in_interrupt()
        async with self._booking_change_transaction_lock:
            draft = userdata.booking_draft
            acknowledgements: list[str] = []
            missing: list[tuple[BookingTarget, str]] = []
            ordinal_selection = grounded_ordinal_selection_in_labeled_turn(
                draft,
                user_text,
                labelled,
            )
            if ordinal_selection is not None:
                ordinal_target, ordinal_candidate = ordinal_selection
                selected = draft.select_place(ordinal_target, ordinal_candidate.place_id)
                acknowledgements.append(f"Đã chọn {_target_label(ordinal_target)} là {selected.display_name}.")
            for target in ("pickup", "destination"):
                query = labelled.get(target)
                if query is None:
                    continue
                candidates = tuple(await self._places.search_async(query))
                draft.set_candidates(target, query, list(candidates))
                if not candidates:
                    missing.append((target, query))
                    acknowledgements.append(f"Chưa tìm thấy {_target_label(target)} phù hợp với {query}.")
                    continue
                if can_auto_select_place(candidates):
                    selected = draft.select_place(target, candidates[0].place_id)
                    acknowledgements.append(f"Đã chọn {_target_label(target)} là {selected.display_name}.")
                else:
                    acknowledgements.append(f"Đã ghi nhận {_target_label(target)} là {query}.")

            if missing:
                target, query = missing[0]
                userdata.record_failure(
                    "PLACE_NOT_FOUND",
                    f"Không tìm thấy {_target_label(target)} phù hợp với {query}.",
                    fallback_action="repeat_or_text",
                )
            else:
                userdata.clear_failure()
            acknowledgement = " ".join(acknowledgements)
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=acknowledgement,
                followup=_acknowledgement_followup(draft, acknowledgement),
            )

    async def _handle_candidate_reselection(
        self,
        userdata: AloSMSessionData,
        user_text: str,
    ) -> None:
        draft = userdata.booking_draft
        if is_candidate_reselection_confirmation(draft, user_text):
            target, selected = draft.confirm_candidate_reselection()
            acknowledgement = f"Đã đổi {_target_label(target)} thành {selected.display_name}."
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=acknowledgement,
                followup=_acknowledgement_followup(draft, acknowledgement),
            )

        decision = grounded_candidate_reselection(draft, user_text)
        if decision is None:
            return
        action, target, candidate = decision
        if action == "reopen":
            draft.reopen_candidate_selection(target)
            acknowledgement = f"Đã ghi nhận bạn chọn nhầm {_target_label(target)}."
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=acknowledgement,
                followup=_acknowledgement_followup(draft, acknowledgement),
            )

        if candidate is None:
            return
        if action == "confirm":
            current = draft.pickup if target == "pickup" else draft.destination
            draft.stage_candidate_reselection(target, candidate.place_id)
            current_name = f" từ {current.display_name}" if current is not None else ""
            acknowledgement = (
                f"Bạn muốn đổi {_target_label(target)}{current_name} thành {candidate.display_name} đúng không? "
                "Vui lòng nói đúng hoặc lặp lại số đó để xác nhận."
            )
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=acknowledgement,
                followup=acknowledgement,
            )

        selected = draft.select_place(target, candidate.place_id)
        acknowledgement = f"Đã đổi {_target_label(target)} thành {selected.display_name}."
        await self._respond_after_grounded_change(
            userdata,
            acknowledgement=acknowledgement,
            followup=_acknowledgement_followup(draft, acknowledgement),
        )
