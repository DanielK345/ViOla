"""A question in the middle of a booking is answered and does not change it.

"xe 7 chỗ giá bao nhiêu" used to *choose* the 7-seater; "có xe 7 chỗ không" at
the read-back counted as the "có" that confirms the address; "có những loại xe
nào" at the fare offer was refused as a driver instruction because "những"
folds to "nhưng".
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, SlotKind
from src.core.nlu.question import QuestionKind, detect_question
from tests.test_core.engine.test_machine import started


async def at_the_vehicle_question():
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    await machine.confirm_slot(SlotKind.DESTINATION)
    return machine, sink


async def at_the_offer():
    machine, sink = await at_the_vehicle_question()
    await machine.submit_utterance("xe 4 chỗ")
    await machine.submit_utterance("đi luôn bây giờ")
    assert machine.snapshot.status is CallStatus.READY_TO_BOOK
    return machine, sink


class TestTheDetector:
    @pytest.mark.parametrize(
        ("utterance", "kind"),
        [
            ("xe 7 chỗ giá bao nhiêu", QuestionKind.PRICE),
            ("giá bao nhiêu", QuestionKind.PRICE),
            ("hết bao nhiêu tiền", QuestionKind.PRICE),
            ("cho tôi hỏi giá", QuestionKind.PRICE),
            ("bao lâu xe tới", QuestionKind.ETA),
            ("mấy phút nữa xe đến", QuestionKind.ETA),
            ("khi nào xe tới đón tôi", QuestionKind.ETA),
            ("xe tới lâu không", QuestionKind.ETA),
            ("có những loại xe nào", QuestionKind.MENU),
            ("có xe gì", QuestionKind.MENU),
            ("các loại xe", QuestionKind.MENU),
            ("có xe 7 chỗ không", QuestionKind.AVAILABILITY),
            ("ở đây có xe máy không", QuestionKind.AVAILABILITY),
            ("có xe 4 chỗ không ạ", QuestionKind.AVAILABILITY),
        ],
    )
    def test_a_question(self, utterance: str, kind: QuestionKind) -> None:
        assert detect_question(utterance) is kind

    @pytest.mark.parametrize(
        "utterance",
        [
            "đặt xe từ Bạch Mai đến Giảng Võ",
            "Phố Giá Lâm",
            "tôi muốn đi xe 7 chỗ",
            "xe 4 chỗ",
            "ừ",
            "đúng rồi",
            "ok",
            "có",
            "không",
            "có ạ",
            "Cổ Loa",
            "bao giờ cũng được",
        ],
    )
    def test_not_a_question(self, utterance: str) -> None:
        assert detect_question(utterance) is None


class TestTheCarNamedInAQuestionIsNotChosen:
    async def test_asking_the_price_of_a_car_does_not_pick_it(self) -> None:
        machine, sink = await at_the_vehicle_question()

        await machine.submit_utterance("xe 7 chỗ giá bao nhiêu")

        assert machine.snapshot.vehicle_id is None
        assert any("xe 7 chỗ khoảng 78.000" in line for line in sink.said)
        # And the question that was open is asked again.
        assert sink.said[-1] == "Anh chị đi xe 4 chỗ hay 7 chỗ ạ?"

    async def test_asking_whether_a_car_exists_does_not_pick_it(self) -> None:
        machine, sink = await at_the_vehicle_question()

        await machine.submit_utterance("có xe 7 chỗ không")

        assert machine.snapshot.vehicle_id is None
        assert any("Dạ có xe 7 chỗ" in line for line in sink.said)
        assert sink.said[-1] == "Anh chị đi xe 4 chỗ hay 7 chỗ ạ?"

    async def test_asking_the_price_of_another_car_at_the_offer_keeps_the_chosen_one(self) -> None:
        machine, sink = await at_the_offer()

        await machine.submit_utterance("xe 7 chỗ giá bao nhiêu")

        assert machine.snapshot.vehicle_id == "sedan4"
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        assert any("78.000" in line for line in sink.said)
        assert "xe 4 chỗ" in sink.said[-1] and "Cước tạm tính" in sink.said[-1]

    async def test_naming_the_car_without_a_question_still_changes_it(self) -> None:
        machine, _ = await at_the_offer()

        await machine.submit_utterance("đổi sang xe 7 chỗ")

        assert machine.snapshot.vehicle_id == "suv7"


class TestAQuestionIsNotAYes:
    async def test_a_question_with_co_does_not_confirm_the_address_being_read_back(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

        await machine.submit_utterance("có xe 7 chỗ không")

        assert machine.snapshot.pickup.confirmed is False
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

    async def test_the_menu_question_is_not_refused_as_a_driver_instruction(self) -> None:
        machine, sink = await at_the_offer()

        await machine.submit_utterance("có những loại xe nào")

        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        assert any("xe 4 chỗ, xe 7 chỗ" in line for line in sink.said)
        assert not sink.said_matching("Yêu cầu thêm cho tài xế")


class TestAnswers:
    async def test_the_price_of_every_car_when_none_is_chosen(self) -> None:
        machine, sink = await at_the_vehicle_question()

        await machine.submit_utterance("giá bao nhiêu")

        spoken = next(line for line in sink.said if "khoảng" in line)
        assert "61.000" in spoken and "78.000" in spoken
        assert machine.snapshot.vehicle_id is None

    async def test_the_price_before_the_route_is_known_says_so(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe đi Times City")

        await machine.submit_utterance("giá bao nhiêu")

        assert any("điểm đón và điểm đến" in line for line in sink.said)

    async def test_arrival_time_comes_from_the_quote(self) -> None:
        machine, sink = await at_the_offer()

        await machine.submit_utterance("bao lâu xe tới")

        assert any("sau khoảng 10 phút" in line and line.startswith("Dạ xe sẽ tới") for line in sink.said)

    async def test_arrival_time_before_a_quote_is_not_invented(self) -> None:
        machine, sink = await at_the_vehicle_question()

        await machine.submit_utterance("bao lâu xe tới")

        assert any("ngay sau khi có báo giá" in line for line in sink.said)
        assert not any("phút" in line for line in sink.said if line.startswith("Dạ em báo"))

    async def test_a_question_does_not_leave_a_quote_in_the_snapshot(self) -> None:
        machine, _ = await at_the_vehicle_question()

        await machine.submit_utterance("xe 7 chỗ giá bao nhiêu")

        assert machine.snapshot.fare is None

    async def test_a_car_the_menu_lacks_is_still_named_back_as_unsupported(self) -> None:
        machine, sink = await at_the_vehicle_question()

        await machine.submit_utterance("có xe 16 chỗ không")

        assert any("chưa có trong dịch vụ" in line for line in sink.said)

    async def test_asking_again_after_a_question_repeats_the_same_sentence(self) -> None:
        machine, sink = await at_the_vehicle_question()
        await machine.submit_utterance("giá bao nhiêu")

        await machine.submit_utterance("nhắc lại giúp tôi")

        assert sink.said[-1] == "Anh chị đi xe 4 chỗ hay 7 chỗ ạ?"

    async def test_a_route_in_the_same_breath_is_a_booking_not_a_question(self) -> None:
        machine, _ = await started()

        await machine.submit_utterance("đặt xe từ Hồ Gươm đến Times City giá bao nhiêu")

        assert machine.snapshot.pickup.raw is not None
        assert machine.snapshot.destination.raw is not None
