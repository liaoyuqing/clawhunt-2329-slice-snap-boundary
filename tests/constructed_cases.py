"""Hand-written acceptance cases for AC1 (12+ constructed scenarios).

Every case fixes the input timeline and the *expected* result computed by hand
from the rules in REQUIREMENT.md, so pytest compares expectation with the real
output instead of asserting whatever the implementation happens to return.
"""
from __future__ import annotations

from app.clip_align import RequestedClip, SensitiveSpan, SubtitleLine, Word


def line(index: int, start_ms: int, end_ms: int, text: str, words: list[Word] | None = None) -> SubtitleLine:
    return SubtitleLine(index=index, start_ms=start_ms, end_ms=end_ms, text=text, words=tuple(words or ()))


def clip(clip_id: str, start_ms: int, end_ms: int, rank: int = 1, title: str | None = None) -> RequestedClip:
    return RequestedClip(clip_id=clip_id, start_ms=start_ms, end_ms=end_ms, rank=rank, title=title)


def span(start_ms: int, end_ms: int, disposition: str, label: str | None = None) -> SensitiveSpan:
    return SensitiveSpan(start_ms=start_ms, end_ms=end_ms, disposition=disposition, label=label)


def sentences_of_ten(count: int, prefix: str = "第") -> list[SubtitleLine]:
    return [
        line(i, i * 10_000, (i + 1) * 10_000, f"{prefix}{i + 1}句。")
        for i in range(count)
    ]


