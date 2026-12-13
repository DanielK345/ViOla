"""Write the JSON Schemas of the booking snapshot and UI commands to ``contracts/``.

The schemas are the single source for the frontend types (Phase 4) and for the
drift test in ``tests/test_core/test_contracts.py``.

    uv run python scripts/export_contract_schemas.py          # rewrite the files
    uv run python scripts/export_contract_schemas.py --check  # exit 1 on drift
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.core.commands import COMMAND_ADAPTER  # noqa: E402
from src.core.domain.snapshot import BookingSnapshotV2  # noqa: E402

CONTRACTS = ROOT / "contracts"


def build_schemas() -> dict[str, dict[str, object]]:
    return {
        "alosm.booking_state.v2.schema.json": BookingSnapshotV2.model_json_schema(),
        "alosm.commands.v1.schema.json": COMMAND_ADAPTER.json_schema(),
    }


def render(schema: dict[str, object]) -> str:
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if committed schemas differ")
    args = parser.parse_args()
    drift = []
    for name, schema in build_schemas().items():
        path = CONTRACTS / name
        text = render(schema)
        if args.check:
            if not path.exists() or json.loads(path.read_text(encoding="utf-8")) != schema:
                drift.append(name)
        else:
            CONTRACTS.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)}")
    if drift:
        print("contract schema drift: " + ", ".join(drift), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
