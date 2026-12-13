"""Console logging setup for the LiveKit worker process."""

from __future__ import annotations

import logging

_NOISY_WORKER_LOGGERS = ("grpc", "grpc._cython.cygrpc", "livekit.agents")

def _configure_worker_console_logging() -> None:
    """Keep the terminal focused on application voice events and real failures."""

    for logger_name in _NOISY_WORKER_LOGGERS:
        logging.getLogger(logger_name).setLevel(logging.WARNING)
    for logger_name in (
        "src.voice_agent.observability",
        "src.voice_agent.persistence",
        "src.voice_agent.tasks.booking",
        "src.voice_agent.state_sync",
        "src.backend.services.booking_service",
    ):
        logging.getLogger(logger_name).setLevel(logging.INFO)
