"""``src.core`` must stay framework-free so it can be hosted by any runtime."""

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "core"
FORBIDDEN_PREFIXES = ("livekit", "fastapi", "sqlalchemy", "src.voice_agent", "src.backend", "src.frontend")

# Known coupling, removed in Phase 3 when places go behind the PlaceService port.
ALLOWED = {("nlu/place_query.py", "src.backend.services.place_search_service")}


def _imported_modules(path: Path) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return modules


def test_core_does_not_import_frameworks_or_runtime_packages() -> None:
    violations = []
    for path in sorted(CORE.rglob("*.py")):
        relative = path.relative_to(CORE).as_posix()
        for module in _imported_modules(path):
            if module.startswith(FORBIDDEN_PREFIXES) and (relative, module) not in ALLOWED:
                violations.append(f"{relative} imports {module}")
    assert not violations, "\n".join(violations)
