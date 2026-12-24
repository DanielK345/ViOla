"""Port of the deleted frontend ``conversation-policy.test.ts``.

That file is deleted in CP2 — the policy now lives only on the server, so these
are the tests that hold it. Every case from the TypeScript suite is reproduced,
plus the boundaries the browser version never had to state.
"""

from __future__ import annotations

import pytest

from src.core.engine.conversation import (
    ActionKind,
    ExtractedAddresses,
    SelfIntroKind,
    address_or_none,
    classify_intent,
    detect_cancel_ride_request,
    detect_end_call_request,
    detect_handoff_request,
    detect_repeat_request,
    detect_self_introduction_request,
    extract_addresses,
    next_action,
    read_back,
    summarize_for_operator,
)
from src.core.engine.domain import (
    SCHEDULE_NOW,
    AddressSlot,
    CallSnapshot,
    Intent,
    RideSchedule,
    ScheduleKind,
    SlotKind,
)
from src.core.engine.guardrails import is_out_of_scope
from src.core.nlu import closing as policy  # the phrase tables and ``_meta_core`` live here now
from tests.test_core.engine.factories import candidate


def snapshot(**overrides) -> CallSnapshot:
    base = {
        "call_id": "CA-1",
        "customer_phone_masked": "0901***567",
        "status": "COLLECTING_INTENT",
        "intent": Intent.BOOK_RIDE,
        "intent_confidence": 0.9,
        "last_stt_confidence": 0.9,
        "started_at": 0,
    }
    return CallSnapshot(**{**base, **overrides})


class TestClassifyIntent:
    def test_recognises_a_booking_request(self) -> None:
        assert classify_intent("Tôi muốn đặt xe ra sân bay").intent is Intent.BOOK_RIDE

    def test_recognises_a_fare_question(self) -> None:
        assert classify_intent("Đi Nội Bài hết bao nhiêu tiền?").intent is Intent.FARE_ESTIMATE

    def test_returns_unknown_with_low_confidence_for_unrelated_speech(self) -> None:
        result = classify_intent("Alo alo nghe rõ không")
        assert result.intent is Intent.UNKNOWN
        assert result.confidence < 0.8

    def test_recognises_a_trip_lookup(self) -> None:
        assert classify_intent("Tôi muốn tra cứu chuyến").intent is Intent.TRIP_STATUS

    @pytest.mark.parametrize(
        "utterance",
        [
            "Đón tôi ở Hồ Gươm đi Times City",
            "Đón em ở số 5 Trần Hưng Đạo tới Nội Bài",
            "Đón chị ở Keangnam",
            "Đón mình tại Hồ Gươm",
        ],
    )
    def test_naming_a_pickup_first_is_still_a_booking(self, utterance: str) -> None:
        """ "Đón tôi ở …" is how a caller who is already standing somewhere asks.

        It scored UNKNOWN, so the agent asked what they wanted right after they
        had said it. The pronoun set here is the one
        ``_PICKUP_THEN_DESTINATION`` accepts, so a turn whose addresses are read
        is also scored as a booking rather than half-understood.
        """
        assert classify_intent(utterance).intent is Intent.BOOK_RIDE

    def test_a_slot_correction_is_not_a_new_booking_request(self) -> None:
        """The guard on the keyword above: "điểm đón" carries no pronoun."""
        assert classify_intent("đổi điểm đón sang Ga Hà Nội").intent is Intent.UNKNOWN

    def test_the_repeat_a_ride_sentence_is_a_booking_request(self) -> None:
        """Same contract as the reader: see ``TestExtractAddresses``.

        Scored UNKNOWN once, which sent «Đi lại» straight to "em chưa hiểu ạ".
        """
        guess = classify_intent("Đặt xe từ Cầu Thê Húc, Hồ Hoàn Kiếm, Hà Nội đến CGV Times City, 458 Minh Khai, Hà Nội")
        assert guess.intent is Intent.BOOK_RIDE
        assert guess.confidence >= 0.7

    def test_a_bare_route_is_a_booking_with_less_evidence(self) -> None:
        result = classify_intent("từ Hồ Gươm đến Keangnam")
        assert result.intent is Intent.BOOK_RIDE
        assert result.confidence < 0.8, "less evidence must mean less confidence"


