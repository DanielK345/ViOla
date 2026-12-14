"""Customer-facing Vietnamese copy.

One module so wording can be reviewed without reading control flow, and so a
change to what the agent says never means editing a state transition
(``AGENTS.md``: Vietnamese for customer-facing copy, English for identifiers).
"""

from __future__ import annotations

from src.core.engine.domain import RideSchedule, ScheduleKind

GREETING = "AloSM xin nghe. Anh chị cần đặt xe đi đâu ạ?"

ASK_PICKUP = "Anh chị cho em biết điểm đón ở đâu ạ?"
ASK_DESTINATION = "Anh chị muốn đi đến đâu ạ?"
ASK_VEHICLE = "Anh chị đi xe 4 chỗ hay 7 chỗ ạ?"
ASK_SCHEDULE = "Anh chị đi luôn bây giờ hay hẹn giờ đón ạ?"

#: Asking again is not saying the same thing again. Each attempt narrows the
#: question or offers a way out, because a caller who did not understand the
#: first phrasing will not understand it repeated — and hearing one sentence
#: three times word for word is what makes an agent sound like a recording.
_ASK_INTENT = (
    # Open and warm. Reaches a caller who simply opened with "xin chào", with
    # no need to detect a greeting: it reads as a reply to one either way.
    "Dạ, AloSM nghe đây ạ. Anh chị cần đặt xe đi đâu ạ?",
    # Narrower: name what AloSM actually does (scope guard — booking and
    # fare-quote only; trip status is not supported).
    "Anh chị cần đặt xe hay hỏi giá cước ạ?",
    # Concrete, and a way out that does not depend on being understood.
    "Anh chị nói giúp em theo mẫu này nhé: “đặt xe từ Hồ Gươm đến Times City”. "
    "Hoặc anh chị gõ trực tiếp trên màn hình cũng được ạ.",
)


def ask_intent(attempt: int = 0) -> str:
    """What to ask when AloSM does not know yet what the customer wants."""
    return _ASK_INTENT[min(max(attempt, 0), len(_ASK_INTENT) - 1)]


_NOT_UNDERSTOOD = (
    "Dạ xin lỗi, em nghe chưa rõ. Anh chị nói lại giúp em được không ạ?",
    # Something actionable rather than the same apology.
    "Dạ xin lỗi anh chị, đường truyền hơi khó nghe. Anh chị nói chậm hơn một chút giúp em ạ.",
    # The last ask before the operator. Be transparent about the uncertainty
    # (confidence awareness, ``docs/specs/10-security.md``): a caller who
    # still cannot get through deserves to be told the agent is not sure,
    # not to hear the same apology a third time.
    "Dạ xin lỗi, em không chắc chắn đã nghe đúng. Anh chị gõ giúp em trên màn hình, "
    "hoặc em chuyển sang tổng đài viên để chắc chắn nhé?",
)


def not_understood(attempt: int = 0) -> str:
    """What to say when the recognizer's confidence is too low to act on."""
    return _NOT_UNDERSTOOD[min(max(attempt, 0), len(_NOT_UNDERSTOOD) - 1)]


#: Scope guard (``docs/specs/10-security.md`` §scope guard): a request outside
#: ride-booking and fare-quote is refused outright. Fixed message — the agent
#: never tries to answer it, and the customer can always rephrase or ask for a
#: human explicitly.
SCOPE_REFUSAL = "Dạ xin lỗi, em chỉ hỗ trợ đặt xe và hỏi giá cước thôi ạ. Anh chị cần gì thêm ạ?"

#: «AloSM là ai» / «AloSM làm được gì» — the one out-of-scope question the
#: agent is better placed to answer than a human operator, so it gets an answer
#: rather than :data:`SCOPE_REFUSAL`.
#:
#: Third person and "dạ … ạ", which is the warm register the greeting already
#: uses. These two lines name AloSM instead of using a pronoun at all, which is
#: why they read the same before and after the module moved from "tôi" to "em":
#: an introduction is the one place where saying the name is warmer than any
#: pronoun would be.
#:
#: Neither line ends with a question of its own. The machine says the intro and
#: then repeats whatever it had just asked (``machine._introduce``), so a
#: customer who asks this in the middle of a booking lands back on the real
#: question instead of being asked again where they are going.
SELF_INTRO_IDENTITY = (
    "Dạ, AloSM là trợ lý đặt xe siêu dễ thương bằng giọng nói ạ. "
    "Anh chị cứ nói chuyện tự nhiên, AloSM nghe và đặt xe giúp mình luôn ạ, "
)
SELF_INTRO_CAPABILITY = (
    "Dạ, AloSM đặt xe và tính giá cước giúp anh chị ạ. Anh chị cần nói 1 câu tự nhiên là AloSM hiểu ngay ạ."
)

