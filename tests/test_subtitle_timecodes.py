"""AC3: subtitle timecodes are strictly increasing and inside the clip window."""
from __future__ import annotations

import pytest

from app.clip_align import SubtitleLine, redistribute_lines, validate_clips
from tests.assertions import assert_timecodes_within_clip
from tests.constructed_cases import CASES
from tests.property_cases import build_case


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_constructed_cases_timecodes(case: dict) -> None:
    report = validate_clips(case["subtitles"], case["clips"], case["spans"])
    for outcome in report.kept():
        assert_timecodes_within_clip(outcome)


@pytest.mark.parametrize("case_index", range(30), ids=[f"random-{i:02d}" for i in range(30)])
def test_random_cases_timecodes(case_index: int) -> None:
    case = build_case(1_000 + case_index)
    report = validate_clips(case["subtitles"], case["clips"], case["spans"])
    for outcome in report.kept():
        assert_timecodes_within_clip(outcome)


def test_redistribute_lines_exact_weights() -> None:
    lines = [
        SubtitleLine(index=0, start_ms=0, end_ms=10_000, text="一二三四"),
        SubtitleLine(index=1, start_ms=10_000, end_ms=20_000, text="五六"),
    ]
    aligned = redistribute_lines(lines, 0, 30_000)
    assert [(l.index, l.start_ms, l.end_ms) for l in aligned] == [
        (0, 0, 20_000), (1, 20_000, 30_000)
    ]


def test_redistribute_lines_is_contiguous_for_uneven_text() -> None:
    lines = [
        SubtitleLine(index=0, start_ms=0, end_ms=5_000, text="短"),
        SubtitleLine(index=1, start_ms=5_000, end_ms=15_000, text="这是一个较长的字幕行"),
        SubtitleLine(index=2, start_ms=15_000, end_ms=18_000, text="尾巴"),
    ]
    aligned = redistribute_lines(lines, 2_000, 32_000)
    assert aligned[0].start_ms == 2_000 and aligned[-1].end_ms == 32_000
    for left, right in zip(aligned, aligned[1:]):
        assert left.end_ms == right.start_ms
        assert right.start_ms > left.start_ms
