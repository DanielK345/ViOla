"""Compare the two Vietnamese rule sets that survive in ``src/core/nlu``.

The engine's rules (``affirmation``, ``vehicle_match``, ``address_extraction``) and
BookingTask's legacy rules (``confirmation``, ``vehicle``, ``route_extraction``) answer
overlapping questions. This harvests every string literal from both test suites, runs
each through both sides and lists where they disagree, so a merge decision rests on
data. Run: ``python scripts/nlu_differential.py [--out reports/nlu-merge/differential.md]``.
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.engine.domain import VehicleOption  # noqa: E402
from src.core.nlu.address_extraction import extract_addresses  # noqa: E402
from src.core.nlu.affirmation import detect_affirmation  # noqa: E402
from src.core.nlu.confirmation import is_explicit_confirmation  # noqa: E402
from src.core.nlu.route_extraction import extract_complete_route  # noqa: E402
from src.core.nlu.vehicle import extract_vehicle_type  # noqa: E402
from src.core.nlu.vehicle_match import detect_vehicle  # noqa: E402

SOURCES = (
    "tests/test_core/engine/test_policy.py",
    "tests/test_core/engine/test_machine.py",
    "tests/test_voice_agent/test_booking_task.py",
)
VEHICLES = [
    VehicleOption(id="MOTORBIKE", label="Xe máy", seats=1, base_fare=1, per_km=1),
    VehicleOption(id="CAR_4", label="Xe 4 chỗ", seats=4, base_fare=1, per_km=1),
    VehicleOption(id="CAR_7", label="Xe 7 chỗ", seats=7, base_fare=1, per_km=1),
    VehicleOption(id="LUXURY", label="Xe cao cấp", seats=4, base_fare=1, per_km=1),
]


def harvest() -> list[str]:
    seen: dict[str, None] = {}
    for rel in SOURCES:
        for node in ast.walk(ast.parse((ROOT / rel).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = " ".join(node.value.split())
                if 2 <= len(text.split()) <= 25 and "\n" not in node.value and not text.startswith(("src.", "http")):
                    seen[text] = None
    return list(seen)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="reports/nlu-merge/differential.md")
    args = parser.parse_args()
    corpus = harvest()
    rows: dict[str, list[str]] = {"confirmation": [], "vehicle": [], "route": []}
    agree = dict.fromkeys(rows, 0)
    for text in corpus:
        engine_yes = detect_affirmation(text) is True
        legacy_yes = is_explicit_confirmation(text)
        if engine_yes or legacy_yes:
            if engine_yes == legacy_yes:
                agree["confirmation"] += 1
            else:
                rows["confirmation"].append(f"| {text} | {'yes' if engine_yes else 'no'} | {'yes' if legacy_yes else 'no'} |")
        engine_v = detect_vehicle(text, VEHICLES)
        legacy_v = extract_vehicle_type(text)
        if engine_v or legacy_v:
            if engine_v == legacy_v:
                agree["vehicle"] += 1
            else:
                rows["vehicle"].append(f"| {text} | {engine_v} | {legacy_v} |")
        engine_r = extract_addresses(text)
        engine_pair = (engine_r.pickup, engine_r.destination) if engine_r.pickup and engine_r.destination else None
        legacy_pair = extract_complete_route(text)
        if engine_pair or legacy_pair:
            if engine_pair and legacy_pair and [s.casefold() for s in engine_pair] == [s.casefold() for s in legacy_pair]:
                agree["route"] += 1
            else:
                rows["route"].append(f"| {text} | {engine_pair} | {legacy_pair} |")
    out = [f"# NLU differential (engine vs legacy BookingTask rules)\n\nCorpus: {len(corpus)} string literals harvested from {', '.join(SOURCES)}.\n"]
    for name, items in rows.items():
        out.append(f"\n## {name}: {agree[name]} agree, {len(items)} disagree\n\n| utterance | engine | legacy |\n|---|---|---|")
        out.extend(items)
    path = ROOT / args.out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print({k: (agree[k], len(v)) for k, v in rows.items()}, "->", path)


if __name__ == "__main__":
    main()
