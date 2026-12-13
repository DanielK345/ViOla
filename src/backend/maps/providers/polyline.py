"""Google/Goong encoded polyline (precision 5) decoding."""

from __future__ import annotations


def decode_polyline(value: str) -> list[tuple[float, float]]:
    """Return ``(lat, lng)`` points. Raises ``ValueError`` on a truncated string."""

    points: list[tuple[float, float]] = []
    index = latitude = longitude = 0
    try:
        while index < len(value):
            deltas: list[int] = []
            for _ in range(2):
                result = shift = 0
                while True:
                    byte = ord(value[index]) - 63
                    index += 1
                    result |= (byte & 0x1F) << shift
                    shift += 5
                    if byte < 0x20:
                        break
                deltas.append(~(result >> 1) if result & 1 else result >> 1)
            latitude += deltas[0]
            longitude += deltas[1]
            points.append((latitude / 1e5, longitude / 1e5))
    except IndexError as exc:
        raise ValueError("truncated polyline") from exc
    return points


def to_geojson_linestring(points: list[tuple[float, float]]) -> dict[str, object]:
    """GeoJSON wants ``[lng, lat]``; this matches what the OSRM provider returns."""

    return {"type": "LineString", "coordinates": [[lng, lat] for lat, lng in points]}
