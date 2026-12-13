"""Yes/no reading of a customer reply."""

from __future__ import annotations

from src.core.engine.domain import (
    normalize_query,
)

#: Whole-word agreement. Ordered longest-first so "đúng rồi" wins over "đúng".
_AFFIRM = (
    "xac nhan dung",
    "xac nhan",
    "dung roi",
    "chinh xac",
    "dung vay",
    "chuan roi",
    "ok",
    "oke",
    "duoc",
    "vang",
    "u",
    "dung",
    "phai",
    "co",
)


_DENY = (
    "doi diem don",
    "doi diem den",
    "doi thanh",
    "doi sang",
    "sua thanh",
    "sua sang",
    "khong xac nhan",
    "chua xac nhan",
    "khong phai",
    "chua dung",
    "sai roi",
    "khong dung",
    "nham roi",
    "doi lai",
    "sua lai",
    "khong",
    "sai",
    "nham",
)


#: Tiểu từ cuối câu: lịch sự hoặc ngữ điệu, không mang nghĩa. «đúng không ạ»
#: phải đọc y như «đúng không» — mà người Việt gần như luôn nói kèm chúng.
#:
#: «u» (ừ) cố tình vắng mặt: nó nằm trong danh sách đồng ý, cắt đi là cắt mất
#: một câu trả lời thật.
_TRAILING_PARTICLES = frozenset({"a", "nhe", "nhi", "ha", "day"})


def _is_tag_question(words: list[str]) -> bool:
    """«đúng không», «phải không», «được không» — hỏi đuôi, không phải phủ định.

    Trong tiếng Việt vị trí của «không» quyết định nghĩa: đứng **trước** động
    từ thì phủ định («không đúng»), đứng **cuối** sau một mệnh đề khẳng định
    thì biến câu thành câu hỏi («đúng không?»). Danh sách phủ định lại chứa
    «khong» dưới dạng một từ đơn, nên nó bắt luôn cả vế sau — và «đúng không»
    bị đọc thành «không».

    Đó không phải chuyện lý thuyết. Khách nói «đúng rồi» để xác nhận địa chỉ,
    máy nhận dạng nghe ra «đúng không», và câu xác nhận bị hiểu ngược thành từ
    chối: máy hỏi lại đúng câu vừa hỏi. Khách càng trả lời thì càng bị hỏi lại.

    Hẹp có chủ ý: chỉ tính là hỏi đuôi khi bỏ chữ «không» cuối đi thì phần còn
    lại **tự nó** là một lời đồng ý. «sai không» không lọt (phần đầu là phủ
    định), «không» một mình cũng không (không có phần đầu nào cả), và «không
    ạ» — lời từ chối lịch sự — cũng vậy sau khi bỏ tiểu từ.
    """
    while words and words[-1] in _TRAILING_PARTICLES:
        words = words[:-1]
    if len(words) < 2 or words[-1] != "khong":
        return False
    head = " ".join(words[:-1])
    head_words = set(words[:-1])
    return any((phrase in head) if " " in phrase else (phrase in head_words) for phrase in _AFFIRM)


def detect_affirmation(utterance: str, *, tag_question_confirms: bool = False) -> bool | None:
    """Did the customer agree, disagree, or neither?

    ``None`` means neither, and that is the important case: a turn that is not
    an answer must not be read as one. Denial is checked first because "không
    đúng" contains "đúng".

    ``tag_question_confirms`` quyết định một câu hỏi đuôi («đúng không») được
    đọc là đồng ý hay là không trả lời gì. Mặc định là **không trả lời gì**, và
    chỉ đọc thành đồng ý ở đúng một chỗ: lúc máy vừa đọc lại địa chỉ và hỏi
    «… đúng không ạ?». Ở vị trí trả lời cho đúng câu hỏi đó, không còn nghĩa
    nào khác cho nó — hoặc khách đồng ý, hoặc máy nhận dạng nghe nhầm một lời
    đồng ý. Ở mọi chỗ khác nó vẫn là một câu hỏi, và một câu hỏi thì không
    chốt đơn và không cúp máy hộ ai.
    """
    text = normalize_query(utterance)
    tokens = text.split()
    words = set(tokens)

    if _is_tag_question(tokens):
        return True if tag_question_confirms else None

    for phrase in _DENY:
        if (phrase in text) if " " in phrase else (phrase in words):
            return False
    for phrase in _AFFIRM:
        if (phrase in text) if " " in phrase else (phrase in words):
            return True
    return None
