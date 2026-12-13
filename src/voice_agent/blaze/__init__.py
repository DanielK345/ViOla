"""Blaze realtime speech adapters for the LiveKit worker.

The wire contract (ADR 0002 in the ViOla repository) is ported unchanged from
``viola_providers/blaze_stt.py`` and ``blaze_tts.py``; only the surface differs: these classes
implement LiveKit's ``stt.STT`` / ``tts.TTS`` so an ``AgentSession`` can use them directly.
"""

from src.voice_agent.blaze.stt import BlazeSTT
from src.voice_agent.blaze.tts import BlazeTTS

__all__ = ["BlazeSTT", "BlazeTTS"]