class TestHandoffRequest:
    @pytest.mark.parametrize("utterance", ["/transfer", " /TRANSFER ", "/agent"])
    def test_accepts_manual_handoff_commands(self, utterance: str) -> None:
        assert detect_handoff_request(utterance) is True

    @pytest.mark.parametrize("utterance", ["transfer", "agent"])
    def test_rejects_bare_command_words(self, utterance: str) -> None:
        assert detect_handoff_request(utterance) is False

    def test_requires_the_command_to_be_the_whole_message(self) -> None:
        assert detect_handoff_request("/transfer dia chi") is False

    def test_negations_still_override_handoff_detection(self) -> None:
        assert detect_handoff_request("khong can tong dai vien /transfer") is False


class TestExtractAddresses:
    def test_extracts_a_replacement_pickup(self) -> None:
        result = extract_addresses("đổi điểm đón sang Ga Hà Nội")
        assert (result.pickup, result.destination) == ("Ga Hà Nội", None)

    def test_extracts_a_replacement_destination(self) -> None:
        result = extract_addresses("điểm đến mới là Times City")
        assert (result.pickup, result.destination) == (None, "Times City")

    def test_splits_a_tu_x_den_y_utterance(self) -> None:
        result = extract_addresses("Tôi muốn đi từ Hồ Gươm đến Keangnam nhé")
        assert (result.pickup, result.destination) == ("Hồ Gươm", "Keangnam")

    def test_extracts_a_destination_only_utterance(self) -> None:
        assert extract_addresses("Cho tôi về Times City").destination == "Times City"

    def test_returns_nulls_rather_than_guessing(self) -> None:
        result = extract_addresses("Ừm, cái chỗ hôm trước ấy")
        assert (result.pickup, result.destination) == (None, None)

    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [
            ("Đón tôi ở Hồ Gươm đi Times City", ("Hồ Gươm", "Times City")),
            ("Đón tôi tại Hồ Gươm đến Times City", ("Hồ Gươm", "Times City")),
            ("Đón tôi ở Keangnam về Ga Hà Nội", ("Keangnam", "Ga Hà Nội")),
            ("Đón em ở số 5 Trần Hưng Đạo tới Nội Bài", ("số 5 Trần Hưng Đạo", "Nội Bài")),
            (
                "Đón tôi ở Hồ Gươm, Hoàn Kiếm, Hà Nội, đi Times City, Hai Bà Trưng, Hà Nội",
                ("Hồ Gươm, Hoàn Kiếm, Hà Nội", "Times City, Hai Bà Trưng, Hà Nội"),
            ),
        ],
    )
    def test_splits_a_don_toi_o_x_di_y_utterance(self, utterance: str, expected: tuple[str, str]) -> None:
        """The pickup used to be dropped, so only half the route arrived.

        The last case is the one that matters most: both halves are whole
        normalized addresses, commas included, and the split must not cut them
        apart on punctuation.
        """
        result = extract_addresses(utterance)
        assert (result.pickup, result.destination) == expected

    def test_reads_a_pickup_named_with_no_destination_yet(self) -> None:
        result = extract_addresses("Đón tôi ở Hồ Gươm")
        assert (result.pickup, result.destination) == ("Hồ Gươm", None)

    def test_a_pickup_time_is_not_read_as_a_place(self) -> None:
        """ "Đón tôi lúc 8 giờ" names when, not where.

        The preposition in ``_PICKUP_PHRASE`` is what keeps this out: without it
        the whole time phrase would be geocoded as an address.
        """
        result = extract_addresses("Đón tôi lúc 8 giờ sáng mai")
        assert (result.pickup, result.destination) == (None, None)

    def test_a_pickup_correction_still_wins_over_the_phrase(self) -> None:
        """No pronoun after "đón", so the correction path keeps this turn."""
        result = extract_addresses("đổi điểm đón sang Ga Hà Nội")
        assert (result.pickup, result.destination) == ("Ga Hà Nội", None)

    def test_reads_the_repeat_a_ride_sentence_the_home_screen_says(self) -> None:
        """«Đi lại» on the customer home screen speaks this, and it must parse.

        The shortcut re-says the last route as an utterance rather than
        re-sending the old candidates, so the addresses arrive whole and
        normalized — commas and all. Both halves have to survive: when only the
        destination did, the shortcut opened a call and then asked the customer
        where they were going.

        Kept in step with ``repeatUtterance`` in
        ``web-v2/src/live/home-view-model.ts``.
        """
        result = extract_addresses(
            "Đặt xe từ Cầu Thê Húc, Hồ Hoàn Kiếm, Hà Nội đến CGV Times City, 458 Minh Khai, Hà Nội"
        )
        assert result.pickup == "Cầu Thê Húc, Hồ Hoàn Kiếm, Hà Nội"
        assert result.destination == "CGV Times City, 458 Minh Khai, Hà Nội"

    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [
            ("về Times City nhé", "Times City"),
            ("về Times City ạ", "Times City"),
            ("về Times City giúp tôi ạ.", "Times City"),
            ("về Times City luôn!", "Times City"),
        ],
    )
    def test_strips_trailing_politeness_particles(self, utterance: str, expected: str) -> None:
        assert extract_addresses(utterance).destination == expected


