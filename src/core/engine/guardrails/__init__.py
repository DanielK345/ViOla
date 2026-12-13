"""Pure-logic guardrails: input, LLM and output layers.

``src.core.engine.guardrails`` depends on nothing but the standard library, so the
rules are exercised in unit tests with no network and no web framework
(``AGENTS.md``). The gateway and the conversation machine call these from
the thin points where a guard belongs; everything else in the repo —
booking guard, idempotency, PII redaction, HITL fail-safe — is already in
place and is reused rather than duplicated (``docs/specs/10-security.md``).
"""

from .input import AudioBudget
from .llm import InjectionScanner, ScanResult
from .scope import is_out_of_scope

__all__ = ["AudioBudget", "InjectionScanner", "ScanResult", "is_out_of_scope"]
