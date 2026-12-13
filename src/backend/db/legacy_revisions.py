"""Rewrite the revision ids of databases migrated before the chain was cleaned up.

The chain was linearised and renamed: the empty merge revision went away and four
unreleased revisions were squashed into ``0008_ops_alignment``. A database stamped
with an old id would otherwise fail with "Can't locate revision". Each mapping below
points at the new revision whose schema is *identical* to what that old id had applied.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

LEGACY_TO_CURRENT: dict[str, str] = {
    "9e9b6f420a9a": "0003_durable_persistence",
    "acc88dbc1e83": "0006_route_quotes",
    "0006_livekit_handoff_context": "0007_livekit_handoff_room",
    "0011_voice_call_metadata": "0009_runtime_settings",
    "0008_viola_alignment": "0008_ops_alignment",
}

# Old ids whose applied set of changes no longer exists as a single revision. Guessing one would
# either skip a change or apply it twice, so these stop the migration with instructions instead.
UNSUPPORTED_LEGACY: frozenset[str] = frozenset(
    {
        "fc877ccd583a",
        "0007_handoff_seat_rules",
        "0008_runtime_settings",
        "0009_scheduled_booking_schedule",
        "0010_call_resolution_records",
    }
)


class UnsupportedLegacyRevisionError(RuntimeError):
    pass


def rewrite_legacy_revisions(connection: Connection) -> dict[str, str]:
    """Replace known old ids in ``alembic_version``; return what was rewritten."""
    if not connection.dialect.has_table(connection, "alembic_version"):
        connection.commit()  # end the read transaction so Alembic starts from a clean connection
        return {}
    stamped = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version"))]
    blocked = sorted(set(stamped) & UNSUPPORTED_LEGACY)
    if blocked:
        raise UnsupportedLegacyRevisionError(
            f"Database is stamped at {', '.join(blocked)}, an intermediate revision that was squashed. "
            "Upgrade it first with the previous release, or recreate the development database."
        )
    rewritten: dict[str, str] = {}
    for old in stamped:
        new = LEGACY_TO_CURRENT.get(old)
        if new is None:
            continue
        connection.execute(
            text("UPDATE alembic_version SET version_num = :new WHERE version_num = :old"),
            {"new": new, "old": old},
        )
        rewritten[old] = new
    connection.commit()
    return rewritten