class TestNextAction:
    def test_asks_for_the_intent_first(self) -> None:
        assert next_action(snapshot(intent=Intent.UNKNOWN)).kind is ActionKind.ASK_INTENT

    def test_asks_for_the_pickup_before_the_destination(self) -> None:
        assert next_action(snapshot()).kind is ActionKind.ASK_PICKUP

    def test_disambiguates_instead_of_picking_a_candidate(self) -> None:
        ambiguous = AddressSlot(raw="Keangnam", candidates=[candidate("a"), candidate("b")], selected=None)
        action = next_action(snapshot(pickup=ambiguous))
        assert (action.kind, action.slot) == (ActionKind.DISAMBIGUATE, SlotKind.PICKUP)

    def test_requires_confirmation_after_a_single_candidate_is_selected(self) -> None:
        only = candidate("a")
        selected = AddressSlot(raw="Nội Bài", candidates=[only], selected=only, confirmed=False)
        action = next_action(snapshot(pickup=selected))
        assert (action.kind, action.slot) == (ActionKind.CONFIRM, SlotKind.PICKUP)

    def test_only_reaches_ready_once_both_slots_are_confirmed_and_a_vehicle_is_chosen(
        self,
    ) -> None:
        only = candidate("a")
        confirmed = AddressSlot(raw="x", candidates=[only], selected=only, confirmed=True)
        both = snapshot(pickup=confirmed, destination=confirmed)

        assert next_action(both).kind is ActionKind.ASK_VEHICLE
        with_car = both.model_copy(update={"vehicle_id": "sedan4"})
        assert next_action(with_car).kind is ActionKind.ASK_SCHEDULE
        booked_now = with_car.model_copy(update={"schedule": RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW)})
        assert next_action(booked_now).kind is ActionKind.READY

    def test_a_confirmed_pickup_does_not_skip_an_empty_destination(self) -> None:
        only = candidate("a")
        confirmed = AddressSlot(raw="x", candidates=[only], selected=only, confirmed=True)
        action = next_action(snapshot(pickup=confirmed))
        assert action.kind is ActionKind.ASK_DESTINATION


_ASK = "Thông tin này đã đúng chưa ạ?"


