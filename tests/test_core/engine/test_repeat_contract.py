"""The front end's chips must be phrases this server actually intercepts.

`web-v2` lists, in `src/lib/call-copy.ts`, the phrases it is willing to
offer while an address slot is open. That list is only safe because
`ConversationMachine` catches each phrase *before* the extractor — otherwise
the turn reaches the geocoder, and a geocoder asked for a place always finds
one. That is how «Nhắc lại giúp tôi» once became a pickup at "Ban nhạc Lai Anh
Thuận".

The two sides live in different languages, so nothing but a test can hold them
together. This reads the strings out of the TypeScript source and asserts the
Python detectors still recognise them. Change the copy on either side without
the other and this fails.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.engine.conversation import (
    detect_affirmation,
    detect_handoff_request,
    detect_repeat_request,
)

_ROOT = Path(__file__).resolve().parents[2]
_FRONTENDS = ("web-v2",)

#: `const ASK_FOR_HUMAN: QuickSay = { text: 'Cho tôi gặp tổng đài viên', alt: true }`
_CHIP = re.compile(r"const\s+(ASK_FOR_HUMAN|ASK_TO_REPEAT)\s*:\s*QuickSay\s*=\s*\{\s*text:\s*'([^']+)'")

#: Which detector has to claim each chip.
_DETECTOR = {
    "ASK_FOR_HUMAN": detect_handoff_request,
    "ASK_TO_REPEAT": detect_repeat_request,
}


def _call_copy_paths() -> list[Path]:
    found = [_ROOT / name / "src" / "lib" / "call-copy.ts" for name in _FRONTENDS]
    return [path for path in found if path.exists()]


def _chips(path: Path) -> dict[str, str]:
    return dict(_CHIP.findall(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("path", _call_copy_paths(), ids=lambda p: p.parts[-4])
def test_every_offered_chip_is_intercepted_before_the_extractor(path: Path) -> None:
    chips = _chips(path)
    assert chips, f"no QuickSay constants found in {path} — did the shape change?"

    for name, phrase in chips.items():
        detector = _DETECTOR[name]
        assert detector(phrase), (
            f"{path.parts[-4]} offers «{phrase}» as {name}, but "
            f"{detector.__name__} does not match it — the gateway would send it "
            f"to the geocoder and set it as an address."
        )


@pytest.mark.parametrize("path", _call_copy_paths(), ids=lambda p: p.parts[-4])
def test_the_dialog_decline_still_reads_as_a_denial(path: Path) -> None:
    """«Tiếp tục gọi» sends a plain utterance; the machine has to read it.

    When the hang-up question came from the customer's voice, the gateway is
    holding ``end_request=PENDING`` and the dialog's «Tiếp tục gọi» answers it
    by saying ``DECLINE_END_CALL`` back — there is no dedicated command. If
    ``detect_affirmation`` ever stopped reading that exact string as a denial,
    pressing the button would clear the dialog and leave the question standing
    on the server, and the customer's next sentence would answer it instead.
    """
    source = path.read_text(encoding="utf-8")
    found = re.search(r"DECLINE_END_CALL\s*=\s*'([^']+)'", source)
    if found is None:
        pytest.skip(f"{path.parts[-4]} does not define DECLINE_END_CALL")

    phrase = found.group(1)
    assert detect_affirmation(phrase) is False, (
        f"{path.parts[-4]} sends «{phrase}» to decline the hang-up question, but "
        f"detect_affirmation does not read it as a denial"
    )


@pytest.mark.parametrize("path", _call_copy_paths(), ids=lambda p: p.parts[-4])
def test_the_whitelist_names_exactly_the_chips_it_defines(path: Path) -> None:
    """`INTERCEPTED_BEFORE_GEOCODING` is what the FE test checks against.

    A chip defined but left out of it would be refused by the front end's own
    test; a name in it that no chip defines is dead weight that would let a
    future phrase in unexamined.
    """
    source = path.read_text(encoding="utf-8")
    block = re.search(r"INTERCEPTED_BEFORE_GEOCODING[^=]*=\s*\[(.*?)\]", source, re.S)
    assert block, f"whitelist not found in {path}"

    listed = set(re.findall(r"(\w+)\.text", block.group(1)))
    assert listed == set(_chips(path)), (
        f"{path.parts[-4]}: whitelist {sorted(listed)} does not match the chips defined {sorted(_chips(path))}"
    )
