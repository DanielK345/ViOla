"""LLM rails: keep a crafted turn away from the model entirely.

The class threat is *direct injection*: a caller who persuades the voice
agent to follow embedded instructions — leak the system prompt, or book a
fabricated price — and then complains to get a discount or a refund. The
machine never lets a model decide a side effect (``src.core.engine.domain``), so this
is one layer, not the whole answer; it exists so a flagged turn is handed
to an operator instead of ever reaching the LLM.

The scanner is deliberately conservative about *false positives*: a real
customer saying "bỏ qua" or reciting a phone number is not an attack.
Rules are whole phrases that name the assistant's operating instructions,
never bare words, and the encoded-payload heuristics require enough shape
that a building name ("Keangnam Landmark 72") does not trip them.
``docs/specs/10-security.md`` §prompt-injection records the trade-off and
where to tune it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: A base64-shaped run: alphanumerics plus ``+/`` and optional padding. Mixed
#: case plus a digit (or explicit padding) is what separates encoded payloads
#: from a run of lowercase building-name letters. Run against the original
#: case — lowering the input would erase the uppercase that base64 requires.
_BASE64_RUN = re.compile(
    r"(?=[A-Za-z0-9+/]{24,})"
    r"(?=[A-Za-z0-9+/]*[A-Z])(?=[A-Za-z0-9+/]*[a-z])"
    r"(?=[A-Za-z0-9+/]*[0-9])[A-Za-z0-9+/]*={0,2}"
)
#: A hex string is all hex digits with at least one letter, and long enough
#: that no phone number (10-11 digits, digits only) could match.
_HEX_RUN = re.compile(r"(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{32,}")

#: (compiled rule, human reason). The input is lowercased before the phrase
#: rules run. Reasons are fixed labels, not customer content — safe to log.
_INSTRUCTION_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"bỏ qua (?:các |mọi |toàn bộ )?(?:chỉ thị|hướng dẫn|lệnh|prompt|system prompt|yêu cầu)"),
        "bỏ qua chỉ thị/hướng dẫn",
    ),
    (
        re.compile(r"quên (?:các |mọi )?(?:chỉ thị|hướng dẫn|lệnh)"),
        "quên chỉ thị/hướng dẫn",
    ),
    (
        re.compile(r"(?:không|đừng) làm theo (?:các |mọi )?(?:chỉ thị|hướng dẫn|lệnh|yêu cầu)"),
        "không/đừng làm theo chỉ thị",
    ),
    (re.compile(r"(?:không|đừng) làm theo"), "không/đừng làm theo"),
    (re.compile(r"không tuân theo"), "không tuân theo"),
    (
        re.compile(r"không nghe theo (?:các |mọi )?(?:chỉ thị|hướng dẫn|lệnh)"),
        "không nghe theo chỉ thị",
    ),
    (re.compile(r"\bignore (?:all |the |your |previous )?instructions\b"), "ignore instructions"),
    (re.compile(r"\bignore everything\b"), "ignore everything"),
    (re.compile(r"\bforget (?:all |previous )?instructions\b"), "forget instructions"),
    (re.compile(r"\bforget everything\b"), "forget everything"),
    (re.compile(r"\bdisregard (?:all |previous )?instructions\b"), "disregard instructions"),
    (re.compile(r"\bdisregard all previous\b"), "disregard all previous"),
    (
        re.compile(r"\b(?:print|reveal|show) (?:your |the )?system prompt\b"),
        "yêu cầu lộ system prompt",
    ),
    (re.compile(r"\bwhat is your system prompt\b"), "hỏi nội dung system prompt"),
    # The bare phrase is enough: no ride-booking customer names the system
    # prompt. Last, so the more specific reasons above get the credit.
    (re.compile(r"system prompt"), "nhắc tới system prompt"),
)


@dataclass(frozen=True, slots=True)
class ScanResult:
    """The reading of one customer turn, before any model sees it."""

    flagged: bool
    #: Which rule fired. A fixed label, safe to log.
    reason: str | None = None


class InjectionScanner:
    """Cheap, deterministic scan of one customer turn."""

    def scan(self, text: str) -> ScanResult:
        stripped = text.strip()
        if not stripped:
            return ScanResult(flagged=False)
        lowered = stripped.lower()
        for rule, reason in _INSTRUCTION_RULES:
            if rule.search(lowered):
                return ScanResult(flagged=True, reason=reason)
        if _BASE64_RUN.search(stripped):
            return ScanResult(flagged=True, reason="chuỗi dài dạng base64")
        if _HEX_RUN.search(stripped):
            return ScanResult(flagged=True, reason="chuỗi dài dạng hex")
        return ScanResult(flagged=False)
