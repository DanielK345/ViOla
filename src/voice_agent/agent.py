"""The single ViOla agent used by the LiveKit-native runtime."""

import logging

from livekit.agents import Agent, StopResponse, function_tool, llm

from src.backend.services.knowledge_service import KnowledgeService
from src.backend.services.pricing_service import PricingService
from src.voice_agent.agent_tools.cancel import CancelToolsMixin
from src.voice_agent.agent_tools.handoff import HandoffToolsMixin
from src.voice_agent.agent_tools.post_booking import PostBookingToolsMixin
from src.voice_agent.agent_tools.status import StatusToolsMixin
from src.voice_agent.booking_core.agent_mixin import CoreTurnMixin
from src.voice_agent.booking_core.factory import CoreFactory
from src.voice_agent.persistence import EphemeralVoiceStateStore, VoiceStateConflictError, VoiceStateStore
from src.voice_agent.safety import SafetyClassifier
from src.voice_agent.session_data import (
    AloSMSessionData,
    PostBookingSupportState,
    post_booking_menu_message,
)
from src.voice_agent.state_sync import publish_booking_state
from src.voice_agent.tasks import BookingTask
from src.voice_agent.tasks.booking import seed_complete_booking_turn
from src.voice_agent.tools.bookings import BookingToolsService
from src.voice_agent.tools.handoffs import HandoffToolsService
from src.voice_agent.tools.places import PlaceToolsService
from src.voice_agent.transcript_rewrite import TranscriptRewriter, rewrite_livekit_user_turn

logger = logging.getLogger(__name__)


