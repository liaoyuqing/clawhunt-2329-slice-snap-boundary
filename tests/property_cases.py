"""Deterministic random case generator for the AC2 property test."""
from __future__ import annotations

import random

from app.clip_align import RequestedClip, SensitiveSpan, SubtitleLine, Word

TEXTS = [
    "我们先看第一个问题。",
    "这一段没有标点",
    "对，是的。",
    "好",
    "第二部分讲了三件事，",
    "第一件是预算。",
    "然后我们进入下一节。",
    "嗯",
    "请注意听。",
    "这里有停顿",
    "不带标点的一整段话",
    "好的，我们继续。",
]
DISPOSITIONS = ["keep", "pending", "remove", "need_license"]
GAPS = [0, 0, 0, 200, 400, 600, 900, 1_500]


def _words_for(rng: random.Random, text: str, start_ms: int, end_ms: int) -> tuple[Word, ...]:
    """Split a line into 2-4 word chunks with contiguous timestamps."""
    if len(text) < 4 or rng.random() > 0.35:
        return ()
    cuts = sorted(rng.sample(range(1, len(text)), k=min(rng.randint(1, 3), len(text) - 1)))
    bounds = [0, *cuts, len(text)]
    words: list[Word] = []
    duration = end_ms - start_ms
    for left, right in zip(bounds, bounds[1:]):
        word_start = start_ms + int(round(duration * left / len(text)))
        word_end = start_ms + int(round(duration * right / len(text)))
        if word_end <= word_start:
            word_end = word_start + 1
        words.append(Word(start_ms=word_start, end_ms=min(end_ms, word_end), text=text[left:right]))
    if words and words[-1].end_ms != end_ms:
        words[-1] = Word(start_ms=words[-1].start_ms, end_ms=end_ms, text=words[-1].text)
    return tuple(words)


def build_case(case_index: int, seed: int = 20_261_207) -> dict:
    rng = random.Random(seed + case_index)
    line_count = rng.randint(40, 80)
    subtitles: list[SubtitleLine] = []
    cursor = 0
    for i in range(line_count):
        start = cursor + rng.choice(GAPS)
        end = start + rng.randint(800, 4_000)
        text = rng.choice(TEXTS)
        subtitles.append(
            SubtitleLine(
                index=i, start_ms=start, end_ms=end, text=text,
                words=_words_for(rng, text, start, end),
            )
        )
        cursor = end
    total = cursor

    spans = []
    for j in range(rng.randint(0, 5)):
        span_start = rng.randint(0, total - 1)
        spans.append(
            SensitiveSpan(
                start_ms=span_start,
                end_ms=min(total + 5_000, span_start + rng.randint(500, 25_000)),
                disposition=rng.choice(DISPOSITIONS),
                label=f"S{j}",
            )
        )

    clip_count = rng.randint(5, 12)
    ranks = list(range(1, clip_count + 1))
    rng.shuffle(ranks)
    clips = []
    for j in range(clip_count):
        start = rng.randint(0, max(0, total - 1))
        length = rng.choice([2_000, 5_000, 10_000, 20_000, 35_000, 50_000, 80_000])
        clips.append(
            RequestedClip(
                clip_id=f"P{case_index:03d}-{j}",
                start_ms=start,
                end_ms=min(total + 10_000, start + length),
                rank=ranks[j],
                title=None,
            )
        )
    return {"case_index": case_index, "subtitles": subtitles, "clips": clips, "spans": spans}