CASES: list[dict] = [
    {
        "case_id": "C01",
        "scenario": "过短：单句 4s，后面没有可扩展句子 → duration",
        "subtitles": [line(0, 0, 4_000, "大家好。")],
        "clips": [clip("P1", 0, 4_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "discarded", "discard_reason": "duration", "start_ms": 0, "end_ms": 4_000,
                   "duration_ms": 4_000, "adjustment": "extended", "overlap_with": None},
        },
    },
    {
        "case_id": "C02",
        "scenario": "过短：20s 向后扩展到 30s 边界",
        "subtitles": sentences_of_ten(4),
        "clips": [clip("P1", 10_000, 22_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 10_000, "end_ms": 40_000,
                   "duration_ms": 30_000, "adjustment": "extended", "overlap_with": None},
        },
    },
    {
        "case_id": "C03",
        "scenario": "过长：70s 向前收缩到 60s 边界",
        "subtitles": sentences_of_ten(8),
        "clips": [clip("P1", 5_000, 65_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 60_000,
                   "duration_ms": 60_000, "adjustment": "contracted", "overlap_with": None},
        },
    },
    {
        "case_id": "C04",
        "scenario": "句中切断：起点在行中，跨行未结束句子被保留并吸附",
        "subtitles": [
            line(0, 0, 20_000, "我们先看第一部分，"),
            line(1, 20_000, 40_000, "再看第二部分。"),
        ],
        "clips": [clip("P1", 12_000, 26_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 40_000,
                   "duration_ms": 40_000, "adjustment": "none", "overlap_with": None},
        },
    },
    {
        "case_id": "C05",
        "scenario": "句中切断：终点在句中，起点落在合并句内",
        "subtitles": [
            line(0, 0, 10_000, "开场白。"),
            line(1, 10_000, 35_000, "第二部分讲了三件事，"),
            line(2, 35_000, 50_000, "第一件是预算。"),
        ],
        "clips": [clip("P1", 20_000, 42_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 10_000, "end_ms": 50_000,
                   "duration_ms": 40_000, "adjustment": "none", "overlap_with": None},
        },
    },
    {
        "case_id": "C06",
        "scenario": "重叠 > 50%：两条吸附后完全重叠，只保留排名靠前的",
        "subtitles": sentences_of_ten(6),
        "clips": [clip("A", 0, 20_000, rank=1), clip("B", 5_000, 22_000, rank=2)],
        "spans": [],
        "expected": {
            "A": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 30_000,
                  "duration_ms": 30_000, "adjustment": "extended", "overlap_with": None},
            "B": {"status": "discarded", "discard_reason": "overlap", "start_ms": 0, "end_ms": 30_000,
                  "duration_ms": 30_000, "adjustment": "none", "overlap_with": "A"},
        },
    },
    {
        "case_id": "C07",
        "scenario": "重叠 = 33%：不超过 50%，两条都保留",
        "subtitles": sentences_of_ten(6),
        "clips": [clip("A", 0, 20_000, rank=1), clip("B", 20_000, 40_000, rank=2)],
        "spans": [],
        "expected": {
            "A": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 30_000,
                  "duration_ms": 30_000, "adjustment": "extended", "overlap_with": None},
            "B": {"status": "kept", "discard_reason": None, "start_ms": 20_000, "end_ms": 50_000,
                  "duration_ms": 30_000, "adjustment": "extended", "overlap_with": None},
        },
    },
    {
        "case_id": "C08",
        "scenario": "敏感段 pending：吸附后的切片与敏感段交集 → sensitive",
        "subtitles": [line(0, 0, 40_000, "这是一段完整的陈述。")],
        "clips": [clip("P1", 5_000, 35_000)],
        "spans": [span(10_000, 15_000, "pending", "contact")],
        "expected": {
            "P1": {"status": "discarded", "discard_reason": "sensitive", "start_ms": 0, "end_ms": 40_000,
                   "duration_ms": 40_000, "adjustment": "none", "overlap_with": "contact"},
        },
    },
    {
        "case_id": "C09",
        "scenario": "敏感段 remove：命中即丢弃",
        "subtitles": [line(0, 0, 40_000, "这是一段完整的陈述。")],
        "clips": [clip("P1", 5_000, 35_000)],
        "spans": [span(10_000, 15_000, "remove", "brand")],
        "expected": {
            "P1": {"status": "discarded", "discard_reason": "sensitive", "start_ms": 0, "end_ms": 40_000,
                   "duration_ms": 40_000, "adjustment": "none", "overlap_with": "brand"},
        },
    },
    {
        "case_id": "C10",
        "scenario": "敏感段 keep：不属于屏蔽 disposition，切片保留",
        "subtitles": [line(0, 0, 40_000, "这是一段完整的陈述。")],
        "clips": [clip("P1", 5_000, 35_000)],
        "spans": [span(10_000, 15_000, "keep", "public-quote")],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 40_000,
                   "duration_ms": 40_000, "adjustment": "none", "overlap_with": None},
        },
    },
    {
        "case_id": "C11",
        "scenario": "停顿 ≥ 0.5s 作为句子边界；不足 0.5s 且无标点则合并",
        "subtitles": [
            line(0, 0, 5_000, "嗯"),
            line(1, 6_000, 12_000, "我们开始"),
            line(2, 12_000, 20_000, "第一段内容"),
            line(3, 20_500, 30_000, "第二段。"),
            line(4, 30_000, 42_000, "第三段。"),
        ],
        "clips": [clip("P1", 7_000, 9_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 6_000, "end_ms": 42_000,
                   "duration_ms": 36_000, "adjustment": "extended", "overlap_with": None},
        },
        "expected_sentences": [(0, 5_000), (6_000, 20_000), (20_500, 30_000), (30_000, 42_000)],
    },
    {
        "case_id": "C12",
        "scenario": "逐字时间戳优先：句子吸附到 word 边界，而非按字数推算",
        "subtitles": [
            line(
                0, 0, 40_000, "第一部分内容。第二部分内容。",
                words=[
                    Word(0, 30_000, "第一部分内容"),
                    Word(30_000, 30_500, "。"),
                    Word(30_500, 39_000, "第二部分内容"),
                    Word(39_000, 40_000, "。"),
                ],
            ),
        ],
        "clips": [clip("P1", 0, 30_400)],
        "spans": [],
        "expected": {
            "P1": {"status": "kept", "discard_reason": None, "start_ms": 0, "end_ms": 30_500,
                   "duration_ms": 30_500, "adjustment": "none", "overlap_with": None},
        },
        "expected_sentences": [(0, 30_500), (30_500, 40_000)],
    },
    {
        "case_id": "C13",
        "scenario": "收缩后仍 < 30s：首句 20s + 很长的第二句 → duration",
        "subtitles": [
            line(0, 0, 20_000, "第一句。"),
            line(1, 20_000, 64_000, "第二句很长。"),
        ],
        "clips": [clip("P1", 0, 65_000)],
        "spans": [],
        "expected": {
            "P1": {"status": "discarded", "discard_reason": "duration", "start_ms": 0, "end_ms": 20_000,
                   "duration_ms": 20_000, "adjustment": "contracted", "overlap_with": None},
        },
    },
    {
        "case_id": "C14",
        "scenario": "先补足时长再查敏感：扩展到 30s 后命中敏感段 → sensitive",
        "subtitles": [
            line(0, 0, 10_000, "第一句。"),
            line(1, 10_000, 20_000, "第二句。"),
            line(2, 20_000, 30_000, "第三句。"),
        ],
        "clips": [clip("P1", 0, 9_000)],
        "spans": [span(25_000, 28_000, "pending", "price")],
        "expected": {
            "P1": {"status": "discarded", "discard_reason": "sensitive", "start_ms": 0, "end_ms": 30_000,
                   "duration_ms": 30_000, "adjustment": "extended", "overlap_with": "price"},
        },
    },
]


assert len(CASES) >= 12