class AloSMAgent(CoreTurnMixin, HandoffToolsMixin, CancelToolsMixin, PostBookingToolsMixin, StatusToolsMixin, Agent):
    """Single call-level persona; scoped business flows run as AgentTasks."""

    def __init__(
        self,
        *,
        state_store: VoiceStateStore | None = None,
        session_data: AloSMSessionData | None = None,
        knowledge_service: KnowledgeService | None = None,
        pricing_service: PricingService | None = None,
        bookings: BookingToolsService | None = None,
        places: PlaceToolsService | None = None,
        handoffs: HandoffToolsService | None = None,
        safety_classifier: SafetyClassifier | None = None,
        transcript_rewriter: TranscriptRewriter | None = None,
        core_factory: CoreFactory | None = None,
    ) -> None:
        self._core_factory = core_factory
        self._state_store = state_store or EphemeralVoiceStateStore()
        self._session_data = session_data
        self._safety_classifier = safety_classifier or SafetyClassifier()
        self._handoffs = handoffs or HandoffToolsService(safety_classifier=self._safety_classifier)
        self._bookings = bookings or BookingToolsService()
        self._places = places or PlaceToolsService()
        self._transcript_rewriter = transcript_rewriter
        self._handoff_wait_started = False
        # These catalogs are local, validated and cached.  They are injected so
        # the LiveKit process can preload them once instead of reading files on
        # every call or every turn.
        self._knowledge_service = knowledge_service or KnowledgeService()
        self._pricing_service = pricing_service or PricingService()
        recovered_context = ""
        if session_data is not None and session_data.recovered:
            recovered_context = (
                " Trạng thái nghiệp vụ đã khôi phục từ hệ thống: "
                f"{session_data.booking_draft.conversation_summary()}. "
                "Dùng trạng thái này khi khách hỏi lại hoặc muốn tiếp tục; không nói rằng không có lịch sử."
            )
        super().__init__(
            instructions=(
                "Bạn là tổng đài viên giọng nói ViOla nói tiếng Việt. "
                "Trả lời tự nhiên, lịch sự và ngắn gọn, thường không quá hai câu. "
                "Luôn dùng từ ngữ phù hợp để đọc thành tiếng: gọi khách là bạn hoặc quý khách; "
                "không dùng dấu gạch chéo, chữ viết tắt hay mã enum trong câu trả lời. "
                "Khi khách muốn đặt xe, phải gọi start_booking và để BookingTask thu thập, "
                "xác nhận, báo giá và tạo booking demo. Không tự bịa địa chỉ, giá, ETA hoặc mã chuyến. "
                "Mọi câu hỏi về trạng thái đặt xe, đặt thành công hay mã chuyến đều phải gọi "
                "get_booking_status trước khi trả lời. Chỉ được nói đã đặt thành công khi kết quả tool "
                "có booking_id; nếu booking_id là null thì phải nói chuyến chưa được tạo. "
                "Sau khi chuyến đã tạo, cung cấp đúng menu hỗ trợ trong kết quả BookingTask. "
                "Nếu khách chọn một, hãy hỏi nội dung cần gửi rồi gọi send_driver_request; không tự bịa yêu cầu. "
                "Nếu khách chọn hai, hỏi khách muốn mô phỏng theo dõi sau bao nhiêu phút rồi gọi track_booking. "
                "Nếu khách chọn ba, gọi cancel_booking với quy trình xác nhận hủy hiện có. "
                "Nếu khách nói không cần hỗ trợ thêm, kết thúc hoặc dừng cuộc gọi, gọi finish_customer_service "
                "để giao diện hiện đánh giá; không tự kết thúc phiên đăng nhập. "
                "Khi khách yêu cầu gặp tổng đài viên thật, gọi request_handoff; sau đó không trả lời thêm vì hệ thống sẽ chờ người thật vào phòng. "
                "Khi khách yêu cầu hủy chuyến đã tạo, gọi cancel_booking với confirmation_decision=request. Tool sẽ phát tín hiệu để giao diện hiển thị nút xác nhận. Sau khi khách chọn hoặc nói xác nhận, gọi lại cancel_booking với confirmation_decision=confirm; nếu khách từ chối, dùng confirmation_decision=decline. Chỉ được nói đã hủy khi tool trả về cancelled=true. Nếu khách dừng một booking draft chưa tạo chuyến, BookingTask sẽ trả về trạng thái abandoned. "
                "Khi khách hỏi chính sách, hành lý, phí hoặc điều kiện dịch vụ, gọi search_knowledge; "
                "khi khách hỏi các loại xe, gọi get_vehicle_options. Chỉ đọc thông tin mà tool trả về, "
                "kèm nguồn hoặc phiên bản khi phù hợp; không tự bịa hoặc dùng RAG cho báo giá một lộ trình. "
                "Ngoài các capability trên, nói rõ nếu năng lực chưa được tích hợp." + recovered_context
            )
        )

    @function_tool()
    async def start_booking(self) -> str:
        """Bắt đầu hoặc tiếp tục quy trình đặt xe trong cuộc gọi hiện tại.

        Gọi khi khách muốn đặt xe hoặc tiếp tục booking draft dang dở. Tool
        chuyển quyền tạm thời cho BookingTask để thu thập địa điểm, loại xe,
        báo giá, xác nhận và tạo chuyến.

        Không gọi để kiểm tra trạng thái chuyến, hỏi danh sách loại xe, hỏi
        chính sách, hủy chuyến đã tạo hoặc yêu cầu gặp tổng đài viên. Không tự
        suy đoán đã đặt thành công; chỉ thông báo thành công khi kết quả có
        booking_id. Nếu task trả về abandoned, thông báo rằng yêu cầu đã dừng
        và không có chuyến mới.
        """
        if self._session_data is not None and self._session_data.handoff is not None:
            if self._session_data.handoff.status in {"pending", "accepted", "connected"}:
                return "Đang chờ tổng đài viên nhận cuộc gọi; không được tiếp tục đặt xe."
        if self._session_data is not None:
            existing_booking = self._session_data.booking_draft.booking
            if existing_booking is not None and existing_booking.status != "CANCELLED":
                if self._session_data.post_booking_support is None:
                    self._session_data.post_booking_support = PostBookingSupportState.for_booking(existing_booking)
                    await self._state_store.save(self._session_data)
                return post_booking_menu_message(
                    existing_booking.booking_id,
                    existing_booking.estimated_fare,
                    existing_booking.currency,
                )
        if self._core_drives():
            # The conversation engine owns the booking; a second collector here would fork the state.
            return "Hệ thống đang tự thu thập thông tin đặt xe. Hãy hỏi khách điểm đón và điểm đến."
        # LiveKit recommends carrying conversation history into a task while
        # excluding the parent instructions, so the focused task prompt remains
        # small and authoritative.
        task_context = self.chat_ctx.copy(exclude_instructions=True)
        outcome = await BookingTask(
            chat_ctx=task_context,
            state_store=self._state_store,
            handoff_handler=self._create_handoff,
            session_data=self._session_data,
            transcript_rewriter=self._transcript_rewriter,
        )
        if outcome.status == "needs_handoff":
            current = self._session_data.handoff if self._session_data is not None else None
            if current is not None and current.status in {"pending", "accepted", "connected"}:
                self._enter_handoff_wait()
                raise StopResponse()
            handoff_result = await self._create_handoff(outcome.reason or outcome.message)
            if self._handoff_is_active(handoff_result):
                self._enter_handoff_wait()
                raise StopResponse()
            return handoff_result
        return outcome.message

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        if self._session_data is not None and not self._core_drives():
            await rewrite_livekit_user_turn(
                rewriter=self._transcript_rewriter,
                userdata=self._session_data,
                turn_ctx=turn_ctx,
                new_message=new_message,
            )

        # Stop this turn before the LLM can add a second AI reply after a handoff.
        current = self._session_data.handoff if self._session_data is not None else None
        if current is not None and current.status in {"pending", "accepted", "connected"}:
            # One exception: while the request is only *waiting*, the engine hears the turn so a customer
            # can say "thôi không cần tổng đài nữa" and carry on. It ignores everything else.
            if current.status == "pending" and self._core_drives() and not self._handoff_wait_started:
                await self.run_core_turn(
                    new_message.text_content or "",
                    _recognizer_confidence(getattr(new_message, "transcript_confidence", None)),
                )
            raise StopResponse()

        # The parent sees the first booking utterance before BookingTask owns the
        # conversation. Seed every explicit slot now so one user turn produces
        # one coherent red/yellow/green state projection in the UI.
        userdata = self._session_data
        if userdata is not None and not self._core_drives() and seed_complete_booking_turn(
            userdata.booking_draft,
            self._places,
            new_message.text_content or "",
        ):
            userdata.clear_failure()
            logger.info(
                "Parent booking turn seeded session=%s statuses=%s labels=%s",
                userdata.app_session_id,
                userdata.booking_draft.slot_statuses(),
                userdata.booking_draft.slot_labels(),
            )
            try:
                await self._state_store.save(userdata)
            except VoiceStateConflictError:
                userdata.record_failure(
                    "STATE_CONFLICT",
                    "Phiên này vừa được cập nhật ở kết nối khác.",
                    retryable=False,
                    fallback_action="handoff",
                )
                await publish_booking_state(self.session)
                raise StopResponse() from None
            await publish_booking_state(self.session)
        user_text = new_message.text_content or ""
        if self._safety_classifier.assess(user_text).is_emergency:
            safety_acknowledgement = self.session.say(
                self._safety_classifier.emergency_guidance(),
                allow_interruptions=False,
            )
            result = await self._create_handoff(user_text)
            if self._handoff_is_active(result):
                self._enter_handoff_wait(acknowledgement_handle=safety_acknowledgement)
            raise StopResponse()
        confidence = _recognizer_confidence(getattr(new_message, "transcript_confidence", None))
        if await self.run_core_turn(user_text, confidence):
            raise StopResponse()
        self.observe_shadow_turn(user_text, confidence)


def _recognizer_confidence(value: float | None) -> float | None:
    """LiveKit reports 0.0 when the recognizer gives no score (Blaze, ElevenLabs Scribe realtime).

    Passing that on would read every turn as 0% sure and trip the repeat/handoff guard, so
    "no score" stays ``None``. A real recognizer never reports an exact zero for a transcript.
    """
    return value if value is not None and value > 0.0 else None
