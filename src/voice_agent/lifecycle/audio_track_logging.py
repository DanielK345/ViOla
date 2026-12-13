"""Log room audio tracks for call diagnostics."""

from __future__ import annotations

from livekit import rtc
from livekit.agents import (
    JobContext,
)

from src.voice_agent.observability import SessionEventLog


def register_room_audio_track_logging(ctx: JobContext, event_log: SessionEventLog) -> None:
    """Log each audio publication once so overlapping voices have an owner and SID."""

    room = ctx.room

    def emit_audio_track(action: str, direction: str, publication: object, participant: object) -> None:
        if getattr(publication, "kind", None) != rtc.TrackKind.KIND_AUDIO:
            return
        event_log.emit(
            "room_audio_track",
            action=action,
            direction=direction,
            owner_identity=getattr(participant, "identity", None),
            owner_sid=getattr(participant, "sid", None),
            track_sid=getattr(publication, "sid", None),
            track_name=getattr(publication, "name", None),
            muted=getattr(publication, "muted", None),
        )

    def on_local_track_published(publication: object, _: object) -> None:
        emit_audio_track("published", "outgoing", publication, room.local_participant)

    def on_local_track_unpublished(publication: object) -> None:
        emit_audio_track("unpublished", "outgoing", publication, room.local_participant)

    def on_track_published(publication: object, participant: object) -> None:
        emit_audio_track("published", "incoming", publication, participant)

    def on_track_unpublished(publication: object, participant: object) -> None:
        emit_audio_track("unpublished", "incoming", publication, participant)

    room.on("local_track_published", on_local_track_published)
    room.on("local_track_unpublished", on_local_track_unpublished)
    room.on("track_published", on_track_published)
    room.on("track_unpublished", on_track_unpublished)

    for publication in room.local_participant.track_publications.values():
        emit_audio_track("present", "outgoing", publication, room.local_participant)
    for participant in room.remote_participants.values():
        for publication in participant.track_publications.values():
            emit_audio_track("present", "incoming", publication, participant)
