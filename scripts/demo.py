"""End-to-end demo: validate a mixed batch of clips (optionally persist it)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clip_align import RequestedClip, SensitiveSpan, SubtitleLine, validate_clips


def build_demo() -> tuple[list[SubtitleLine], list[RequestedClip], list[SensitiveSpan]]:
    subtitles = [
        SubtitleLine(index=i, start_ms=i * 10_000, end_ms=(i + 1) * 10_000, text=f"演示句 {i + 1}。")
        for i in range(8)
    ]
    clips = [
        RequestedClip("P1", 5_000, 35_000, rank=1),
        RequestedClip("P2", 72_000, 78_000, rank=2),
        RequestedClip("P3", 40_000, 55_000, rank=3),
        RequestedClip("P4", 20_000, 55_000, rank=4),
        RequestedClip("P5", 41_000, 45_000, rank=5),
    ]
    spans = [SensitiveSpan(30_000, 35_000, disposition="pending", label="contact")]
    return subtitles, clips, spans


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--persist", action="store_true", help="write the report to PostgreSQL")
    args = parser.parse_args()

    subtitles, clips, spans = build_demo()
    report = validate_clips(subtitles, clips, spans)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))

    if args.persist:
        from sqlalchemy.orm import sessionmaker

        from app.db import get_engine
        from app.persist import persist_clip_script_version

        if not os.environ.get("IP_CLIP_DATABASE_URL"):
            print("IP_CLIP_DATABASE_URL is not set; skip persistence")
            return 1
        session_factory = sessionmaker(bind=get_engine())
        with session_factory() as session:
            row = persist_clip_script_version(
                session,
                org_id=uuid.uuid5(uuid.NAMESPACE_URL, "org-demo"),
                site_id=uuid.uuid5(uuid.NAMESPACE_URL, "site-demo"),
                source_task_id=uuid.uuid5(uuid.NAMESPACE_URL, "task-demo"),
                created_by=None,
                report=report,
            )
            session.commit()
            print(f"persisted ip_output_versions id={row.id} version_no={row.version_no}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