#: Said only when an address lookup is slow enough that the customer would
#: otherwise be listening to nothing. It is not filler for its own sake — a
#: measured call spent 6.5 s inside two lookups, and the caller heard silence
#: for all of it.
LOOKING_UP_ADDRESS = "Dạ, anh chị chờ em một chút để tra địa chỉ ạ."

#: Said *before* the handoff when a service the booking depends on has failed.
#: ``machine._escalate`` already promises an operator; what was missing is why.
#: A caller who has just read out an address and is transferred without a word
#: assumes AloSM did not hear them, and starts the whole call over with the
#: human — the one outcome the handoff summary exists to prevent.
#:
#: None of these name the supplier. "Goong đang lỗi" is nothing the customer
#: can act on, and it puts a vendor's name into a sentence they may well repeat
#: to the operator. "Hệ thống của em" is both truer from where they sit and
#: the version that survives changing map providers.
#:
#: Each is followed by :data:`HANDOFF_HOLD`, so the pair reads as one reply:
#: what went wrong, then what happens next.
ADDRESS_LOOKUP_DOWN = "Dạ xin lỗi anh chị, hệ thống tra địa chỉ của em đang trục trặc nên em chưa tìm được điểm này."
FARE_LOOKUP_DOWN = "Dạ xin lỗi anh chị, hệ thống tính giá của em đang trục trặc nên em chưa báo được giá chuyến này."
#: Recognition is the one outage the customer can otherwise mistake for being
#: ignored: they keep talking into a microphone nobody is listening to. Said
#: over TTS, which is a different upstream and usually still alive.
RECOGNITION_DOWN = "Dạ xin lỗi anh chị, đường truyền đang trục trặc nên em không nghe được nữa."

#: Said when the same request has failed three times. A question, not a
#: transfer: forcing a person on a customer who may just be one phrase away from
#: success is the failure this replaces. The second sentence leaves the way back
#: open, so "no" is never a dead end.
HANDOFF_OFFER = (
    "Dạ xin lỗi anh chị, em chưa xử lý được yêu cầu này. "
    "Anh chị có muốn em chuyển cho tổng đài viên hỗ trợ không ạ? Hoặc anh chị cứ nói lại, em sẽ thử thêm."
)
#: The offer heard badly. Re-asked, never counted as another failure.
HANDOFF_OFFER_REASK = "Dạ em nghe chưa rõ. Anh chị có muốn em chuyển cho tổng đài viên không ạ?"
HANDOFF_OFFER_DECLINED = "Dạ vâng, mình thử lại nhé."
#: What the transcript shows for the two buttons, as the spoken answers would.
CHOSE_HANDOFF = "Tôi muốn chuyển cho tổng đài viên."
CHOSE_RETRY = "Tôi muốn thử lại."
#: The customer went back to the assistant while waiting for an operator.
RESUMED_FROM_HANDOFF = "Dạ vâng, em đã hủy yêu cầu chuyển tổng đài. Mình tiếp tục nhé."
RESUME_TAKEN = "Dạ tổng đài viên đã nhận cuộc gọi của anh chị rồi nên em không hủy được ạ."
RESUME_UNAVAILABLE = "Dạ em chưa hủy được yêu cầu chuyển tổng đài lúc này, anh chị thử lại giúp em ạ."

