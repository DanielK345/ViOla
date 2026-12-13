"""Report source files that exceed the module-length budget.

Budget (see docs/REFACTOR_VIOLA_INTEGRATION_PLAN.md, section 4.5):
  * Python modules:               500 lines
  * React components (.tsx):      400 lines
  * Other TypeScript (.ts):       500 lines

Files over budget must be listed in ``scripts/module_length_allowlist.txt`` with a
reason. By default the script only warns (exit 0). ``--strict`` exits 1 when a
file is over budget and not allowlisted, or when an allowlist entry is stale
(file missing, or no longer over budget).

Usage:
    python scripts/check_module_length.py [--strict] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = ROOT / "scripts" / "module_length_allowlist.txt"

SCAN_DIRS = ("src",)
SKIP_PARTS = {"node_modules", "__pycache__", "dist", "build", ".venv", "coverage"}
LIMITS = {".py": 500, ".tsx": 400, ".ts": 500}
TEST_MARKERS = (".test.", ".spec.")


def line_count(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for _ in handle)


def scan() -> dict[str, tuple[int, int]]:
    """Return {relative_path: (lines, limit)} for every file over budget."""

    over: dict[str, tuple[int, int]] = {}
    for scan_dir in SCAN_DIRS:
        for path in sorted((ROOT / scan_dir).rglob("*")):
            limit = LIMITS.get(path.suffix)
            if limit is None or not path.is_file():
                continue
            if SKIP_PARTS & set(path.relative_to(ROOT).parts):
                continue
            if any(marker in path.name for marker in TEST_MARKERS):
                continue
            lines = line_count(path)
            if lines > limit:
                over[path.relative_to(ROOT).as_posix()] = (lines, limit)
    return over


def load_allowlist() -> dict[str, str]:
    """Parse ``path | reason`` lines; ``#`` starts a comment."""

    entries: dict[str, str] = {}
    if not ALLOWLIST.exists():
        return entries
    for raw in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        path, _, reason = line.partition("|")
        entries[path.strip()] = reason.strip()
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict", action="store_true", help="exit 1 on violations or stale allowlist entries")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    args = parser.parse_args()

    over = scan()
    allowed = load_allowlist()

    violations = {p: v for p, v in over.items() if p not in allowed}
    missing_reason = [p for p in allowed if not allowed[p]]
    stale = [p for p in allowed if p not in over]

    if args.json:
        print(
            json.dumps(
                {
                    "over_budget": {p: {"lines": v[0], "limit": v[1]} for p, v in over.items()},
                    "violations": sorted(violations),
                    "allowlisted": sorted(p for p in over if p in allowed),
                    "stale_allowlist": sorted(stale),
                    "allowlist_without_reason": sorted(missing_reason),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(f"{len(over)} file(s) over budget; {len(over) - len(violations)} allowlisted; {len(violations)} not.")
        for path, (lines, limit) in sorted(violations.items(), key=lambda item: -item[1][0]):
            print(f"  OVER      {lines:>5} > {limit}  {path}")
        for path in stale:
            print(f"  STALE     allowlist entry no longer over budget or missing: {path}")
        for path in missing_reason:
            print(f"  NO REASON allowlist entry has no reason: {path}")

    if violations:
        label = "ERROR" if args.strict else "WARNING"
        print(f"{label}: {len(violations)} file(s) exceed the module-length budget.", file=sys.stderr)
    if args.strict and (violations or stale or missing_reason):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
