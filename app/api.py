"""HTTP layer: thin wrapper around the pure validation functions."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .clip_align import (
    RequestedClip,
    SensitiveSpan,
    SubtitleLine,
    Word,
    validate_clips,
)
from .config import get_settings
from .db import get_session
from .persist import persist_clip_script_version
from .schemas import ClipValidationRequest, ClipValidationResponse

router = APIRouter(prefix="/api/v1/ip", tags=["ip-clips"])


@router.post("/clip-validations", response_model=ClipValidationResponse)
def validate_clip_request(
    payload: ClipValidationRequest,
    session: Session = Depends(get_session),
) -> ClipValidationResponse:
    settings = get_settings()
    subtitles = [
        SubtitleLine(
            index=line.index,
            start_ms=line.start_ms,
            end_ms=line.end_ms,
            text=line.text,
            words=tuple(Word(start_ms=w.start_ms, end_ms=w.end_ms, text=w.text) for w in line.words),
        )
        for line in payload.subtitles
    ]
    clips = [
        RequestedClip(
            clip_id=clip.clip_id, start_ms=clip.start_ms, end_ms=clip.end_ms,
            rank=clip.rank, title=clip.title,
        )
        for clip in payload.requested_clips
    ]
    spans = [
        SensitiveSpan(
            start_ms=span.start_ms, end_ms=span.end_ms,
            disposition=span.disposition, label=span.label,
        )
        for span in payload.sensitive_spans
    ]
    report = validate_clips(
        subtitles,
        clips,
        spans,
        min_ms=settings.min_clip_ms,
        max_ms=settings.max_clip_ms,
        pause_ms=settings.pause_ms,
        overlap_ratio=settings.overlap_ratio,
    )
    if not payload.persist:
        return ClipValidationResponse(report=report.to_dict(), persisted=False)
    row = persist_clip_script_version(
        session,
        org_id=payload.org_id,
        site_id=payload.site_id,
        source_task_id=payload.source_task_id,
        created_by=payload.created_by,
        report=report,
    )
    session.commit()
    return ClipValidationResponse(
        report=report.to_dict(),
        persisted=True,
        output_version_id=row.id,
        version_no=row.version_no,
    )
