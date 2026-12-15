from collections.abc import AsyncIterable

import pytest

from src.voice_agent.tts_text import (
    address_slash_tts_transform,
    format_address_slashes,
    format_vietnamese_currency,
    vietnamese_currency_tts_transform,
)


def test_format_vietnamese_currency_reads_grouped_and_plain_amounts() -> None:
    assert format_vietnamese_currency("giá 32000 đồng") == "giá ba mươi hai nghìn đồng"
    assert format_vietnamese_currency("giá 15 250 đồng") == ("giá mười lăm nghìn hai trăm năm mươi đồng")
    assert format_vietnamese_currency("giá 15.250 VND") == ("giá mười lăm nghìn hai trăm năm mươi đồng")


def test_format_vietnamese_currency_does_not_change_eta_or_place_numbers() -> None:
    text = "Xe 4 chỗ đến Landmark 81 sau 12 phút"
    assert format_vietnamese_currency(text) == text


@pytest.mark.asyncio
async def test_currency_transform_handles_amount_split_across_chunks() -> None:
    async def chunks() -> AsyncIterable[str]:
        for chunk in ("Giá dự kiến 15", ".2", "50 đ", "ồng, tới sau 12 phút."):
            yield chunk

    result = "".join([chunk async for chunk in vietnamese_currency_tts_transform(chunks())])

    assert result == "Giá dự kiến mười lăm nghìn hai trăm năm mươi đồng, tới sau 12 phút."


def test_a_lane_address_is_said_with_tren_between_the_numbers() -> None:
    assert format_address_slashes("Điểm đón là 12/3 ngõ 45 Nguyễn Trãi") == "Điểm đón là 12 trên 3 ngõ 45 Nguyễn Trãi"
    assert format_address_slashes("hẻm 25/7/3 Nguyễn Văn Cừ") == "hẻm 25 trên 7 trên 3 Nguyễn Văn Cừ"
    assert format_address_slashes("số 8 ngách 12/34 ngõ 56") == "số 8 ngách 12 trên 34 ngõ 56"


def test_a_date_with_the_word_ngay_is_not_an_address() -> None:
    assert format_address_slashes("lúc 08:00 ngày 12/03") == "lúc 08:00 ngày 12/03"
    assert format_address_slashes("Ngày 12/03/2027") == "Ngày 12/03/2027"


def test_text_without_a_slash_number_is_unchanged() -> None:
    text = "Xe 4 chỗ đến Landmark 81 sau 12 phút, giá 32000 đồng. Đi/đến đều được."
    assert format_address_slashes(text) == text


async def _through_address_transform(*chunks: str) -> str:
    async def source() -> AsyncIterable[str]:
        for chunk in chunks:
            yield chunk

    return "".join([part async for part in address_slash_tts_transform(source())])


@pytest.mark.asyncio
async def test_an_address_split_across_chunks_is_still_converted() -> None:
    assert await _through_address_transform("Điểm đón là 12", "/", "3 ngõ 45") == "Điểm đón là 12 trên 3 ngõ 45"
    assert await _through_address_transform("hẻm 25/", "7/3", " Nguyễn Văn Cừ") == "hẻm 25 trên 7 trên 3 Nguyễn Văn Cừ"
    assert await _through_address_transform("1", "2", "/", "3") == "12 trên 3"


@pytest.mark.asyncio
async def test_a_date_split_right_after_ngay_stays_a_date() -> None:
    assert await _through_address_transform("lúc 8 giờ ngày ", "12/03") == "lúc 8 giờ ngày 12/03"
    assert await _through_address_transform("lúc 8 giờ ngày 12", "/03.") == "lúc 8 giờ ngày 12/03."


@pytest.mark.asyncio
async def test_a_stream_ending_on_a_number_still_delivers_it() -> None:
    assert await _through_address_transform("sau 12") == "sau 12"
    assert await _through_address_transform("Điểm đón 12/3") == "Điểm đón 12 trên 3"


@pytest.mark.asyncio
async def test_the_address_and_currency_transforms_work_in_sequence() -> None:
    async def source() -> AsyncIterable[str]:
        for chunk in ("Đón ở 12/3 ngõ 45, giá 32", "000 đồng."):
            yield chunk

    result = "".join([part async for part in vietnamese_currency_tts_transform(address_slash_tts_transform(source()))])
    assert result == "Đón ở 12 trên 3 ngõ 45, giá ba mươi hai nghìn đồng."