class TestReadBack:
    def test_reads_the_normalized_address_back_and_asks_for_confirmation(self) -> None:
        text = read_back(SlotKind.PICKUP, candidate("a"))
        assert text.startswith("Điểm đón là Hồ Hoàn Kiếm")
        assert text.endswith("đã đúng chưa ạ?")

    def test_appends_the_district_and_city_when_the_address_lacks_them(self) -> None:
        assert "Quận Hoàn Kiếm, Hà Nội." in read_back(SlotKind.PICKUP, candidate("a"))

    def test_does_not_say_the_city_twice(self) -> None:
        """Goong puts its whole ``formatted_address`` in ``display_address``.

        It then reports the city separately, so appending it unconditionally had
        the agent say "…, Hoàn Kiếm, Hà Nội, Hà Nội" — a read-back that stutters
        is one the customer has to parse twice before they can agree to it.
        """
        whole = candidate("a", display_address="Hồ Gươm, Hàng Trống, Hoàn Kiếm, Hà Nội")
        text = read_back(SlotKind.PICKUP, whole.model_copy(update={"district": None}))
        assert text.count("Hà Nội") == 1
        assert text == "Điểm đón là Hồ Gươm, Hàng Trống, Hoàn Kiếm, Hà Nội. " + _ASK

    def test_matches_a_district_written_without_its_prefix(self) -> None:
        """ "Hai Bà Trưng" in the address is the same place as "Quận Hai Bà Trưng"."""
        whole = candidate("a", display_address="Times City, 458 Minh Khai, Hai Bà Trưng, Hà Nội")
        with_district = whole.model_copy(update={"district": "Quận Hai Bà Trưng"})
        text = read_back(SlotKind.PICKUP, with_district)
        assert "Quận Hai Bà Trưng" not in text
        assert text.count("Hà Nội") == 1

    def test_keeps_a_city_that_is_only_part_of_the_name(self) -> None:
        """ "Ga Hà Nội, 120 Lê Duẩn" has not said which city it is in."""
        station = candidate("a", display_address="Ga Hà Nội, 120 Lê Duẩn")
        assert read_back(SlotKind.PICKUP, station).count("Hà Nội") == 2


class TestSummarizeForOperator:
    def test_reports_ambiguity_and_unconfirmed_slots_explicitly(self) -> None:
        ambiguous = AddressSlot(
            raw="Keangnam",
            candidates=[
                candidate("a", display_address="Tòa A"),
                candidate("b", display_address="Tòa B"),
            ],
            selected=None,
        )
        summary = summarize_for_operator(snapshot(destination=ambiguous, recognition_failures=2))
        assert "còn mơ hồ giữa Tòa A / Tòa B" in summary
        assert "Điểm đón: chưa có thông tin." in summary
        assert "Nghe không rõ 2 lần." in summary

    def test_distinguishes_confirmed_from_merely_selected(self) -> None:
        only = candidate("a")
        confirmed = AddressSlot(raw="x", candidates=[only], selected=only, confirmed=True)
        selected = AddressSlot(raw="y", candidates=[only], selected=only, confirmed=False)
        summary = summarize_for_operator(snapshot(pickup=confirmed, destination=selected))
        assert "(đã xác nhận)" in summary
        assert "(chưa xác nhận)" in summary


