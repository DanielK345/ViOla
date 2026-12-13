"""LiveKit ``AgentTask`` implementing AloSM's native booking happy path."""

from __future__ import annotations

import asyncio
import json
import logging

from livekit.agents import AgentTask, RunContext, StopResponse, function_tool, llm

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
from src.core.domain.types import BookingField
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
    VoiceStateStore,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.tasks.booking_parts.booking_tools import BookingCommitToolsMixin
from src.voice_agent.tasks.booking_parts.slot_tools import BookingSlotToolsMixin
from src.voice_agent.tasks.booking_parts.support import BookingTaskSupportMixin
from src.voice_agent.tasks.booking_parts.turn_handlers import BookingTurnHandlersMixin
from src.voice_agent.tasks.booking_types import (
    _LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS,
    _PERSISTENCE_UNAVAILABLE_SPOKEN,
    BookingChangeToken,
    BookingOutcome,
    HandoffHandler,
    requires_location_clarification,
)
from src.voice_agent.tools import (
    BookingToolsService,
    PlaceToolsService,
    QuoteToolsService,
)
from src.voice_agent.transcript_rewrite import TranscriptRewriter, rewrite_livekit_user_turn

logger = logging.getLogger(__name__)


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


class BookingTask(
    BookingTaskSupportMixin,
    BookingTurnHandlersMixin,
    BookingSlotToolsMixin,
    BookingCommitToolsMixin,
    AgentTask[BookingOutcome],
):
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
