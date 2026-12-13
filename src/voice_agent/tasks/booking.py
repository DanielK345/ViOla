"""LiveKit ``AgentTask`` implementing AloSM's native booking happy path."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from livekit.agents import AgentTask, RunContext, StopResponse, ToolError, function_tool, llm
from pydantic import BaseModel, ConfigDict

from src.core.conversation.prompts import (
    _acknowledgement_followup,
    _booking_confirmation_prompt,
    _candidate_clarification_prompt,
    _next_required_prompt,
    _selection_followup,
    _target_label,
    _vehicle_followup,
)
from src.core.domain.draft import BookingDraft
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.support import PostBookingSupportState, post_booking_menu_message
from src.core.domain.types import BookingField, BookingTarget, VehicleType
from src.core.domain.vehicle import vehicle_spoken_label
from src.core.nlu.change_detection import (
    _CHANGE_CUE,
    _CHANGE_FIELD,
    _CHANGE_FIELD_TARGETS,
    _CHANGE_LINKS,
    _CHANGE_PATTERNS,
    _CONTEXT_CHANGE_CUE_TOKEN_SEQUENCES,
    _CONTEXT_CHANGE_LINK_TOKEN_SEQUENCES,
    _CONTRAST_NEGATION_TOKENS,
    _CONTRAST_REPLACEMENT_TOKENS,
    _clean_booking_change_transcript,
    _consume_change_link,
    _current_booking_surface_field,
    _normalize_change_field,
    extract_contextual_booking_change,
    extract_explicit_booking_change,
    has_booking_change_intent,
)
from src.core.nlu.confirmation import (
    _ADDITIONAL_REQUEST_MARKERS,
    _ALLOWED_CONFIRMATION_PREFIX_TOKENS,
    _ALLOWED_CONFIRMATION_SUFFIX_TOKENS,
    _CONFIRMATION_CORE_PHRASES,
    _MIN_BOOKING_CONFIRMATION_WORDS,
    _REQUIRED_BOOKING_CONFIRMATION_PHRASE,
    _confirmation_core_span,
    _normalize_confirmation,
    has_additional_driver_request,
    is_booking_abandonment_request,
    is_explicit_confirmation,
)
from src.core.nlu.place_query import is_valid_place_query
from src.core.nlu.place_selection import (
    _CANDIDATE_NUMBER_TOKENS,
    _LEADING_CANDIDATE_SELECTION,
    _ORDINAL_MENTION_PATTERN,
    _ORDINAL_RESELECTION_WINDOW_SECONDS,
    _RESELECTION_CONFIRMATIONS,
    _RESELECTION_CUE_PATTERN,
    _SHORT_CANDIDATE_SELECTION,
    OrdinalReselectionAction,
    _candidate_for_ordinal,
    _candidate_surfaces,
    _surface_is_negated,
    can_auto_select_place,
    grounded_candidate_reselection,
    grounded_named_place_selection,
    grounded_ordinal_selection,
    grounded_ordinal_selection_in_labeled_turn,
    is_candidate_reselection_confirmation,
)
from src.core.nlu.route_extraction import (
    _ASR_CUTOFF_FRAGMENT_PATTERN,
    _BARGE_IN_PREFIX_PATTERN,
    _INVALID_LABELED_PLACE_VALUES,
    _LABELED_PLACE_FIELD,
    _LABELED_PLACE_PATTERN,
    _LABELED_PLACE_VALUE_PREFIXES,
    _MAX_ROUTE_TRANSCRIPT_CHARS,
    _ROUTE_DESTINATION_MARKERS,
    _ROUTE_END_MARKERS,
    _ROUTE_START_MARKERS,
    _SPOKEN_FILLER_PATTERN,
    _clean_labeled_place_value,
    _first_marker,
    extract_complete_route,
    extract_labeled_booking_places,
)
from src.core.nlu.token_utils import (
    _MAX_CHANGE_ENTITY_CHARS,
    _MAX_CHANGE_ENTITY_TOKENS,
    _TRAILING_ACTION_TOKEN_PREFIXES,
    _TRAILING_CONNECTOR_TOKEN_SEQUENCES,
    _TRAILING_POLITE_SUFFIX_TOKEN_SEQUENCES,
    _TRAILING_REMARK_TOKEN_PREFIXES,
    _find_token_sequence,
    _tokens_start_with,
    _tokens_start_with_any,
    _trim_trailing_non_entity_clause,
)
from src.core.nlu.vehicle import _VEHICLE_SURFACES, extract_vehicle_type, grounded_vehicle_selection
from src.voice_agent.persistence import (
    EphemeralVoiceStateStore,
    VoiceStateConflictError,
    VoiceStateStore,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.state_sync import publish_booking_state
from src.voice_agent.tools import (
    BookingToolsService,
    PlaceToolsService,
    QuoteToolsService,
)
from src.voice_agent.transcript_rewrite import TranscriptRewriter, rewrite_livekit_user_turn

logger = logging.getLogger(__name__)


_LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS = frozenset(
    {"local_gazetteer", "local_landmark_mock", "local_landmark_mock_exact"}
)


class BookingOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["created", "abandoned", "needs_handoff"]
    message: str
    booking: BookingResult | None = None
    reason: str | None = None


HandoffHandler = Callable[[str], Awaitable[str]]


BookingChangeToken = tuple[BookingField, int]


def requires_location_clarification(
    message: llm.ChatMessage | None,
    threshold: float,
    candidates: list[object] | None = None,
) -> bool:
    """Repeat only when low-confidence speech has no trusted location match.

    Scribe realtime can omit word logprobs and report zero confidence for an
    otherwise correct transcript. A canonical/alias gazetteer match is stronger
    evidence than that missing confidence signal; fuzzy matches remain blocked.
    """

    is_low_confidence = (
        message is not None and message.transcript_confidence is not None and message.transcript_confidence < threshold
    )
    has_trusted_candidate = any(
        getattr(candidate, "provider", None) in _LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS
        for candidate in (candidates or [])
    )
    return is_low_confidence and not has_trusted_candidate


def seed_complete_booking_turn(
    draft: BookingDraft,
    places: PlaceToolsService,
    value: str,
) -> bool:
    """Populate every explicit slot before the conversational LLM asks follow-ups."""

    changed = False
    vehicle_type = extract_vehicle_type(value)
    if vehicle_type is not None and draft.slot_status("vehicle_type") != "resolved":
        draft.set_vehicle_type(vehicle_type)
        changed = True

    route = extract_complete_route(value)
    if route is None:
        return changed
    for target, query in zip(("pickup", "destination"), route, strict=True):
        if draft.slot_status(target) == "resolved":
            continue
        candidates = places.search(query)
        draft.set_candidates(target, query, candidates)
        if can_auto_select_place(candidates):
            draft.select_place(target, candidates[0].place_id)
        changed = True
    return changed


_PERSISTENCE_UNAVAILABLE_SPOKEN = (
    "Hiện hệ thống chưa lưu được phiên đặt xe nên chưa thể tính giá hay đặt chuyến. "
    "Mình sẽ chuyển bạn cho tổng đài viên hỗ trợ nhé."
)


class BookingTask(AgentTask[BookingOutcome]):
    """Collect and validate one booking while preserving the single AloSM persona."""

    def __init__(
        self,
        *,
        chat_ctx: llm.ChatContext | None = None,
        places: PlaceToolsService | None = None,
        quotes: QuoteToolsService | None = None,
        bookings: BookingToolsService | None = None,
        state_store: VoiceStateStore | None = None,
        handoff_handler: HandoffHandler | None = None,
        session_data: AloSMSessionData | None = None,
        transcript_rewriter: TranscriptRewriter | None = None,
    ) -> None:
        self._places = places or PlaceToolsService()
        self._quotes = quotes or QuoteToolsService()
        self._bookings = bookings or BookingToolsService()
        self._state_store = state_store or EphemeralVoiceStateStore()
        self._handoff_handler = handoff_handler
        self._session_data = session_data
        self._transcript_rewriter = transcript_rewriter
        self._booking_change_generations: dict[BookingField, int] = {
            "pickup": 0,
            "destination": 0,
            "vehicle_type": 0,
        }
        self._booking_change_generation_lock = asyncio.Lock()
        # One explicit barge-in change is a transaction: lookup, draft mutation,
        # persistence, state publication, and acknowledgement must observe the
        # same session state. Generation tokens can still stale an older request
        # while it is awaiting provider I/O.
        self._booking_change_transaction_lock = asyncio.Lock()
        super().__init__(
            chat_ctx=chat_ctx,
            instructions=(
                "Bạn vẫn là tổng đài viên AloSM, đang thực hiện đúng một yêu cầu đặt xe. "
                "Nói tiếng Việt tự nhiên, ngắn gọn và mỗi lượt chỉ hỏi một thông tin. "
                "Đây là nội dung đọc thành tiếng: gọi khách là bạn hoặc quý khách; không dùng dấu "
                "gạch chéo, chữ viết tắt, mã enum hoặc ký hiệu tiền tệ trong câu trả lời. "
                "Đọc MOTORBIKE là xe máy, CAR_4 là xe ô tô bốn chỗ, CAR_7 là xe ô tô bảy chỗ, "
                "LUXURY là xe cao cấp và VND là đồng. "
                "Phải dùng search_place cho lời người dùng nói về địa điểm; không tự tạo place_id. "
                "Chỉ dùng select_place với candidate_id có trong kết quả tìm kiếm hiện hành. "
                "Nếu search_place báo đã tự chọn một kết quả khớp duy nhất thì không hỏi xác nhận "
                "địa điểm đó lần nữa. Với kết quả mơ hồ, phải hỏi khách chọn candidate. "
                "Khi có nhiều candidate, chỉ nói số lượng kết quả và yêu cầu khách chọn số hiển thị bên dưới; "
                "tuyệt đối không đọc tên hoặc địa chỉ trong danh sách vì giao diện đã hiển thị chúng. "
                "Một lựa chọn theo số hợp lệ cập nhật slot ngay và không cần xác nhận candidate lần hai. "
                "Mỗi slot có một trạng thái: missing là chưa có và hiển thị đỏ; needs_clarification "
                "là đã có thông tin nhưng chưa rõ và hiển thị vàng; resolved là đã xác minh và hiển thị xanh. "
                "Nếu khách cung cấp nhiều slot trong cùng một lượt, phải xử lý tất cả slot đã cung cấp "
                "bằng các tool tương ứng trước khi hỏi lại, kể cả khi một địa điểm đang mơ hồ. "
                "Nếu khách có nói loại xe nhưng chưa thể ánh xạ chắc chắn sang một loại hỗ trợ, gọi "
                "mark_vehicle_needs_clarification trước khi hỏi. Chỉ hỏi slot next_required_field và "
                "không hỏi lại slot đã resolved. "
                "Sau mọi thay đổi điểm đón, điểm đến hoặc loại xe, câu trả lời bắt buộc phải bắt đầu bằng "
                "'Đã chọn điểm đón là...', 'Đã chọn điểm đến là...' hoặc 'Đã chọn loại xe là...'; "
                "chỉ sau câu đó mới hỏi trường tiếp theo, trừ khi cả ba slot đã đủ và cần đọc prompt xác nhận. "
                "Nếu chưa có loại xe, phải hỏi khách chọn loại xe "
                "theo số thứ tự được liệt kê bên dưới để giao diện hiện danh sách xe. "
                "Thu thập đủ điểm đón, điểm đến và loại xe rồi gọi estimate_fare. "
                "estimate_fare đồng thời khóa báo giá ở trạng thái chờ xác nhận; đọc nguyên văn prompt "
                "mà tool trả về và không tự bỏ qua bước này. Chỉ gọi confirm_booking khi câu xác nhận có ít nhất "
                "bốn từ và thể hiện rõ ý định đặt xe. Luôn xử lý yêu cầu đổi slot trước confirmation; không dùng "
                "một câu vừa xác nhận vừa thêm yêu cầu cho tài xế để xác nhận booking. "
                "Chỉ gọi create_booking sau khi confirm_booking thành công. "
                "Nếu khách sửa điểm đón, điểm đến hoặc loại xe, gọi tool tương ứng; hệ thống sẽ "
                "tự xoá giá và xác nhận cũ. Không được tự bịa giá, ETA hoặc mã chuyến. "
                "Nếu tool báo ASR_LOW_CONFIDENCE thì yêu cầu khách nói lại hoặc nhập tay. "
                "Nếu khách muốn nói chuyện với người thật hoặc cần được chuyển tới tổng đài viên, "
                "hãy gọi request_handoff với lý do do khách cung cấp; không trả lời như thể đã chuyển "
                "nếu tool chưa trả về trạng thái pending, accepted hoặc connected. "
                "Nếu khách nói rõ không muốn đặt xe nữa, hãy kết thúc task với trạng thái abandoned."
            ),
        )

    async def on_enter(self) -> None:
        draft = self.session.userdata.booking_draft
        prompt = _next_required_prompt(draft)
        if prompt is not None:
            # Candidate lists were already seeded by the parent agent. Speaking
            # this bounded prompt prevents the LLM from replacing the actual
            # query label (for example VinUni) with the phrase "chưa rõ".
            self.session.say(prompt, allow_interruptions=True)
            return
        current_state = draft.conversation_summary()
        self.session.generate_reply(
            instructions=(
                f"Trạng thái booking hiện tại: {current_state}. "
                "Dựa trên yêu cầu đặt xe gần nhất của khách và trạng thái này, hãy gọi tool cần thiết ngay. "
                "Nếu yêu cầu chưa có đủ thông tin thì hỏi đúng một thông tin còn thiếu."
            )
        )

    @staticmethod
    def _draft(context: RunContext[AloSMSessionData]):
        return context.userdata.booking_draft

    def _latest_user_message(self) -> llm.ChatMessage | None:
        for item in reversed(self.chat_ctx.items):
            if getattr(item, "role", None) == "user":
                return item if isinstance(item, llm.ChatMessage) else None
        return None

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
                acknowledgements.append(
                    f"Đã chọn {_target_label(ordinal_target)} là {selected.display_name}."
                )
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

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        userdata = self._session_data or self.session.userdata
        await rewrite_livekit_user_turn(
            rewriter=self._transcript_rewriter,
            userdata=userdata,
            turn_ctx=turn_ctx,
            new_message=new_message,
        )
        user_text = new_message.text_content or ""
        await self._handle_candidate_reselection(userdata, user_text)

        # An explicit correction during barge-in always outranks the candidate
        # list that happened to be active when the agent started speaking.
        await self._handle_explicit_booking_change(
            userdata,
            user_text,
        )
        await self._handle_labeled_booking_places(userdata, user_text)

        grounded = grounded_ordinal_selection(
            userdata.booking_draft,
            user_text,
        ) or grounded_named_place_selection(
            userdata.booking_draft,
            user_text,
        )
        if grounded is not None:
            target, candidate = grounded
            selected = userdata.booking_draft.select_place(target, candidate.place_id)
            logger.info(
                "Booking candidate selected deterministically session=%s target=%s user_text=%r place_id=%s",
                userdata.app_session_id,
                target,
                new_message.text_content,
                selected.place_id,
            )
            followup = _selection_followup(userdata.booking_draft, target, selected)
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=f"Đã chọn {_target_label(target)} là {selected.display_name}.",
                followup=followup,
            )

        vehicle_type = grounded_vehicle_selection(userdata.booking_draft, user_text)
        if vehicle_type is not None:
            userdata.booking_draft.set_vehicle_type(vehicle_type)
            logger.info(
                "Booking vehicle selected deterministically session=%s user_text=%r vehicle_type=%s",
                userdata.app_session_id,
                new_message.text_content,
                vehicle_type,
            )
            await self._respond_after_grounded_change(
                userdata,
                acknowledgement=f"Đã chọn loại xe là {vehicle_spoken_label(vehicle_type)}.",
                followup=_vehicle_followup(userdata.booking_draft, vehicle_type),
            )

        # Handoff and abandonment are task completions, not booking tools. The
        # supervisor owns call-level handoff and the result remains typed.
        current = self.session.userdata.handoff
        if current is not None and current.status in {"pending", "accepted", "connected"}:
            raise StopResponse()
        if is_booking_abandonment_request(new_message.text_content or ""):
            outcome = BookingOutcome(
                status="abandoned",
                message="Đã dừng yêu cầu đặt xe.",
                reason=new_message.text_content or "Khách không muốn tiếp tục đặt xe.",
            )
            if not self.done():
                self.complete(outcome)
            raise StopResponse()

    @function_tool()
    async def request_handoff(self, context: RunContext[AloSMSessionData], reason: str) -> str:
        """Chuyển yêu cầu gặp người thật lên bộ điều phối của cuộc gọi.

        Args:
            reason: Lý do ngắn gọn do khách cung cấp để tổng đài viên hiểu yêu cầu.
        """
        context.disallow_interruptions()
        if self._handoff_handler is None:
            return json.dumps(
                {"status": "failed", "message": "Chưa cấu hình xử lý chuyển tổng đài viên."},
                ensure_ascii=False,
            )
        result = await self._handoff_handler(reason)
        try:
            status = str(json.loads(result).get("status") or "")
        except json.JSONDecodeError:
            status = ""
        if status in {"pending", "accepted", "connected"}:
            outcome = BookingOutcome(
                status="needs_handoff",
                message="Đã tạo yêu cầu chuyển tổng đài viên.",
                reason=reason,
            )
            if not self.done():
                self.complete(outcome)
            raise StopResponse()
        return result

    async def _interrupt_stale_speech(self, context: RunContext[AloSMSessionData]) -> None:
        """Cancel pre-tool speech so stale quote/location text is never played."""

        try:
            await context.session.interrupt()
        except RuntimeError:
            # A tool can run after speech has already completed or during startup.
            return

    async def _refresh_quote_after_change(self, context: RunContext[AloSMSessionData]) -> QuoteSnapshot | None:
        """Re-issue a quote after a correction when all booking fields remain present."""

        draft = self._draft(context)
        if draft.pickup is None or draft.destination is None or draft.vehicle_type is None:
            return None
        if self._persistence_unavailable(context.userdata):
            # Callers treat None as "quote not refreshed"; estimate_fare then
            # reports the unavailable state explicitly instead of writing.
            await self._commit(context)
            return None
        async with context.with_filler(
            "Đang tính lại báo giá, bạn chờ một chút nhé.",
            delay=0.8,
        ):
            try:
                quote = await self._quotes.estimate(
                    user_id=context.userdata.user_id,
                    app_session_id=context.userdata.app_session_id,
                    draft=draft,
                )
                draft.set_quote(quote)
                draft.request_confirmation()
            except ValueError:
                context.userdata.record_failure(
                    "QUOTE_UNAVAILABLE",
                    "Chưa thể tính lại báo giá từ thông tin mới.",
                    fallback_action="retry",
                )
                await self._commit(context)
                return None
            context.userdata.clear_failure()
            await self._commit(context)
            return quote

    def _persistence_unavailable(self, userdata: AloSMSessionData) -> bool:
        """Return True and record a handoff failure when session state is not durable.

        Quote and booking rows are written through their own repositories, while
        ``DatabaseVoiceStateStore.save`` is a no-op once persistence is disabled
        (restore timeout, ended session, or existing booking). Writing them anyway
        leaves rows that no session state references, so those writes fail closed.
        """

        if userdata.persistence_enabled:
            return False
        userdata.record_failure(
            "SESSION_RECOVERY_FAILED",
            "Phiên đặt xe chưa được lưu bền vững nên không thể tạo báo giá hoặc đặt chuyến.",
            retryable=False,
            fallback_action="handoff",
        )
        return True

    def _require_durable_state(self, context: RunContext[AloSMSessionData]) -> None:
        if self._persistence_unavailable(context.userdata):
            raise ToolError("SESSION_PERSISTENCE_UNAVAILABLE")

    async def _commit(self, context: RunContext[AloSMSessionData]) -> None:
        commit_started = time.perf_counter()
        state_started = time.perf_counter()
        try:
            await self._state_store.save(context.userdata)
        except VoiceStateConflictError as exc:
            logger.info(
                "[PERF-VOICE] stage=task.commit.state_store call_id=%s duration_ms=%.3f result=conflict",
                context.userdata.call_id,
                (time.perf_counter() - state_started) * 1000,
            )
            context.userdata.record_failure(
                "STATE_CONFLICT",
                "Phiên này vừa được cập nhật ở kết nối khác.",
                retryable=False,
                fallback_action="handoff",
            )
            await publish_booking_state(context.session)
            raise ToolError("STATE_CONFLICT") from exc
        logger.info(
            "[PERF-VOICE] stage=task.commit.state_store call_id=%s duration_ms=%.3f result=ok",
            context.userdata.call_id,
            (time.perf_counter() - state_started) * 1000,
        )
        await publish_booking_state(context.session)
        logger.info(
            "[PERF-VOICE] stage=task.commit.total call_id=%s duration_ms=%.3f result=ok",
            context.userdata.call_id,
            (time.perf_counter() - commit_started) * 1000,
        )

    @function_tool()
    async def search_place(
        self,
        context: RunContext[AloSMSessionData],
        target: BookingTarget,
        query: str,
    ) -> str:
        """Tìm địa điểm trong gazetteer demo từ lời nói của khách.

        Gọi sau khi khách cung cấp hoặc sửa điểm đón hay điểm đến. Tool lưu
        candidates vào booking draft. Nếu có một exact match hoặc alias duy
        nhất đáng tin cậy, tool có thể tự chọn; nếu booking đã đủ thông tin,
        tool đồng thời tính lại báo giá và trả về báo giá mới.

        Nếu có nhiều candidate, không tự chọn hoặc suy đoán: giao diện sẽ liệt
        kê các lựa chọn theo chiều dọc; chỉ nói số lượng kết quả và yêu cầu khách
        chọn theo số thứ tự, không đọc toàn bộ danh sách. Sau khi khách chọn, gọi
        select_place bằng place_id. Nếu không tìm
        thấy hoặc transcript có độ tin cậy thấp, yêu cầu khách nói lại hoặc
        nhập địa điểm.

        Không dùng để tính giá cho lộ trình thiếu dữ liệu, chọn loại xe, hoặc
        dùng place_id không có trong kết quả tìm kiếm hiện tại.

        Args:
            target: Trường cần cập nhật; chỉ dùng pickup cho điểm đón hoặc
                destination cho điểm đến.
            query: Các từ về địa điểm khách thực sự vừa nói; không tự thêm
                thông tin khách chưa cung cấp.

        Returns:
            JSON chứa candidates hoặc auto_selected. Có thể kèm quote_refreshed
            và hướng dẫn đọc báo giá mới; tìm thấy địa điểm không có nghĩa là
            đã tạo chuyến.
        """
        context.disallow_interruptions()

        # Validate query to prevent filler words and invalid single-word queries
        if not is_valid_place_query(query):
            context.userdata.record_failure(
                "PLACE_NOT_FOUND",
                f"Địa điểm '{query}' không hợp lệ.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            return f"Thông tin về {_target_label(target)} '{query}' không hợp lệ. Vui lòng nói rõ hơn hoặc nhập tay."

        latest = self._latest_user_message()
        confidence = latest.transcript_confidence if latest is not None else None
        context.userdata.last_asr_confidence = confidence
        candidates = self._places.search(query)
        if requires_location_clarification(
            latest,
            context.userdata.critical_confidence_threshold,
            candidates,
        ):
            context.userdata.record_failure(
                "ASR_LOW_CONFIDENCE",
                "Tổng đài chưa nghe rõ địa điểm quan trọng.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            return "ASR_LOW_CONFIDENCE: Hãy yêu cầu khách nói lại địa điểm hoặc nhập tay."

        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        draft.set_candidates(target, query, candidates)
        if not candidates:
            context.userdata.record_failure(
                "PLACE_NOT_FOUND",
                "Không tìm thấy địa điểm phù hợp.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            prompt = _next_required_prompt(draft)
            return "Không tìm thấy địa điểm trong dữ liệu demo. " + (
                prompt or "Hãy hỏi khách tên địa điểm khác hoặc rõ hơn."
            )
        if can_auto_select_place(candidates):
            selected = draft.select_place(target, candidates[0].place_id)
            refreshed_quote = (
                await self._refresh_quote_after_change(context)
                if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
                else None
            )
            if (
                draft.pickup is not None
                and draft.destination is not None
                and draft.vehicle_type is not None
                and refreshed_quote is None
            ):
                return "Đã cập nhật địa điểm nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
            context.userdata.clear_failure()
            if refreshed_quote is None:
                await self._commit(context)
            acknowledgement = f"Đã chọn {_target_label(target)} là {selected.display_name}."
            spoken_prompt = (
                _booking_confirmation_prompt(draft)
                if refreshed_quote is not None
                else _selection_followup(draft, target, selected) or acknowledgement
            )
            return json.dumps(
                {
                    "target": target,
                    "auto_selected": True,
                    "place_id": selected.place_id,
                    "display_name": selected.display_name,
                    "quote_refreshed": refreshed_quote is not None,
                    "spoken_prompt": spoken_prompt,
                    "instruction": (
                        "Đọc nguyên văn spoken_prompt, bắt đầu bằng xác nhận slot vừa chọn; "
                        "không bỏ qua xác nhận và không hỏi xác nhận candidate lần hai."
                    ),
                },
                ensure_ascii=False,
            )
        context.userdata.clear_failure()
        await self._commit(context)
        return json.dumps(
            {
                "target": target,
                "candidates": [candidate.model_dump() for candidate in candidates],
                "spoken_prompt": _next_required_prompt(draft),
                "instruction": (
                    "Đọc nguyên văn spoken_prompt; không đọc tên hay địa chỉ candidates. "
                    "Danh sách đã được gửi riêng tới giao diện."
                ),
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def select_place(
        self,
        context: RunContext[AloSMSessionData],
        target: BookingTarget,
        place_id: str,
    ) -> str:
        """Chọn và ghi nhận một candidate từ kết quả tìm kiếm hiện tại.

        Chỉ gọi sau khi search_place trả về nhiều candidate và khách đã chọn
        hoặc xác nhận một candidate. place_id phải lấy nguyên văn từ kết quả
        search_place gần nhất cho cùng target; không tự tạo, đoán, dịch hoặc
        dùng place_id cũ.

        Tool cập nhật booking draft. Khi pickup, destination và vehicle_type
        đã đủ, tool tự tính lại báo giá và làm mất hiệu lực báo giá cũ. Phải
        đọc giá mới, không dùng lại giá trước đó. Nếu chưa có candidate, gọi
        search_place trước.

        Args:
            target: Trường địa điểm cần chọn; chỉ dùng pickup hoặc destination.
            place_id: Mã chính xác do search_place trả về cho target hiện tại.

        Returns:
            Thông báo địa điểm đã chọn, có thể kèm báo giá mới. Tool không xác
            nhận khách đặt xe và không tạo booking.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        try:
            selected = draft.select_place(target, place_id)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        refreshed_quote = (
            await self._refresh_quote_after_change(context)
            if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
            else None
        )
        if (
            draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
            and refreshed_quote is None
        ):
            return "Đã xác nhận địa điểm nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
        context.userdata.clear_failure()
        if refreshed_quote is None:
            await self._commit(context)
        acknowledgement = f"Đã chọn {_target_label(target)} là {selected.display_name}."
        if refreshed_quote is not None:
            return _booking_confirmation_prompt(draft)
        return _selection_followup(draft, target, selected) or acknowledgement

    @function_tool()
    async def set_vehicle_type(
        self,
        context: RunContext[AloSMSessionData],
        vehicle_type: VehicleType,
    ) -> str:
        """Cập nhật loại xe mà khách đã chọn trong booking draft.

        Chỉ gọi khi khách nói rõ loại xe thuộc danh mục được hỗ trợ. Nếu pickup
        và destination đã có, tool tính lại báo giá theo loại xe mới và làm mất
        hiệu lực báo giá cũ. Không tự đọc mã enum hoặc tự tính giá.

        Không gọi khi khách chỉ hỏi các loại xe; Supervisor sẽ gọi
        get_vehicle_options. Không tự chọn xe thay khách và không coi việc chọn
        xe là xác nhận đặt chuyến.

        Args:
            vehicle_type: Một trong MOTORBIKE, CAR_4, CAR_7 hoặc LUXURY; truyền
                đúng enum, không truyền tên hiển thị tự do.

        Returns:
            Thông báo loại xe đã chọn, có thể kèm báo giá mới hoặc hướng dẫn
            tiếp tục thu thập dữ liệu nếu chưa đủ điều kiện báo giá.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        draft.set_vehicle_type(vehicle_type)
        refreshed_quote = (
            await self._refresh_quote_after_change(context)
            if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
            else None
        )
        if (
            draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
            and refreshed_quote is None
        ):
            return "Đã cập nhật loại xe nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
        context.userdata.clear_failure()
        if refreshed_quote is None:
            await self._commit(context)
        acknowledgement = f"Đã chọn loại xe là {vehicle_spoken_label(vehicle_type)}."
        if refreshed_quote is not None:
            return _booking_confirmation_prompt(draft)
        return _vehicle_followup(draft, vehicle_type) or acknowledgement

    @function_tool()
    async def mark_vehicle_needs_clarification(
        self,
        context: RunContext[AloSMSessionData],
        query: str,
    ) -> str:
        """Đánh dấu mô tả loại xe đã được nói nhưng chưa ánh xạ chắc chắn.

        Args:
            query: Nguyên văn phần mô tả loại xe mà khách vừa cung cấp.
        """

        context.disallow_interruptions()
        try:
            self._draft(context).mark_vehicle_needs_clarification(query)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        draft = self._draft(context)
        return json.dumps(
            {
                "message": "Loại xe cần được làm rõ.",
                "supported_vehicle_types": ["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"],
                "next_required_field": draft.next_required_field(),
                "spoken_prompt": _next_required_prompt(draft),
                "instruction": "Đọc nguyên văn spoken_prompt và tuân thủ thứ tự slot.",
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def estimate_fare(self, context: RunContext[AloSMSessionData]) -> str:
        """Tính báo giá cho booking draft đủ thông tin và yêu cầu xác nhận.

        Chỉ gọi khi draft có pickup, destination và vehicle_type hợp lệ. Tool
        tạo hoặc dùng lại báo giá phù hợp, chuyển draft sang awaiting
        confirmation, rồi trả về prompt đọc lại điểm đón, điểm đến, loại xe và
        câu xác nhận được khuyến nghị.

        Không gọi khi còn thiếu trường; hãy dùng search_place, select_place
        hoặc set_vehicle_type. Không tự tính, làm tròn hay đoán giá/ETA. Báo
        giá không có nghĩa là chuyến đã tạo và không thay thế xác nhận rõ ràng.

        Returns:
            Prompt hướng dẫn khách xác nhận riêng, không gộp yêu cầu đổi slot
            hoặc yêu cầu thêm cho tài xế vào cùng lượt xác nhận.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        if (
            draft.quote is not None
            and draft.confirmation_status == "awaiting"
            and draft.confirmation_fingerprint == draft.quote.fingerprint
        ):
            return _booking_confirmation_prompt(draft)
        self._require_durable_state(context)
        try:
            quote = await self._quotes.estimate(
                user_id=context.userdata.user_id,
                app_session_id=context.userdata.app_session_id,
                draft=draft,
            )
            draft.set_quote(quote)
            # Awaiting-confirmation is a business invariant, not an optional
            # second LLM tool choice. Keeping quote creation and confirmation
            # preparation atomic prevents a valid spoken confirmation from
            # failing when the model narrates the quote without calling another
            # tool first.
            draft.request_confirmation()
        except ValueError as exc:
            context.userdata.record_failure(
                "QUOTE_UNAVAILABLE",
                "Chưa thể tạo báo giá từ thông tin hiện tại.",
                fallback_action="retry",
            )
            await self._commit(context)
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        return _booking_confirmation_prompt(draft)

    @function_tool()
    async def confirm_booking(self, context: RunContext[AloSMSessionData]) -> str:
        """Ghi nhận xác nhận đặt chuyến rõ ràng từ câu mới nhất của khách.

        Chỉ gọi sau khi khách đã được báo đầy đủ thông tin và câu mới nhất có
        ít nhất bốn từ, đồng thời thể hiện rõ ý định xác nhận đặt xe. Lỗi ASR
        đã biết “đập xe” được sửa deterministic trước khi phân loại.

        Yêu cầu đổi slot và yêu cầu thêm cho tài xế được ưu tiên trước
        confirmation. Không gọi cho câu hỏi về giá hoặc câu ngắn, mơ hồ
        hoặc sự đồng ý mơ hồ không nói rõ việc đặt chuyến. Tool này chỉ ghi
        nhận confirmation, chưa tạo booking. Nếu thành công, bắt buộc gọi
        create_booking.

        Returns:
            Thông báo xác nhận đã ghi nhận và hướng dẫn gọi create_booking.
            Nếu điều kiện chưa đúng, tool báo lỗi và không được coi booking đã
            xác nhận.
        """
        context.disallow_interruptions()
        latest = self._latest_user_message()
        latest_user_text = latest.text_content if latest is not None else ""
        draft = self._draft(context)
        if has_booking_change_intent(draft, latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_REQUESTS_BOOKING_CHANGE")
        if has_additional_driver_request(latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_CONTAINS_ADDITIONAL_DRIVER_REQUEST")
        if not is_explicit_confirmation(latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_IS_NOT_EXPLICIT_BOOKING_CONFIRMATION")
        existing_booking = draft.booking
        if existing_booking is not None and existing_booking.status != "CANCELLED":
            return f"Chuyến xe đã được đặt thành công với mã {existing_booking.booking_id}. Không tạo thêm chuyến mới."
        if draft.confirmation_status == "confirmed":
            if draft.quote is None or draft.confirmation_fingerprint != draft.quote.fingerprint:
                raise ToolError("BOOKING_CONTEXT_CHANGED")
            context.userdata.clear_failure()
            return "Khách đã xác nhận rõ ràng; có thể gọi create_booking."
        try:
            draft.confirm()
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        return "Khách đã xác nhận rõ ràng; có thể gọi create_booking."

    @function_tool(on_duplicate="confirm")
    async def create_booking(self, context: RunContext[AloSMSessionData]) -> None:
        """Tạo booking demo sau khi draft đã được xác nhận hợp lệ.

        Chỉ gọi sau khi confirm_booking thành công trong cùng quy trình và
        draft có pickup, destination, vehicle_type cùng báo giá hợp lệ. Đây là
        thao tác ghi dữ liệu cuối cùng: không gọi để xem trước giá, khi khách
        mới đồng ý mơ hồ, hoặc để lặp lại một kết quả không xác định.

        Tool idempotent theo cơ chế duplicate của LiveKit. Khi thành công,
        BookingTask hoàn tất với BookingOutcome status=created; kết quả trực
        tiếp là None và Supervisor nhận outcome chứa booking_id để thông báo.
        Nếu lỗi không xác định, không tự tạo chuyến lần nữa.

        Returns:
            Không trả nội dung hội thoại trực tiếp khi thành công; việc thông
            báo dựa trên BookingOutcome do task trả về.
        """
        # A confirmed write must finish deterministically even if the caller speaks
        # while this very short demo operation is being committed.
        context.disallow_interruptions()
        draft = self._draft(context)
        existing_booking = draft.booking
        if existing_booking is None or existing_booking.status == "CANCELLED":
            self._require_durable_state(context)
        async with context.with_filler(
            "Đang hoàn tất đặt chuyến, bạn chờ một chút nhé.",
            delay=0.8,
        ):
            try:
                booking = await self._bookings.create(
                    user_id=context.userdata.user_id,
                    app_session_id=context.userdata.app_session_id,
                    draft=draft,
                )
                draft.set_booking(booking)
                context.userdata.lifecycle_status = "completed"
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            except Exception as exc:
                logger.exception("failed to create booking handoff session=%s", context.userdata.app_session_id)
                context.userdata.record_failure(
                    "BOOKING_RESULT_UNKNOWN",
                    "Chưa xác định được kết quả tạo chuyến; không tự động tạo lại.",
                    retryable=False,
                    fallback_action="handoff",
                )
                await self._commit(context)
                raise ToolError("BOOKING_RESULT_UNKNOWN") from exc
            context.userdata.clear_failure()
            context.userdata.post_booking_support = PostBookingSupportState.for_booking(booking)
            await self._commit(context)
        outcome = BookingOutcome(
            status="created",
            booking=booking,
            message=post_booking_menu_message(
                booking.booking_id,
                booking.estimated_fare,
                booking.currency,
            ),
        )
        if not self.done():
            self.complete(outcome)
        return None


__all__ = [
    "BookingChangeToken",
    "BookingOutcome",
    "BookingTask",
    "HandoffHandler",
    "OrdinalReselectionAction",
    "_ADDITIONAL_REQUEST_MARKERS",
    "_ALLOWED_CONFIRMATION_PREFIX_TOKENS",
    "_ALLOWED_CONFIRMATION_SUFFIX_TOKENS",
    "_ASR_CUTOFF_FRAGMENT_PATTERN",
    "_BARGE_IN_PREFIX_PATTERN",
    "_CANDIDATE_NUMBER_TOKENS",
    "_CHANGE_CUE",
    "_CHANGE_FIELD",
    "_CHANGE_FIELD_TARGETS",
    "_CHANGE_LINKS",
    "_CHANGE_PATTERNS",
    "_CONFIRMATION_CORE_PHRASES",
    "_CONTEXT_CHANGE_CUE_TOKEN_SEQUENCES",
    "_CONTEXT_CHANGE_LINK_TOKEN_SEQUENCES",
    "_CONTRAST_NEGATION_TOKENS",
    "_CONTRAST_REPLACEMENT_TOKENS",
    "_INVALID_LABELED_PLACE_VALUES",
    "_LABELED_PLACE_FIELD",
    "_LABELED_PLACE_PATTERN",
    "_LABELED_PLACE_VALUE_PREFIXES",
    "_LEADING_CANDIDATE_SELECTION",
    "_LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS",
    "_MAX_CHANGE_ENTITY_CHARS",
    "_MAX_CHANGE_ENTITY_TOKENS",
    "_MAX_ROUTE_TRANSCRIPT_CHARS",
    "_MIN_BOOKING_CONFIRMATION_WORDS",
    "_ORDINAL_MENTION_PATTERN",
    "_ORDINAL_RESELECTION_WINDOW_SECONDS",
    "_PERSISTENCE_UNAVAILABLE_SPOKEN",
    "_REQUIRED_BOOKING_CONFIRMATION_PHRASE",
    "_RESELECTION_CONFIRMATIONS",
    "_RESELECTION_CUE_PATTERN",
    "_ROUTE_DESTINATION_MARKERS",
    "_ROUTE_END_MARKERS",
    "_ROUTE_START_MARKERS",
    "_SHORT_CANDIDATE_SELECTION",
    "_SPOKEN_FILLER_PATTERN",
    "_TRAILING_ACTION_TOKEN_PREFIXES",
    "_TRAILING_CONNECTOR_TOKEN_SEQUENCES",
    "_TRAILING_POLITE_SUFFIX_TOKEN_SEQUENCES",
    "_TRAILING_REMARK_TOKEN_PREFIXES",
    "_VEHICLE_SURFACES",
    "_acknowledgement_followup",
    "_booking_confirmation_prompt",
    "_candidate_clarification_prompt",
    "_candidate_for_ordinal",
    "_candidate_surfaces",
    "_clean_booking_change_transcript",
    "_clean_labeled_place_value",
    "_confirmation_core_span",
    "_consume_change_link",
    "_current_booking_surface_field",
    "_find_token_sequence",
    "_first_marker",
    "_next_required_prompt",
    "_normalize_change_field",
    "_normalize_confirmation",
    "_selection_followup",
    "_surface_is_negated",
    "_target_label",
    "_tokens_start_with",
    "_tokens_start_with_any",
    "_trim_trailing_non_entity_clause",
    "_vehicle_followup",
    "can_auto_select_place",
    "extract_complete_route",
    "extract_contextual_booking_change",
    "extract_explicit_booking_change",
    "extract_labeled_booking_places",
    "extract_vehicle_type",
    "grounded_candidate_reselection",
    "grounded_named_place_selection",
    "grounded_ordinal_selection",
    "grounded_ordinal_selection_in_labeled_turn",
    "grounded_vehicle_selection",
    "has_additional_driver_request",
    "has_booking_change_intent",
    "is_booking_abandonment_request",
    "is_candidate_reselection_confirmation",
    "is_explicit_confirmation",
    "logger",
    "requires_location_clarification",
    "seed_complete_booking_turn",
]
