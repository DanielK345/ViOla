"""The geocoder is asked for the written address; the slot keeps what the customer said."""

from __future__ import annotations

from tests.test_core.engine.test_machine import started


async def _recording(machine) -> list[str]:  # noqa: ANN001 - the machine type is private to the harness
    queries: list[str] = []
    inner = machine._tools.search_address  # noqa: SLF001 - reading the query the machine sends

    async def record(payload):  # noqa: ANN001, ANN202
        queries.append(payload.query)
        return await inner(payload)

    machine._tools.search_address = record  # noqa: SLF001
    return queries


class TestTheQuerySentToTheGeocoder:
    async def test_a_spoken_house_number_is_sent_as_digits(self) -> None:
        machine, _ = await started()
        queries = await _recording(machine)

        await machine.submit_utterance("Đặt xe từ số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi đến Times City")

        assert "số 12/3 ngõ 45 Nguyễn Trãi" in queries
        assert "Times City" in queries

    async def test_the_slot_keeps_the_customers_own_words(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi đến Times City")

        assert machine.snapshot.pickup.raw == "số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi"

    async def test_an_address_with_nothing_to_convert_is_sent_unchanged(self) -> None:
        machine, _ = await started()
        queries = await _recording(machine)

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        assert queries[:2] == ["Hồ Gươm", "Times City"]
