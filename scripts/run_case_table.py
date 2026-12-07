"""Render the AC1 table: expected values vs actual values for all 14 cases."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clip_align import validate_clips
from tests.constructed_cases import CASES


def _fmt(outcome, expected: dict | None) -> tuple[str, str, str]:
    if expected is not None:
        expected_text = (
            f"{expected['status']} [{expected['start_ms']}-{expected['end_ms']}] "
            f"{expected['duration_ms']}ms reason={expected['discard_reason']} "
            f"adj={expected['adjustment']}"
        )
    else:
        expected_text = "-"
    actual_text = (
        f"{outcome.status} [{outcome.start_ms}-{outcome.end_ms}] "
        f"{outcome.duration_ms}ms reason={outcome.discard_reason} "
        f"adj={outcome.adjustment}"
    )
    ok = expected is None or all(getattr(outcome, field) == value for field, value in expected.items())
    return expected_text, actual_text, "PASS" if ok else "FAIL"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="docs/evidence/ac1-constructed-cases.log")
    args = parser.parse_args()

    lines = [
        "# AC1 constructed cases: expected vs actual",
        f"cases={len(CASES)}",
        "",
        "| case | scenario | clip | expected | actual | result |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    failures = 0
    for case in CASES:
        report = validate_clips(case["subtitles"], case["clips"], case["spans"])
        outcomes = {outcome.clip_id: outcome for outcome in report.outcomes}
        for clip_id in sorted(case["expected"]):
            expected_text, actual_text, result = _fmt(outcomes[clip_id], case["expected"][clip_id])
            failures += result == "FAIL"
            lines.append(
                f"| {case['case_id']} | {case['scenario']} | {clip_id} | {expected_text} | {actual_text} | {result} |"
            )
    lines.append("")
    lines.append(f"failures={failures}")
    output = "\n".join(lines)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
