"""Render AC2 evidence: 100 fixed-seed cases and the 30-60s guarantee."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clip_align import validate_clips
from tests.property_cases import build_case


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=int, default=100)
    parser.add_argument("--out", default="docs/evidence/ac2-property-100.log")
    args = parser.parse_args()

    requested = kept = 0
    reasons = {"duration": 0, "sensitive": 0, "overlap": 0}
    durations: list[int] = []
    line_assertions = 0
    for index in range(args.examples):
        case = build_case(index)
        report = validate_clips(case["subtitles"], case["clips"], case["spans"])
        requested += len(case["clips"])
        kept += report.stats["kept"]
        for reason, count in report.stats["discard_reasons"].items():
            reasons[reason] += count
        for outcome in report.kept():
            durations.append(outcome.duration_ms or 0)
            assert 30_000 <= (outcome.duration_ms or 0) <= 60_000
            assert outcome.lines
            assert outcome.lines[0].start_ms == outcome.start_ms
            assert outcome.lines[-1].end_ms == outcome.end_ms
            for left, right in zip(outcome.lines, outcome.lines[1:]):
                assert left.end_ms == right.start_ms
                line_assertions += 1
    lines = [
        "# AC2 property test: 100 fixed-seed random cases",
        f"examples={args.examples}",
        f"requested={requested} kept={kept} discarded={requested - kept}",
        f"discard_duration={reasons['duration']} discard_sensitive={reasons['sensitive']} discard_overlap={reasons['overlap']}",
        f"kept_duration_min={min(durations)} kept_duration_max={max(durations)}",
        f"line_adjacency_assertions={line_assertions}",
        "result=PASS" if min(durations) >= 30_000 and max(durations) <= 60_000 else "result=FAIL",
    ]
    output = "\n".join(lines)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
