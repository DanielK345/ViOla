"""Conversation orchestration: the deterministic state machine and its policy.

Imports ``src.core.engine.domain`` only. The API layer depends on this package; this
package must not depend on the API layer, so the whole conversation can be run
in a test with fake tools and a recording sink.
"""

from src.core.engine.conversation.flow import ActionKind, NextAction, next_action, read_back, summarize_for_operator
from src.core.nlu.address_extraction import ExtractedAddresses, address_or_none, extract_addresses
from src.core.nlu.affirmation import detect_affirmation
from src.core.nlu.closing import detect_cancel_ride_request, detect_end_call_request, detect_repeat_request
from src.core.nlu.intent import (
    IntentGuess,
    SelfIntroKind,
    classify_intent,
    detect_handoff_request,
    detect_self_introduction_request,
)
from src.core.nlu.vehicle_match import detect_vehicle

from . import prompts
from .endpointing import EndpointingConfig, Turn, TurnAggregator
from .extraction import Extraction, Extractor, KeywordExtractor, LlmExtractor
from .machine import (
    ConversationConfig,
    ConversationMachine,
    ConversationSink,
    ConversationTools,
)
from .schedule import VN_TZ, named_time_window, parse_schedule

__all__ = [
    "address_or_none",
    "prompts",
    "ActionKind",
    "ConversationConfig",
    "ConversationMachine",
    "ConversationSink",
    "ConversationTools",
    "EndpointingConfig",
    "Extraction",
    "Extractor",
    "KeywordExtractor",
    "LlmExtractor",
    "ExtractedAddresses",
    "IntentGuess",
    "NextAction",
    "SelfIntroKind",
    "VN_TZ",
    "classify_intent",
    "detect_affirmation",
    "detect_cancel_ride_request",
    "detect_end_call_request",
    "detect_handoff_request",
    "detect_repeat_request",
    "detect_self_introduction_request",
    "detect_vehicle",
    "extract_addresses",
    "named_time_window",
    "next_action",
    "parse_schedule",
    "read_back",
    "summarize_for_operator",
    "Turn",
    "TurnAggregator",
]
