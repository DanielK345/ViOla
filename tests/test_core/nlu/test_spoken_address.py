"""A spoken address is written out before it reaches a geocoder."""

from __future__ import annotations

import pytest

from src.core.nlu.spoken_address import normalize_spoken_address


@pytest.mark.parametrize(
    ("spoken", "written"),
    [
        # The slash, said three ways, and numbers said as words.
        ("số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi", "số 12/3 ngõ 45 Nguyễn Trãi"),
        ("một trăm hai mươi ba suyệt bốn Lê Văn Sĩ quận ba", "123/4 Lê Văn Sĩ quận 3"),
        ("hẻm hai lăm trên bảy trên ba Nguyễn Văn Cừ", "hẻm 25/7/3 Nguyễn Văn Cừ"),
        ("số tám ngách mười hai xẹt ba tư ngõ năm sáu Láng Hạ", "số 8 ngách 12/34 ngõ 56 Láng Hạ"),
        ("12 gạch chéo 3 Phố Huế", "12/3 Phố Huế"),
        ("123 xuyệt 4 Lê Văn Sỹ quận 3", "123/4 Lê Văn Sỹ quận 3"),
        ("12 / 3 ngõ 45", "12/3 ngõ 45"),
        # Numbers with a size word, and plain digits read one at a time.
        ("số một trăm linh năm Trần Duy Hưng", "số 105 Trần Duy Hưng"),
        ("nhà một hai ba Nguyễn Trãi", "nhà 123 Nguyễn Trãi"),
        ("số hai nghìn", "số 2000"),
        ("phường mười hai, quận gò vấp", "phường 12, quận gò vấp"),
        # "một trăm hai" is said for 120; 102 is "một trăm linh hai".
        ("số một trăm hai Nguyễn Trãi", "số 120 Nguyễn Trãi"),
        ("số một trăm linh hai Nguyễn Trãi", "số 102 Nguyễn Trãi"),
    ],
)
def test_a_spoken_address_is_written_out(spoken: str, written: str) -> None:
    assert normalize_spoken_address(spoken) == written


def test_the_case_a_recognizer_writes_is_kept() -> None:
    assert normalize_spoken_address("SỐ MƯỜI HAI XẸT BA NGÕ BỐN MƯƠI LĂM NGUYỄN TRÃI") == "SỐ 12/3 NGÕ 45 NGUYỄN TRÃI"


@pytest.mark.parametrize(
    "text",
    [
        "quận Hai Bà Trưng",
        "quận Ba Đình",
        "Ba La Hà Đông",
        "Năm Căn",
        "đường Ba Tháng Hai",
        "số ba tháng hai",
        "số hai mươi tháng chín",
        "trên đường Láng",
        "Times City",
        "Hồ Gươm",
        "12/3 ngõ 45 Nguyễn Trãi",
        "",
    ],
)
def test_nothing_else_is_touched(text: str) -> None:
    assert normalize_spoken_address(text) == text


def test_a_name_that_starts_with_a_number_word_is_not_part_of_the_number() -> None:
    assert normalize_spoken_address("số năm Hai Bà Trưng") == "số 5 Hai Bà Trưng"


@pytest.mark.parametrize(
    "text",
    [
        "số một nghìn hai",  # 1,200 or 1,002: not guessed
        "ngõ không ba",  # a number does not start with "không"
        "hai trăm ba trăm",  # not a number
    ],
)
def test_an_unclear_number_is_left_as_said(text: str) -> None:
    assert normalize_spoken_address(text) == text


def test_a_separator_word_between_a_number_and_a_non_number_stays_a_word() -> None:
    assert normalize_spoken_address("nhà hai lăm trên đường ba") == "nhà 25 trên đường ba"