HANDOFF_STARTING = "Đang chuyển cuộc gọi cho tổng đài viên."
#: Said the moment the customer asks for a human, before the queue write.
#: A caller who has just asked for a person and hears nothing assumes the
#: line is dead — the acknowledgement is the point, so it cannot wait for
#: a round-trip to finish.
HANDOFF_HOLD = "Anh chị đợi chút, em đang kết nối với tổng đài viên."
HANDOFF_FAILED = "Dạ xin lỗi, hiện chưa nối được tổng đài viên. Anh chị vui lòng gọi lại sau."
#: Said instead of :data:`HANDOFF_HOLD` when no operator is free to answer —
#: nobody has a console open, or everyone who does has pressed «Tạm nghỉ».
#:
#: "Đang kết nối với tổng đài viên" would be a promise nobody is in a position
#: to keep, and the caller would hold the line for a pickup that is not coming.
#: The request is still queued — an operator who logs in a minute later sees
#: it, and the customer's own socket is what carries the answer — so the
#: honest version is that it is recorded, not that it failed.
#:
#: No "em sẽ gọi lại": there is no outbound call in this system, and a
#: promise the machine cannot act on is worse than the bad news itself.
HANDOFF_NO_OPERATOR = (
    "Dạ xin lỗi anh chị, hiện chưa có tổng đài viên nào nhận máy được. "
    "Em đã ghi nhận yêu cầu, có người trực là em nối máy ngay ạ. "
    "Trong lúc chờ, anh chị để em đặt xe giúp cũng được ạ."
)
#: The operator booked from the takeover screen. Said by the agent because
#: the MVP bridges no audio to the operator — from the caller's side the
#: only voice on the line is still AloSM.
HANDOFF_BOOKED = "Tổng đài viên đã đặt xe xong cho anh chị. Xe đang trên đường tới đón ạ."

TRIP_STATUS_UNSUPPORTED = "Chức năng tra cứu chuyến cần mã chuyến đi, em chuyển anh chị tới tổng đài viên ạ."

#: Asked before hanging up, and worded to say what is at stake rather than a
#: bare "chắc chưa" — the same reasoning as ``EndCallDialog`` on the web
#: client, which shows this question at the same moment.
END_CALL_CONFIRM = (
    "Anh chị muốn kết thúc cuộc gọi phải không ạ? Cuộc gọi này chưa đặt được xe, "
    "kết thúc bây giờ thì lần sau mình bắt đầu lại từ đầu ạ."
)
END_CALL_DECLINED = "Vâng, mình tiếp tục ạ."
END_CALL_GOODBYE = "Vâng ạ. Cảm ơn anh chị đã gọi AloSM, xin chào anh chị."

#: Cancelling a ride that already exists is not something the agent can do:
#: there is no cancel tool and no cancel command anywhere in the system. So it
#: says so and hands over, rather than accepting the request and hanging up —
#: which would leave the caller believing a car had been called off.
CANCEL_RIDE_NEEDS_HUMAN = (
    "Chuyến của anh chị đã đặt rồi nên em không tự hủy được ạ. Em chuyển anh chị tới tổng đài viên để hủy giúp nhé."
)


#: The same question once a ride exists. Nothing is lost by hanging up then,
#: and warning someone that their booking is at risk when it is not would keep
#: them on a call they have finished.
#:
#: Deliberately says no booking code. ``trip_reference`` is the composite
#: idempotency key — call id, both geocoder ids and the vehicle, well over two
#: hundred characters — so reading it aloud is not an option, and reading a
#: shortened form would have the caller quoting a code that is not the one on
#: file. The screen shows the short reference beside this; speech says only
#: that the ride is safe.
END_CALL_CONFIRM_BOOKED = (
    "Anh chị muốn kết thúc cuộc gọi phải không ạ? Chuyến của anh chị đã được ghi nhận và không bị ảnh hưởng ạ."
)


def end_call_confirm(*, has_booking: bool) -> str:
    """The hang-up question, told the truth about what survives it."""
    return END_CALL_CONFIRM_BOOKED if has_booking else END_CALL_CONFIRM


BOOKING_DONE = "Đặt xe thành công. Tài xế đang trên đường tới đón anh chị ạ."


