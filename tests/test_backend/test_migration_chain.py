"""The Alembic chain stays short, linear and readable, and old databases still find their place in it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from src.backend.db.legacy_revisions import (
    LEGACY_TO_CURRENT,
    UNSUPPORTED_LEGACY,
    UnsupportedLegacyRevisionError,
    rewrite_legacy_revisions,
)

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_HEAD = "0009_runtime_settings"


@pytest.fixture(scope="module")
def scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))


def test_there_is_one_linear_chain_ending_at_the_expected_head(scripts: ScriptDirectory) -> None:
    assert scripts.get_heads() == [EXPECTED_HEAD]
    revisions = list(scripts.walk_revisions())
    assert all(isinstance(revision.down_revision, (str, type(None))) for revision in revisions), "no merge revisions"
    assert len({revision.down_revision for revision in revisions}) == len(revisions), "no branches"


def test_every_revision_is_numbered_in_order_and_fits_the_version_column(scripts: ScriptDirectory) -> None:
    ordered = list(reversed(list(scripts.walk_revisions())))
    for index, revision in enumerate(ordered, start=1):
        assert len(revision.revision) <= 32, revision.revision  # alembic_version.version_num is VARCHAR(32)
        assert revision.revision.startswith(f"{index:04d}_"), revision.revision
        assert Path(revision.path).name == f"{revision.revision}.py"


def test_legacy_ids_point_at_revisions_that_exist(scripts: ScriptDirectory) -> None:
    known = {revision.revision for revision in scripts.walk_revisions()}
    assert set(LEGACY_TO_CURRENT.values()) <= known
    assert not set(LEGACY_TO_CURRENT) & known, "a legacy id must never collide with a current id"
    assert not UNSUPPORTED_LEGACY & known
    assert not set(LEGACY_TO_CURRENT) & UNSUPPORTED_LEGACY


def _database(*stamped: str):
    engine = create_engine("sqlite://")
    connection = engine.connect()
    connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
    for version in stamped:
        connection.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": version})
    connection.commit()
    return connection


@pytest.mark.parametrize(("old", "new"), sorted(LEGACY_TO_CURRENT.items()))
def test_a_database_stamped_with_an_old_id_is_moved_to_the_equivalent_new_one(old: str, new: str) -> None:
    connection = _database(old)
    assert rewrite_legacy_revisions(connection) == {old: new}
    assert connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [new]


def test_current_ids_and_fresh_databases_are_left_alone() -> None:
    connection = _database("0005_livekit_voice_state")
    assert rewrite_legacy_revisions(connection) == {}
    assert connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [
        "0005_livekit_voice_state"
    ]
    fresh = create_engine("sqlite://").connect()
    assert rewrite_legacy_revisions(fresh) == {}


@pytest.mark.parametrize("old", sorted(UNSUPPORTED_LEGACY))
def test_a_squashed_intermediate_revision_stops_with_instructions(old: str) -> None:
    connection = _database(old)
    with pytest.raises(UnsupportedLegacyRevisionError, match=re.escape(old)):
        rewrite_legacy_revisions(connection)
    assert connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [old]
