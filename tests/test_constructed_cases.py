"""AC1: 14 constructed cases compare hand-computed expectations with the output."""
from __future__ import annotations

import pytest

from app.clip_align import validate_clips
from tests.assertions import assert_timecodes_within_clip
from tests.constructed_cases import CASES

CASE_IDS = [case["case_id"] for case in CASES]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_constructed_case_matches_expected(case: dict) -> None:
    report = validate_clips(case["subtitles"], case["clips"], case["spans"])
    outcomes = {outcome.clip_id: outcome for outcome in report.outcomes}
    assert set(outcomes) == set(case["expected"])
    assert report.stats["requested"] == len(case["clips"])

    case_id = case["case_id"]
    for clip_id, expected in case["expected"].items():
        actual = outcomes[clip_id]
        for field, value in expected.items():
            assert getattr(actual, field) == value, (
                f"{case_id}/{clip_id}/{field}: expected {value!r}, got {getattr(actual, field)!r}"
            )

    for sentence, expected_span in zip(report.sentences, case.get("expected_sentences", [])):
        assert (sentence.start_ms, sentence.end_ms) == expected_span
    if "expected_sentences" in case:
        assert len(report.sentences) == len(case["expected_sentences"])

    for outcome in report.kept():
        assert 30_000 <= (outcome.duration_ms or 0) <= 60_000
        assert_timecodes_within_clip(outcome)


def test_case_count_at_least_twelve() -> None:
    assert len(CASES) >= 12
