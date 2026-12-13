"""Request the initial greeting once the session is ready."""

from __future__ import annotations

from livekit.agents import (
    AgentSession,
)

from src.voice_agent.session_data import AloSMSessionData


def request_initial_greeting(
    session: AgentSession[AloSMSessionData],
    *,
    recovered: bool,
) -> None:
    """Schedule a native greeting without an unnecessary LLM turn for new calls."""

    if recovered:
        session.generate_reply(
            instructions=(
                "Nói ngắn gọn rằng đã khôi phục yêu cầu đặt xe trước đó. Tóm tắt đúng trạng thái này: "
                f"{session.userdata.booking_draft.conversation_summary()}. "
                "Sau đó hỏi khách có muốn tiếp tục không."
            ),
            allow_interruptions=True,
        )
        return

    session.say(
        "Chào bạn, tôi là tổng đài viên AloSM. Bạn vui lòng cho biết yêu cầu đặt xe của mình nhé?",
        allow_interruptions=True,
    )
