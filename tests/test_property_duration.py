"""AC2: 100 fixed-seed random cases; every kept clip must be 30-60 seconds."""
from __future__ import annotations

import pytest

from app.clip_align import BLOCKING_DISPOSITIONS, validate_clips
from tests.assertions import assert_timecodes_within_clip
from tests.property_cases import build_case

EXAMPLES = 100


@pytest.mark.parametrize("case_index", range(EXAMPLES), ids=[f"property-{i:03d}" for i in range(EXAMPLES)])
def test_property_kept_clip_duration_and_rules(case_index: int) -> None:
    case = build_case(case_index)
    report = validate_clips(case["subtitles"], case["clips"], case["spans"])
    outcomes = list(report.outcomes)
    assert len(outcomes) == len(case["clips"])
    assert report.stats["requested"] == len(case["clips"])
    assert report.stats["kept"] + report.stats["discarded"] == len(case["clips"])

    kept = [o for o in outcomes if o.status == "kept"]
    for outcome in kept:
        assert outcome.duration_ms is not None
        assert 30_000 <= outcome.duration_ms <= 60_000, (
            f"{outcome.clip_id}: duration {outcome.duration_ms} outside 30-60s"
        )
        assert_timecodes_within_clip(outcome)
        for span in case["spans"]:
            if span.disposition in BLOCKING_DISPOSITIONS:
                overlap = min(outcome.end_ms, span.end_ms) - max(outcome.start_ms, span.start_ms)
                assert overlap <= 0, f"{outcome.clip_id} overlaps blocking span"

    for left_index, left in enumerate(kept):
        for right in kept[left_index + 1:]:
            overlap = min(left.end_ms, right.end_ms) - max(left.start_ms, right.start_ms)
            shorter = min(left.duration_ms, right.duration_ms)
            assert overlap / shorter <= 0.5, f"{left.clip_id}/{right.clip_id} overlap > 50%"

    for outcome in outcomes:
        if outcome.status == "discarded":
            assert outcome.discard_reason in {"duration", "sensitive", "overlap"}

    assert report.to_dict() == validate_clips(
        case["subtitles"], case["clips"], case["spans"]
    ).to_dict(), "validation must be deterministic"


def test_property_suite_summary() -> None:
    """Aggregate evidence: the 100 cases exercise every rule and keep real clips."""
    total_requested = 0
    total_kept = 0
    reasons = {"duration": 0, "sensitive": 0, "overlap": 0}
    durations: list[int] = []
    for case_index in range(EXAMPLES):
        case = build_case(case_index)
        report = validate_clips(case["subtitles"], case["clips"], case["spans"])
        total_requested += len(case["clips"])
        total_kept += report.stats["kept"]
        for reason, count in report.stats["discard_reasons"].items():
            reasons[reason] += count
        durations.extend(o.duration_ms for o in report.kept())
    assert total_kept > 0
    assert min(durations) >= 30_000
    assert max(durations) <= 60_000
    assert reasons["duration"] > 0 and reasons["sensitive"] > 0
    duration_drops = reasons["duration"]
    sensitive_drops = reasons["sensitive"]
    overlap_drops = reasons["overlap"]
    print(
        f"requested={total_requested} kept={total_kept} discarded={total_requested - total_kept} "
        f"duration={duration_drops} sensitive={sensitive_drops} overlap={overlap_drops} "
        f"min={min(durations)} max={max(durations)}"
    )
