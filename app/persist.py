"""Persistence entry point: append one validated clip_script output version."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .clip_align import ValidationReport
from .models import IpOutputVersion

OUTPUT_TYPE_CLIP_SCRIPT = "clip_script"


def _advisory_key(org_id: uuid.UUID, site_id: uuid.UUID, source_task_id: uuid.UUID) -> int:
    """Stable 63-bit key so concurrent writers serialise per task."""
    digest = uuid.uuid5(uuid.NAMESPACE_URL, f"{org_id}:{site_id}:{source_task_id}").bytes
    return int.from_bytes(digest[:8], "big") % (2**63)


def persist_clip_script_version(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    source_task_id: uuid.UUID,
    created_by: uuid.UUID | None,
    report: ValidationReport,
    now: datetime | None = None,
) -> IpOutputVersion:
    """Insert the next ``version_no`` for this (org, site, task) scope.

    The caller owns the transaction: commit or roll back explicitly.  A
    transaction-scoped advisory lock keeps concurrent appends deterministic.
    """
    moment = now or datetime.now(timezone.utc)
    session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": _advisory_key(org_id, site_id, source_task_id)},
    )
    current = session.scalar(
        select(func.max(IpOutputVersion.version_no)).where(
            IpOutputVersion.org_id == org_id,
            IpOutputVersion.site_id == site_id,
            IpOutputVersion.output_type == OUTPUT_TYPE_CLIP_SCRIPT,
            IpOutputVersion.source_task_id == source_task_id,
        )
    )
    row = IpOutputVersion(
        id=uuid.uuid4(),
        org_id=org_id,
        site_id=site_id,
        output_type=OUTPUT_TYPE_CLIP_SCRIPT,
        source_task_id=source_task_id,
        version_no=(current or 0) + 1,
        payload=report.to_dict(),
        created_at=moment,
        created_by=created_by,
        updated_at=moment,
    )
    session.add(row)
    session.flush()
    return row