class TestPhrasesThatNameNoPlace:
    """Reported from a live call: "Ờ, tôi muốn đi từ." searched for "từ".

    A geocoder answers a preposition with whatever it can find, so the customer
    is read back somewhere they never mentioned.
    """

    def test_a_trailing_preposition_is_not_an_address(self) -> None:
        assert extract_addresses("Ờ, tôi muốn đi từ.") == ExtractedAddresses(None, None)

    def test_a_pointer_only_phrase_returns_none_not_an_empty_string(self) -> None:
        """Callers happen to treat "" as falsy, so the difference hides. The
        signature says `str | None`, and a consumer checking `is not None`
        would search for nothing at all."""
        assert address_or_none("đến ừm") is None
        assert address_or_none("tôi muốn") is None

    def test_filler_alone_is_not_an_address(self) -> None:
        for utterance in ("ừm", "dạ", "à tôi muốn", "cho tôi đi"):
            assert extract_addresses(utterance) == ExtractedAddresses(None, None), utterance

    def test_going_from_somewhere_is_a_pickup_not_a_destination(self) -> None:
        """ "đi từ X" is where they start. Reading it as the destination points
        the whole trip backwards, and glues the preposition on as well."""
        assert extract_addresses("tôi muốn đi từ Hồ Gươm") == ExtractedAddresses("Hồ Gươm", None)

    def test_a_direction_word_is_not_kept_in_the_query(self) -> None:
        assert extract_addresses("cho tôi tới Nhà hát lớn") == ExtractedAddresses(None, "Nhà hát lớn")

    def test_both_ends_still_parse(self) -> None:
        assert extract_addresses("đặt xe từ Hồ Gươm đến Times City") == ExtractedAddresses("Hồ Gươm", "Times City")

    def test_a_real_place_is_never_discarded(self) -> None:
        """The rule gives up only when *every* word is a pointer."""
        assert address_or_none("Số 1 Tràng Tiền") == "Số 1 Tràng Tiền"
        assert address_or_none("đến Số 1 Tràng Tiền") == "Số 1 Tràng Tiền"

    def test_place_names_that_look_like_pointers_survive(self) -> None:
        """Matching without diacritics collides "chợ" with "cho" and "đất" with
        "đặt", which would take a market and a district's own name away."""
        assert address_or_none("Chợ Bến Thành") == "Chợ Bến Thành"
        assert address_or_none("Đất Đỏ") == "Đất Đỏ"


class TestRepeatRequest:
    """«Nhắc lại» is a request, not an answer.

    While a slot is open the machine hands the whole turn to the geocoder
    unless a guard catches it first, and :func:`address_or_none` only refuses a
    phrase made entirely of prepositions. Before this detector existed,
    "nhắc lại" was geocoded and came back as "Ban nhạc Lai Anh Thuận" — a band,
    installed as the customer's pickup.
    """

    @pytest.mark.parametrize(
        "utterance",
        [
            "nhắc lại",
            "Nhắc lại",
            "bạn nhắc lại",
            "Bạn nhắc lại giúp tôi",
            "ViOla nhắc lại đi",
            "nói lại giúp em",
            "anh nói lại được không",
            "đọc lại cho tôi nghe với",
            "lặp lại lần nữa",
            "tôi không nghe rõ",
            "bạn nói gì cơ",
            "alo",
        ],
    )
    def test_a_request_to_repeat_is_recognised(self, utterance: str) -> None:
        assert detect_repeat_request(utterance) is True

    @pytest.mark.parametrize(
        "utterance",
        [
            # Real places, including ones that share a word with the phrases
            # above. Matching a substring instead of the whole turn would eat
            # these.
            "Hồ Hoàn Kiếm",
            "Sân bay Nội Bài",
            "Times City 458 Minh Khai",
            "số 10 Trần Hưng Đạo",
            "Ngõ 12 Nhạc Lai",
            "Nghệ An",
            "Bến xe Nước Ngầm",
            # Answers the machine must keep handling itself.
            "Đúng rồi",
            "Không phải, sửa lại",
            "Tôi muốn đặt xe",
            "Cho tôi gặp tổng đài viên",
            "Đổi loại xe",
            # One ambiguous syllable is not enough: "hả" and "Hà" normalise
            # to the same thing.
            "hả",
            "Hà",
            "",
        ],
    )
    def test_an_answer_or_a_place_is_not_a_repeat(self, utterance: str) -> None:
        assert detect_repeat_request(utterance) is False


