"""Shared invariants for AC3 (subtitle line timecodes)."""
from __future__ import annotations

from app.clip_align import ClipOutcome


def assert_timecodes_within_clip(outcome: ClipOutcome) -> None:
    """Every kept clip must carry lines that tile [start, end) monotonically."""
    assert outcome.status == "kept"
    assert outcome.start_ms is not None and outcome.end_ms is not None
    assert outcome.lines, f"kept clip {outcome.clip_id} has no subtitle lines"
    previous_start = None
    cursor = outcome.start_ms
    for line in outcome.lines:
        assert line.start_ms >= outcome.start_ms
        assert line.end_ms <= outcome.end_ms
        assert line.start_ms < line.end_ms
        assert line.start_ms >= cursor, "lines are not monotonic"
        if previous_start is not None:
            assert line.start_ms > previous_start, "line starts are not strictly increasing"
        previous_start = line.start_ms
        cursor = line.end_ms
    assert outcome.lines[0].start_ms == outcome.start_ms
    assert outcome.lines[-1].end_ms == outcome.end_ms
