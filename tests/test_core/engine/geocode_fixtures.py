"""Offline geocoder fixture.

Only public landmarks and synthetic street numbers — no real customer
addresses (``AGENTS.md``: no real PII in fixtures). Some queries deliberately
return several candidates so the disambiguation path stays exercised.

Kept byte-for-byte equivalent to ``web-v2/src/api/fake/geocoder-data.ts`` so
the web client behaves identically against the fake backend and against this
gateway. ``tests/contract/test_geocoder_parity.py`` pins that.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.core.engine.domain import AddressCandidate, normalize_query


@dataclass(frozen=True, slots=True)
class GeocodeFixture:
    #: Lowercase, accent-insensitive keywords matched against the query.
    keywords: tuple[str, ...]
    candidates: tuple[AddressCandidate, ...]


GEOCODE_FIXTURES: tuple[GeocodeFixture, ...] = (
    GeocodeFixture(
        keywords=("keangnam", "landmark 72", "pham hung"),
        candidates=(
            AddressCandidate(
                id="geo-keangnam-a",
                display_address="Keangnam Landmark 72 — Tòa A, Phạm Hùng",
                ward="Phường Mễ Trì",
                district="Quận Nam Từ Liêm",
                city="Hà Nội",
                lat=21.0175,
                lng=105.7842,
                confidence=0.62,
            ),
            AddressCandidate(
                id="geo-keangnam-b",
                display_address="Keangnam Landmark 72 — Tòa B, Phạm Hùng",
                ward="Phường Mễ Trì",
                district="Quận Nam Từ Liêm",
                city="Hà Nội",
                lat=21.0171,
                lng=105.7849,
                confidence=0.58,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("le loi", "lê lợi"),
        candidates=(
            AddressCandidate(
                id="geo-leloi-hcm",
                display_address="123 Lê Lợi, Bến Nghé",
                ward="Phường Bến Nghé",
                district="Quận 1",
                city="TP. Hồ Chí Minh",
                lat=10.7731,
                lng=106.7005,
                confidence=0.71,
            ),
            AddressCandidate(
                id="geo-leloi-hue",
                display_address="15 Lê Lợi, Vĩnh Ninh",
                ward="Phường Vĩnh Ninh",
                district="TP. Huế",
                city="Thừa Thiên Huế",
                lat=16.4637,
                lng=107.5909,
                confidence=0.55,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("noi bai", "san bay noi bai", "nội bài"),
        candidates=(
            AddressCandidate(
                id="geo-noibai",
                display_address="Sân bay quốc tế Nội Bài — Ga T1",
                district="Huyện Sóc Sơn",
                city="Hà Nội",
                lat=21.2212,
                lng=105.8072,
                confidence=0.96,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("tan son nhat", "tân sơn nhất", "san bay tan son nhat"),
        candidates=(
            AddressCandidate(
                id="geo-tsn",
                display_address="Sân bay quốc tế Tân Sơn Nhất — Ga quốc nội",
                district="Quận Tân Bình",
                city="TP. Hồ Chí Minh",
                lat=10.8188,
                lng=106.6519,
                confidence=0.95,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("ho guom", "hoan kiem", "hồ gươm", "hoàn kiếm"),
        candidates=(
            AddressCandidate(
                id="geo-hoankiem",
                display_address="Hồ Hoàn Kiếm, Đinh Tiên Hoàng",
                ward="Phường Hàng Trống",
                district="Quận Hoàn Kiếm",
                city="Hà Nội",
                lat=21.0287,
                lng=105.8524,
                confidence=0.93,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("times city", "minh khai"),
        candidates=(
            AddressCandidate(
                id="geo-timescity",
                display_address="Times City, 458 Minh Khai",
                ward="Phường Vĩnh Tuy",
                district="Quận Hai Bà Trưng",
                city="Hà Nội",
                lat=20.9955,
                lng=105.8676,
                confidence=0.92,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("benh vien bach mai", "bach mai", "bạch mai"),
        candidates=(
            AddressCandidate(
                id="geo-bachmai",
                display_address="Bệnh viện Bạch Mai, 78 Giải Phóng",
                ward="Phường Phương Đình",
                district="Quận Đống Đa",
                city="Hà Nội",
                lat=20.9976,
                lng=105.8408,
                confidence=0.94,
            ),
        ),
    ),
    GeocodeFixture(
        keywords=("ga ha noi", "ga hà nội", "le duan"),
        candidates=(
            AddressCandidate(
                id="geo-gahanoi",
                display_address="Ga Hà Nội, 120 Lê Duẩn",
                ward="Phường Cửa Nam",
                district="Quận Hoàn Kiếm",
                city="Hà Nội",
                lat=21.0245,
                lng=105.8412,
                confidence=0.94,
            ),
        ),
    ),
)


def lookup_address(query: str) -> list[AddressCandidate]:
    normalized = normalize_query(query)
    if len(normalized) < 2:
        return []

    for fixture in GEOCODE_FIXTURES:
        if any(normalize_query(keyword) in normalized for keyword in fixture.keywords):
            return [candidate.model_copy(deep=True) for candidate in fixture.candidates]
    return []