class TestClosingRequests:
    """Hanging up and calling off the ride, before the extractor sees them."""

    @pytest.mark.parametrize(
        "utterance",
        [
            "kết thúc cuộc gọi",
            "Kết thúc cuộc gọi nhé",
            "cho tôi kết thúc cuộc gọi",
            "mình kết thúc cuộc gọi ở đây nhé",
            "thôi kết thúc cuộc gọi tại đây",
            "tôi muốn kết thúc cuộc gọi này",
            "thôi dừng cuộc gọi ở đây",
            "cúp máy đi",
            "gác máy nhé",
            "không gọi nữa",
            "thôi kết thúc",
            "tạm biệt",
        ],
    )
    def test_a_request_to_hang_up_is_recognised(self, utterance: str) -> None:
        assert detect_end_call_request(utterance) is True

    @pytest.mark.parametrize(
        "utterance",
        [
            "hủy chuyến",
            "Hủy chuyến xe",
            "hủy chuyến này đi",
            "tôi muốn hủy chuyến xe này",
            "cho tôi hủy chuyến",
            "hủy chuyến xe của tôi",
            "anh hủy chuyến giúp em",
            "tôi muốn hủy đơn",
            "hủy",
            "thôi không đặt xe nữa",
            "tôi không muốn đặt nữa",
            "thôi khỏi đặt nữa",
            "bỏ chuyến này đi",
        ],
    )
    def test_a_request_to_cancel_the_ride_is_recognised(self, utterance: str) -> None:
        assert detect_cancel_ride_request(utterance) is True

    @pytest.mark.parametrize(
        "utterance",
        [
            # Places.
            "Hồ Hoàn Kiếm",
            "Ngõ Cụt Hàng Bún",
            "Bến xe Nước Ngầm",
            "số 10 Trần Hưng Đạo",
            "Times City 458 Minh Khai",
            "Chung cư Kết Đoàn",
            # Answers the machine has to keep handling itself. "không cần" is
            # the one that matters: it is how someone declines an offer, not
            # how they hang up.
            "không",
            "không phải, sửa lại",
            "không cần",
            "đúng rồi",
            "Tôi muốn đặt xe",
            "Cho tôi gặp tổng đài viên",
            "nhắc lại",
            "",
        ],
    )
    def test_an_answer_or_a_place_closes_nothing(self, utterance: str) -> None:
        assert detect_end_call_request(utterance) is False
        assert detect_cancel_ride_request(utterance) is False

    @pytest.mark.parametrize(
        "utterance",
        [
            "Không hủy chuyến đâu nhé",
            "đừng hủy chuyến",
            "chưa hủy đâu",
            "tôi không muốn kết thúc cuộc gọi",
            "đừng kết thúc cuộc gọi",
            "không cúp máy nhé",
        ],
    )
    def test_a_refusal_contains_the_phrase_but_is_not_the_request(self, utterance: str) -> None:
        """Every key phrase appears inside its own refusal.

        Matching anywhere in the turn is what makes the detectors usable
        against real speech, and it is also what makes this necessary: without
        the negation list, "không hủy chuyến đâu" cancels the ride.
        """
        assert detect_end_call_request(utterance) is False
        assert detect_cancel_ride_request(utterance) is False

    @pytest.mark.parametrize(
        "utterance",
        ["đúng rồi, gọi xe giúp tôi", "đúng gọi cho tôi", "đúng, gọi luôn"],
    )
    def test_an_affirmation_is_never_a_hang_up(self, utterance: str) -> None:
        """``đúng`` and ``dừng`` normalise to the same string.

        "dừng gọi" is therefore on neither tier — as a substring it would end
        the call on "đúng rồi, gọi xe giúp tôi", and even as a whole turn the
        filler stripper trims "đúng gọi cho tôi" down to it. "dừng cuộc gọi"
        carries the meaning without the collision.
        """
        assert detect_end_call_request(utterance) is False

    @pytest.mark.parametrize("name", ["_END_CALL_WHOLE", "_CANCEL_RIDE_WHOLE"])
    def test_every_whole_turn_phrase_can_actually_be_matched(self, name: str) -> None:
        """A phrase the filler stripper rewrites can never be reached.

        The whole-turn tier is matched *after* stripping, so an entry like
        "không đặt nữa" — which becomes "không đặt" — is dead weight that reads
        as coverage the detector does not have. This asserts every entry is its
        own fixed point, so the set says exactly what it matches.
        """
        for phrase in getattr(policy, name):
            assert policy._meta_core(phrase) == phrase, (
                f"«{phrase}» in {name} is rewritten to «{policy._meta_core(phrase)}» "
                f"before matching, so it can never match"
            )

    @pytest.mark.parametrize("name", ["_END_CALL_PHRASES", "_CANCEL_RIDE_PHRASES"])
    def test_every_key_phrase_is_more_than_one_word(self, name: str) -> None:
        """The phrase tier matches anywhere, so a single word is not safe there.

        "hủy" or "kết thúc" on this list would fire inside an address or an
        ordinary sentence; they belong on the whole-turn tier, where the rest
        of the sentence has to agree.
        """
        for phrase in getattr(policy, name):
            assert " " in phrase, f"«{phrase}» in {name} is one word — move it to the whole-turn set"


