"""PostgreSQL integration: migration + append-only version writing.

These tests require ``IP_CLIP_TEST_DATABASE_URL`` (a disposable PostgreSQL 16
database) and are skipped otherwise.  They recreate the schema from scratch so
the Alembic migration is exercised against an empty database on every run.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.clip_align import RequestedClip, SubtitleLine, validate_clips
from app.persist import persist_clip_script_version

DATABASE_URL = os.environ.get("IP_CLIP_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="set IP_CLIP_TEST_DATABASE_URL to run PostgreSQL tests"
)
PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def engine():
    assert DATABASE_URL is not None
    eng = create_engine(DATABASE_URL, pool_pre_ping=True)
    with eng.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS ip_output_versions CASCADE"))
        connection.execute(text("DROP TABLE IF EXISTS alembic_version CASCADE"))
    env = {**os.environ, "IP_CLIP_DATABASE_URL": DATABASE_URL}
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(PROJECT_ROOT), env=env, capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    yield eng
    eng.dispose()


def _report():
    subtitles = [
        SubtitleLine(index=i, start_ms=i * 10_000, end_ms=(i + 1) * 10_000, text=f"第{i + 1}句。")
        for i in range(4)
    ]
    return validate_clips(subtitles, [RequestedClip("P1", 10_000, 22_000, 1)])


def test_migration_creates_expected_columns(engine) -> None:
    inspector = inspect(engine)
    assert "ip_output_versions" in inspector.get_table_names()
    assert "alembic_version" in inspector.get_table_names()
    columns = {column["name"] for column in inspector.get_columns("ip_output_versions")}
    expected = {
        "id", "org_id", "site_id", "output_type", "source_task_id", "version_no",
        "payload", "created_at", "created_by", "updated_at", "deleted_at",
    }
    assert expected <= columns


def test_persist_appends_versions_and_rolls_back(engine) -> None:
    session_factory = sessionmaker(bind=engine)
    org_id, site_id, task_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with session_factory() as session:
        first = persist_clip_script_version(
            session, org_id=org_id, site_id=site_id, source_task_id=task_id,
            created_by=user_id, report=_report(),
        )
        session.flush()
        assert first.output_type == "clip_script"
        assert first.version_no == 1
        assert first.deleted_at is None
        assert first.created_at.utcoffset().total_seconds() == 0

        second = persist_clip_script_version(
            session, org_id=org_id, site_id=site_id, source_task_id=task_id,
            created_by=user_id, report=_report(),
        )
        session.flush()
        assert second.version_no == 2
        assert second.payload["clips"][0]["status"] == "kept"
        assert second.payload["stats"]["kept"] == 1
        assert second.payload["clips"][0]["duration_ms"] == 30_000
        session.rollback()

    with engine.connect() as connection:
        count = connection.scalar(text("SELECT count(*) FROM ip_output_versions"))
    assert count == 0