def booking_done(schedule: RideSchedule | None) -> str:
    """What the agent says once the ride exists.

    A car booked for tomorrow has no driver on the way, so the immediate line is
    simply untrue for it — and it is the line the customer hears at the moment
    they stop paying attention. A scheduled ride says the hour back instead, and
    says when a driver appears, because "đã đặt xong" with no driver named reads
    as something still missing.
    """
    if schedule is None or schedule.kind is ScheduleKind.NOW:
        return BOOKING_DONE
    return (
        f"Đặt xe thành công. Xe sẽ đón anh chị lúc {schedule.display}. "
        "Tài xế được điều gần giờ đón và báo lại cho anh chị ạ."
    )


def handoff_booked(schedule: RideSchedule | None) -> str:
    """The same distinction, for a ride the operator booked."""
    if schedule is None or schedule.kind is ScheduleKind.NOW:
        return HANDOFF_BOOKED
    return (
        f"Tổng đài viên đã đặt xe xong cho anh chị. Xe sẽ đón lúc {schedule.display}, tài xế được điều gần giờ đón ạ."
    )


BOOKING_BUSY = "Dạ xin lỗi, hệ thống đặt xe đang bận. Em thử lại hoặc chuyển tổng đài viên giúp anh chị nhé?"

CONFIRMED_SHORT = "Đúng rồi."
#: Hai câu này là lời **khách**, không phải lời AloSM — máy ghi chúng vào bản
#: ghi dưới vai `CUSTOMER` khi khách bấm nút thay vì nói. Nên «tôi» ở đây giữ
#: nguyên: đổi thành «em» là bắt khách tự xưng em với tổng đài.
REJECTED_SHORT = "Chưa đúng, tôi muốn sửa lại."


#: Said aloud, so the options carry numbers the customer can answer with.
#: Before this the machine read "A, hay B" and nothing but the on-screen buttons
#: could answer — a voice-only caller said "tòa B" and was asked again.
_SPOKEN_ORDINALS = ("thứ nhất", "thứ hai", "thứ ba")
_MAX_SPOKEN_OPTIONS = len(_SPOKEN_ORDINALS)


def disambiguate(options: list[str], *, retry: bool = False) -> str:
    """Read the candidate addresses, numbered, and say how to answer.

    At most three are read: a longer list is not something a caller can hold in
    their head, and the rest are still on screen and still reachable by name.
    """
    read = options[:_MAX_SPOKEN_OPTIONS]
    listed = " ".join(f"{_SPOKEN_ORDINALS[i].capitalize()}, {option}." for i, option in enumerate(read))
    lead = "Em chưa rõ anh chị chọn địa chỉ nào ạ." if retry else "Em tìm thấy vài địa chỉ gần giống."
    ask = "Anh chị chọn thứ mấy, hoặc nói rõ tên giúp em ạ."
    return f"{lead} {listed} {ask}"


ASK_MORE_SPECIFIC_PICKUP = "Dạ, anh chị cho em xin điểm đón cụ thể hơn, gồm số nhà, tên đường và quận ạ."
ASK_MORE_SPECIFIC_DESTINATION = "Dạ, anh chị cho em xin điểm đến cụ thể hơn, gồm số nhà, tên đường và quận ạ."


def address_not_found(raw: str) -> str:
    return f'Em chưa tìm được địa chỉ "{raw}". Anh chị đọc lại giúp em tên đường và quận được không ạ?'


def fare_estimate(amount_text: str, distance_km: float) -> str:
    return f"Giá cước tạm tính khoảng {amount_text} cho {distance_km} ki-lô-mét. Anh chị có muốn đặt xe luôn không ạ?"


def _vehicle_phrase(vehicle_label: str) -> str:
    """ "Xe 4 chỗ" -> "xe 4 chỗ", so it reads as part of a sentence.

    The catalogue capitalizes labels because they head a card in the UI. Spoken
    mid-sentence that capital is wrong, and only the first letter is safe to
    touch: "Xe tiết kiệm 4 chỗ" lower-cased wholesale would still be right, but
    a label with a proper noun in it would not.
    """
    return vehicle_label[:1].lower() + vehicle_label[1:] if vehicle_label else "xe"


def ready_to_book(amount_text: str, eta_minutes: int, vehicle_label: str) -> str:
    """The last thing said before the customer confirms.

    It names the car class as well as the price. The class is the one thing on
    the offer the customer chose by ear several turns ago and cannot see if they
    are not looking at the screen — and it is what the price depends on, so a
    fare read without it cannot be checked.
    """
    return (
        f"Cước tạm tính {amount_text} cho {_vehicle_phrase(vehicle_label)}, "
        f"xe tới sau khoảng {eta_minutes} phút. "
        "Anh chị xác nhận đặt xe giúp em ạ."
    )