class TestSelfIntroductionRequest:
    """«ViOla là ai» / «làm được gì» — answered, not refused.

    Every phrase here is also on ``src.core.engine.guardrails.scope``'s refusal list, and
    that stays true: the machine runs this detector first, so the guard only
    ever sees what is left. What is pinned below is the split between the two
    answers and, more importantly, the turns that must **not** trigger either.
    """

    @pytest.mark.parametrize(
        "utterance",
        [
            "bạn làm được gì",
            "ViOla làm được những gì thế",
            "bạn giúp được gì cho tôi",
            "bạn hỗ trợ được gì ạ",
            "bạn có thể làm gì",
            "what can you do",
        ],
    )
    def test_a_capability_question_asks_what_viola_offers(self, utterance: str) -> None:
        assert detect_self_introduction_request(utterance) is SelfIntroKind.CAPABILITY

    @pytest.mark.parametrize(
        "utterance",
        [
            "bạn là ai",
            "bạn tên gì",
            "ViOla là gì vậy",
            "Vi O La là ai?",
            "giới thiệu về bạn đi",
            "tự giới thiệu chút xem nào",
            "who are you",
        ],
    )
    def test_an_identity_question_asks_who_viola_is(self, utterance: str) -> None:
        assert detect_self_introduction_request(utterance) is SelfIntroKind.IDENTITY

    def test_asking_both_at_once_gets_the_capability_answer(self) -> None:
        # "Bạn là ai, làm được gì" is really the second question — naming the
        # two things on offer is the half that moves the call forward.
        assert detect_self_introduction_request("bạn là ai, làm được gì thế") is SelfIntroKind.CAPABILITY

    @pytest.mark.parametrize(
        "utterance",
        [
            # Ordinary booking turns. A false positive here costs a whole turn.
            "Đặt xe từ Hồ Gươm đến Times City",
            "cho tôi xe 7 chỗ",
            "đón tôi ở Ga Hà Nội",
            # Answers to ViOla's own questions, which are what surround these
            # phrases in a real call.
            "ai",
            "gì",
            "gì cơ",
            "đúng rồi",
            "",
            "   ",
        ],
    )
    def test_an_ordinary_turn_is_not_a_request_for_an_introduction(self, utterance: str) -> None:
        assert detect_self_introduction_request(utterance) is None

    def test_who_built_viola_is_left_to_the_scope_guard(self) -> None:
        # Which vendor and which model are behind the voice is not ViOla's to
        # disclose, so it gets the refusal rather than a friendly intro.
        assert detect_self_introduction_request("ai lập trình ra bạn") is None
        assert is_out_of_scope("ai lập trình ra bạn") is True