def ready_to_book_scheduled(amount_text: str, schedule_display: str, vehicle_label: str) -> str:
    """The offer for a booked-ahead ride.

    Says the pickup time back before asking for the confirmation, and drops the
    ETA: "xe tới sau khoảng 5 phút" is a lie about a car booked for tomorrow.
    """
    return (
        f"Cước tạm tính {amount_text} cho {_vehicle_phrase(vehicle_label)}, "
        f"xe đón anh chị lúc {schedule_display}. "
        "Anh chị xác nhận đặt xe giúp em ạ."
    )


def ask_schedule_hour(window: str) -> str:
    """Follow-up for "sáng mai" — the window is clear, the hour is not."""
    return f"Dạ, {window} anh chị muốn đón lúc mấy giờ ạ?"


_SCHEDULE_NOT_UNDERSTOOD = (
    "Anh chị muốn đi luôn bây giờ, hay hẹn mấy giờ ạ?",
    'Anh chị nói giúp em giờ đón nhé, ví dụ "8 giờ tối" hoặc "30 phút nữa". '
    'Hoặc nói "đi luôn" nếu anh chị cần xe ngay ạ.',
)


def schedule_not_understood(attempt: int = 0) -> str:
    """Asking again about the time, narrowing rather than repeating."""
    return _SCHEDULE_NOT_UNDERSTOOD[min(max(attempt, 0), len(_SCHEDULE_NOT_UNDERSTOOD) - 1)]


def schedule_defaulted_to_now() -> str:
    """Said when the time never came through and the ride falls back to now.

    Announced, not silent: the customer still has the booking confirmation to
    refuse, and they cannot refuse what they were not told.
    """
    return "Em chưa nghe rõ giờ hẹn nên xin phép đặt xe đón ngay bây giờ ạ."


def chose_schedule(schedule_display: str) -> str:
    return f"Đón lúc {schedule_display}."


def vehicle_unsupported(requested: str, offered: list[str], *, ask: bool) -> str:
    """The car asked for is not on the menu — say so, and say what is.

    Silence here was the bug: the question was simply asked again, so a customer
    who wanted a 16-seater heard "4 chỗ hay 7 chỗ?" and could only guess that
    16 was refused. ``ask`` is False when the machine is about to re-ask
    something else, so the menu is read once and the question is not doubled.
    """
    menu = ", ".join(offered[:-1]) + f" và {offered[-1]}" if len(offered) > 1 else "".join(offered)
    sentence = f"Rất tiếc, {requested} hiện chưa có trong dịch vụ của AloSM. Em đang có {menu}."
    return f"{sentence} Anh chị chọn giúp em loại xe nào ạ?" if ask else sentence


def vehicle_menu(offered: list[str]) -> str:
    menu = ", ".join(offered[:-1]) + f" và {offered[-1]}" if len(offered) > 1 else "".join(offered)
    return f"Dạ AloSM đang có {menu} ạ."


def vehicle_available(label: str) -> str:
    return f"Dạ có {_vehicle_phrase(label)} ạ."


def fare_for_vehicles(quotes: list[tuple[str, str]]) -> str:
    """``[("Xe 4 chỗ", "61.000 ₫"), ...]`` -> one sentence the caller can follow."""
    parts = [f"{_vehicle_phrase(label)} khoảng {amount}" for label, amount in quotes]
    return "Dạ, " + ", ".join(parts) + " ạ."


PRICE_NEEDS_ROUTE = "Dạ em báo giá được ngay khi có đủ điểm đón và điểm đến ạ."
PRICE_UNAVAILABLE = "Dạ em chưa tra được giá lúc này ạ."
ETA_UNKNOWN = "Dạ em báo thời gian xe tới ngay sau khi có báo giá ạ."


def eta_now(minutes: int) -> str:
    return f"Dạ xe sẽ tới đón anh chị sau khoảng {minutes} phút ạ."


def eta_scheduled(display: str) -> str:
    return f"Dạ xe sẽ đón anh chị vào {display} ạ."


#: The customer cut the agent off with a bare "khoan đã". Repeating the last
#: question over them is the wrong answer; they are about to speak.
BARGE_IN_LISTENING = "Dạ, anh chị cứ nói ạ."


def ask_new_places(labels: list[str]) -> str:
    """The customer asked to change a place but did not say to what."""
    joined = " và ".join(labels)
    return f"Dạ, anh chị muốn đổi {joined} thành địa chỉ nào ạ?"


def ask_new_vehicle(offered: list[str]) -> str:
    menu = ", ".join(offered[:-1]) + f" hoặc {offered[-1]}" if len(offered) > 1 else "".join(offered)
    return f"Dạ, anh chị muốn đổi sang loại xe nào ạ? Em đang có {menu}."


def same_place(address: str, *, redo: str) -> str:
    """Pickup and destination resolved to one place; ``redo`` is the slot to repeat."""
    return f"Điểm đón và điểm đến đang trùng nhau tại {address}. Anh chị cho em xin lại {redo} khác ạ."


def chose_candidate(display_address: str) -> str:
    return f"Chọn: {display_address}"


def chose_vehicle(label: str) -> str:
    return f"Chọn {label}."


#: The customer said yes but also asked for something else in the same breath. The
#: price they heard was for the ride as quoted, so the extra is not silently dropped.
CONFIRM_HAS_EXTRA_REQUEST = (
    "Yêu cầu thêm cho tài xế tôi sẽ nhận sau khi đặt xe xong. "
    "Bạn chỉ cần nói xác nhận để đặt xe theo thông tin vừa rồi nhé."
)


def booking_created(booking_id: str) -> str:
    return f"Đã tạo chuyến {booking_id}."


def format_vnd(amount: int) -> str:
    """``185000`` -> ``185.000 ₫``.

    The web client renders currency with ``Intl.NumberFormat('vi-VN')``. This
    is only for text the agent *speaks*, so it reproduces the same grouping
    without pulling in a locale dependency.
    """
    return f"{amount:,}".replace(",", ".") + " ₫"


#: Những câu AloSM **luôn nói y hệt**, không phụ thuộc dữ liệu của khách.
#:
#: Danh sách được **duyệt từ chính module này**, không chép tay: ai thêm một
#: prompt cố định mới thì nó tự có mặt ở đây. Chép tay là tạo ra một danh sách
#: thứ hai phải giữ đồng bộ, và nó sẽ trôi — lặng lẽ, vì không có gì gãy khi
#: một câu bị bỏ sót.
#:
#: Hai câu bị loại là lời **khách** (`CONFIRMED_SHORT`, `REJECTED_SHORT`): máy
#: ghi chúng vào bản ghi khi khách bấm nút thay vì nói, chúng không bao giờ đi
#: qua bộ tổng hợp.
_CUSTOMER_LINES = frozenset({"CONFIRMED_SHORT", "REJECTED_SHORT"})


def fixed_lines() -> list[str]:
    """Mọi câu cố định, để nạp sẵn kho tiếng nói lúc khởi động.

    Gồm cả các biến thể sinh từ một tập đóng — ``not_understood(0)``,
    ``not_understood(1)``… — vì chúng cũng là chuỗi cố định, chỉ khác là được
    chọn theo số lần thử. Câu chứa địa chỉ, giá tiền hay mã chuyến thì không có
    ở đây: mỗi khách một chuỗi khác nhau, nạp sẵn không giúp được gì.
    """
    seen: set[str] = set()
    lines: list[str] = []

    def add(text: object) -> None:
        if isinstance(text, str) and text.strip() and text not in seen:
            seen.add(text)
            lines.append(text)

    for name, value in sorted(globals().items()):
        if name in _CUSTOMER_LINES or not name.replace("_", "").isupper():
            continue
        if isinstance(value, str):
            add(value)
        elif isinstance(value, tuple):
            for item in value:
                add(item)

    add(end_call_confirm(has_booking=False))
    add(end_call_confirm(has_booking=True))
    add(booking_done(None))
    add(handoff_booked(None))
    add(schedule_defaulted_to_now())
    return lines
