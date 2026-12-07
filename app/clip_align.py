"""Pure functions for snapping clip boundaries to sentence boundaries.

This module contains the core of the ticket: it takes ASR subtitle lines plus
requested clip intervals and returns a deterministic validation report.  It has
no I/O and no mutable module state, so callers can reuse it from the API, the
batch job or a unit test without a database.

Rules implemented (see README for the full contract):

1. Sentences are cut at terminal punctuation (CJK/ASCII) or at an ASR pause of
   at least ``pause_ms`` (default 500 ms).  When per-word timestamps are given
   they take precedence over character-proportional interpolation.
2. A requested interval is expanded to the sentence boundaries it touches: the
   start moves back to the containing sentence start, the end moves forward to
   the containing sentence end.
3. A clip shorter than ``min_ms`` is extended forward to the next sentence end;
   a clip longer than ``max_ms`` is contracted by moving its end back to the
   furthest sentence end that still fits.  Anything that cannot be brought into
   the [min_ms, max_ms] window is discarded with ``duration``.
4. A clip intersecting a blocking sensitive span (pending/remove/need_license)
   is discarded with ``sensitive``.
5. When two surviving clips overlap by more than ``overlap_ratio`` of the
   shorter one, only the better-ranked clip is kept (``overlap``).
6. Subtitle lines of a kept clip are re-timed over the final window, weighted
   by their character count, so the lines tile the window exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Sequence

TERMINAL_CHARS = "。！？!?；;…"
CLOSER_CHARS = "\u201d\u2019\u3011\u300d\u300f)\uff09"
BLOCKING_DISPOSITIONS = frozenset({"pending", "remove", "need_license"})

DEFAULT_MIN_MS = 30_000
DEFAULT_MAX_MS = 60_000
DEFAULT_PAUSE_MS = 500
DEFAULT_OVERLAP_RATIO = 0.5

# Characters that carry no readable weight when splitting a duration.
WEIGHTLESS_CHARS = frozenset(" \t\r\n，。、；：！？,.!?;:…\u201c\u201d\u2018\u2019()\uff08\uff09[]\u3010\u3011-\u2014_/")


@dataclass(frozen=True)
class Word:
    """A per-word (or per-character) timestamp inside one subtitle line."""

    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class SubtitleLine:
    """One ASR subtitle line.  ``words`` is optional but preferred when present."""

    index: int
    start_ms: int
    end_ms: int
    text: str
    words: tuple[Word, ...] = ()


@dataclass(frozen=True)
class RequestedClip:
    """A clip proposed by the model before validation."""

    clip_id: str
    start_ms: int
    end_ms: int
    rank: int
    title: str | None = None


@dataclass(frozen=True)
class SensitiveSpan:
    """A flagged span produced by the upstream sensitive-content scanner."""

    start_ms: int
    end_ms: int
    disposition: str
    label: str | None = None


@dataclass(frozen=True)
class Sentence:
    """A sentence boundary detected in the subtitle stream."""

    start_ms: int
    end_ms: int
    text: str
    line_start: int
    line_end: int


@dataclass(frozen=True)
class AlignedLine:
    """A subtitle line re-timed inside a kept clip."""

    index: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class ClipOutcome:
    """Result for one requested clip."""

    clip_id: str
    rank: int
    title: str | None
    requested_start_ms: int
    requested_end_ms: int
    start_ms: int | None
    end_ms: int | None
    duration_ms: int | None
    status: str
    discard_reason: str | None
    adjustment: str
    overlap_with: str | None
    lines: tuple[AlignedLine, ...]

    def to_dict(self) -> dict:
        return {
            "clip_id": self.clip_id,
            "rank": self.rank,
            "title": self.title,
            "requested_start_ms": self.requested_start_ms,
            "requested_end_ms": self.requested_end_ms,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "discard_reason": self.discard_reason,
            "adjustment": self.adjustment,
            "overlap_with": self.overlap_with,
            "lines": [line.__dict__ for line in self.lines],
        }


@dataclass(frozen=True)
class ValidationReport:
    """Immutable, JSON-serialisable result of :func:`validate_clips`."""

    outcomes: tuple[ClipOutcome, ...]
    sentences: tuple[Sentence, ...]
    config: dict
    stats: dict

    def kept(self) -> tuple[ClipOutcome, ...]:
        return tuple(o for o in self.outcomes if o.status == "kept")

    def discarded(self) -> tuple[ClipOutcome, ...]:
        return tuple(o for o in self.outcomes if o.status == "discarded")

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "config": self.config,
            "stats": self.stats,
            "sentences": [
                {
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "line_start": s.line_start,
                    "line_end": s.line_end,
                    "text": s.text,
                }
                for s in self.sentences
            ],
            "clips": [o.to_dict() for o in self.outcomes],
        }


@dataclass(frozen=True)
class _Fragment:
    start_ms: int
    end_ms: int
    text: str
    line_index: int
    terminal: bool


def _split_line_segments(text: str) -> list[tuple[int, int, bool]]:
    """Split one line at terminal punctuation, returning (char_start, char_end, terminal)."""
    segments: list[tuple[int, int, bool]] = []
    cursor = 0
    i = 0
    length = len(text)
    while i < length:
        if text[i] in TERMINAL_CHARS:
            j = i + 1
            while j < length and (text[j] in TERMINAL_CHARS or text[j] in CLOSER_CHARS):
                j += 1
            segments.append((cursor, j, True))
            cursor = j
            i = j
        else:
            i += 1
    if cursor < length:
        segments.append((cursor, length, False))
    return [seg for seg in segments if text[seg[0]:seg[1]].strip()]


def _char_span_to_ms(line: SubtitleLine, char_start: int, char_end: int) -> tuple[int, int]:
    """Map a character range of one line to milliseconds.

    Per-word timestamps win when they cover the line text exactly; otherwise
    the line duration is interpolated proportionally by character count.
    """
    total = len(line.text)
    if total <= 0 or line.end_ms <= line.start_ms:
        return line.start_ms, max(line.start_ms, line.end_ms)
    words = line.words
    if words and "".join(w.text for w in words) == line.text:
        spans: list[tuple[int, int, int, int]] = []
        pos = 0
        for word in words:
            spans.append((pos, pos + len(word.text), word.start_ms, word.end_ms))
            pos += len(word.text)
        inside = [s for s in spans if s[0] < char_end and s[1] > char_start]
        if inside:
            start = max(line.start_ms, inside[0][2])
            end = min(line.end_ms, inside[-1][3])
            if end > start:
                return start, end
    start = line.start_ms + int(round((line.end_ms - line.start_ms) * char_start / total))
    end = line.start_ms + int(round((line.end_ms - line.start_ms) * char_end / total))
    start = max(line.start_ms, min(start, line.end_ms))
    end = max(line.start_ms, min(end, line.end_ms))
    if end <= start:
        end = min(line.end_ms, start + 1)
    return start, end


def segment_sentences(lines: Sequence[SubtitleLine], pause_ms: int = DEFAULT_PAUSE_MS) -> tuple[Sentence, ...]:
    """Detect sentence boundaries from punctuation, pauses and word timestamps."""
    if pause_ms < 0:
        raise ValueError("pause_ms must be >= 0")
    ordered = sorted(lines, key=lambda line: (line.start_ms, line.index))
    fragments: list[_Fragment] = []
    for line in ordered:
        for char_start, char_end, terminal in _split_line_segments(line.text):
            start, end = _char_span_to_ms(line, char_start, char_end)
            fragments.append(
                _Fragment(start, end, line.text[char_start:char_end].strip(), line.index, terminal)
            )
    sentences: list[Sentence] = []
    group: list[_Fragment] = []

    def flush() -> None:
        if not group:
            return
        sentences.append(
            Sentence(
                start_ms=min(f.start_ms for f in group),
                end_ms=max(f.end_ms for f in group),
                text="".join(f.text for f in group),
                line_start=min(f.line_index for f in group),
                line_end=max(f.line_index for f in group),
            )
        )

    for fragment in fragments:
        if group:
            previous = group[-1]
            continues = (not previous.terminal) and (fragment.start_ms - previous.end_ms < pause_ms)
            if not continues:
                flush()
                group = []
        group.append(fragment)
    flush()
    return tuple(sentences)


def _snap_sentences(
    sentences: Sequence[Sentence], start_ms: int, end_ms: int
) -> tuple[int, int] | None:
    """Return the (first, last) sentence indices touched by [start_ms, end_ms)."""
    if end_ms <= start_ms:
        return None
    first = None
    for i, sentence in enumerate(sentences):
        if sentence.end_ms > start_ms:
            first = i
            break
    if first is None:
        return None
    last = None
    for i, sentence in enumerate(sentences):
        if sentence.start_ms < end_ms:
            last = i
    if last is None or last < first:
        return None
    return first, last


def _fit_duration(
    sentences: Sequence[Sentence],
    first: int,
    last: int,
    min_ms: int,
    max_ms: int,
) -> tuple[int, int, int, int, str, str | None]:
    """Apply the 30-60s rule. Returns (start, end, first, last, adjustment, reason)."""
    start = sentences[first].start_ms
    end = sentences[last].end_ms
    adjustment = "none"
    if end - start < min_ms:
        cursor = last
        while cursor + 1 < len(sentences) and end - start < min_ms:
            cursor += 1
            end = sentences[cursor].end_ms
        last = cursor
        adjustment = "extended"
    if end - start > max_ms:
        limit = start + max_ms
        best = None
        for i in range(first, len(sentences)):
            if sentences[i].end_ms <= limit and sentences[i].end_ms > start:
                best = i
            if sentences[i].start_ms >= limit:
                break
        if best is None:
            return start, end, first, last, adjustment, "duration"
        last = best
        end = sentences[best].end_ms
        adjustment = "contracted"
    if not (min_ms <= end - start <= max_ms):
        return start, end, first, last, adjustment, "duration"
    return start, end, first, last, adjustment, None


def _overlap_ms(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def _first_blocking_span(spans: Sequence[SensitiveSpan], start: int, end: int) -> SensitiveSpan | None:
    for span in spans:
        if span.disposition not in BLOCKING_DISPOSITIONS:
            continue
        if max(start, span.start_ms) < min(end, span.end_ms):
            return span
    return None


def _line_weight(text: str) -> int:
    return max(1, sum(1 for ch in text if ch not in WEIGHTLESS_CHARS))


def _allocate(weights: Sequence[int], total_ms: int) -> list[int]:
    """Split ``total_ms`` across weights, every part >= 1 ms, sum exact."""
    count = len(weights)
    if count == 0:
        return []
    allocated = [1] * count
    remaining = total_ms - count
    if remaining <= 0:
        return allocated
    weight_sum = sum(weights)
    exact = [remaining * w / weight_sum for w in weights]
    base = [int(value) for value in exact]
    for i, value in enumerate(base):
        allocated[i] += value
    left = remaining - sum(base)
    order = sorted(range(count), key=lambda i: (-(exact[i] - base[i]), i))
    for i in range(left):
        allocated[order[i % count]] += 1
    return allocated


def redistribute_lines(lines: Sequence[SubtitleLine], start_ms: int, end_ms: int) -> tuple[AlignedLine, ...]:
    """Re-time the lines overlapping [start_ms, end_ms) to tile the window exactly."""
    if end_ms <= start_ms:
        return ()
    selected = [line for line in lines if line.end_ms > start_ms and line.start_ms < end_ms]
    selected.sort(key=lambda line: (line.start_ms, line.index))
    if not selected:
        return ()
    # A kept clip is at least 30s long, so the guard below only protects
    # pathological callers that pass a very short window on purpose.
    while len(selected) > end_ms - start_ms:
        selected.pop()
    weights = [_line_weight(line.text) for line in selected]
    durations = _allocate(weights, end_ms - start_ms)
    aligned: list[AlignedLine] = []
    cursor = start_ms
    for line, duration in zip(selected, durations):
        aligned.append(AlignedLine(index=line.index, start_ms=cursor, end_ms=cursor + duration, text=line.text))
        cursor += duration
    # Guard against rounding drift: force the last line to end exactly at the clip end.
    if aligned and aligned[-1].end_ms != end_ms:
        aligned[-1] = replace(aligned[-1], end_ms=end_ms)
    return tuple(aligned)


def validate_clips(
    subtitles: Sequence[SubtitleLine],
    requested_clips: Sequence[RequestedClip],
    sensitive_spans: Sequence[SensitiveSpan] = (),
    *,
    min_ms: int = DEFAULT_MIN_MS,
    max_ms: int = DEFAULT_MAX_MS,
    pause_ms: int = DEFAULT_PAUSE_MS,
    overlap_ratio: float = DEFAULT_OVERLAP_RATIO,
) -> ValidationReport:
    """Validate and correct requested clips against ASR subtitles."""
    if min_ms <= 0 or max_ms <= min_ms:
        raise ValueError("require 0 < min_ms < max_ms")
    if not 0 <= overlap_ratio <= 1:
        raise ValueError("overlap_ratio must be within [0, 1]")
    sentences = segment_sentences(subtitles, pause_ms=pause_ms)
    ordered_requests = sorted(requested_clips, key=lambda c: (c.rank, c.clip_id))

    outcomes: list[ClipOutcome] = []
    for request in ordered_requests:
        snapped = _snap_sentences(sentences, request.start_ms, request.end_ms)
        if snapped is None:
            outcomes.append(
                ClipOutcome(
                    clip_id=request.clip_id, rank=request.rank, title=request.title,
                    requested_start_ms=request.start_ms, requested_end_ms=request.end_ms,
                    start_ms=None, end_ms=None, duration_ms=None,
                    status="discarded", discard_reason="duration", adjustment="none",
                    overlap_with=None, lines=(),
                )
            )
            continue
        first, last = snapped
        start, end, first, last, adjustment, reason = _fit_duration(
            sentences, first, last, min_ms, max_ms
        )
        if reason is not None:
            outcomes.append(
                ClipOutcome(
                    clip_id=request.clip_id, rank=request.rank, title=request.title,
                    requested_start_ms=request.start_ms, requested_end_ms=request.end_ms,
                    start_ms=start, end_ms=end, duration_ms=end - start,
                    status="discarded", discard_reason=reason, adjustment=adjustment,
                    overlap_with=None, lines=(),
                )
            )
            continue
        blocking = _first_blocking_span(sensitive_spans, start, end)
        if blocking is not None:
            outcomes.append(
                ClipOutcome(
                    clip_id=request.clip_id, rank=request.rank, title=request.title,
                    requested_start_ms=request.start_ms, requested_end_ms=request.end_ms,
                    start_ms=start, end_ms=end, duration_ms=end - start,
                    status="discarded", discard_reason="sensitive", adjustment=adjustment,
                    overlap_with=blocking.label or blocking.disposition, lines=(),
                )
            )
            continue
        outcomes.append(
            ClipOutcome(
                clip_id=request.clip_id, rank=request.rank, title=request.title,
                requested_start_ms=request.start_ms, requested_end_ms=request.end_ms,
                start_ms=start, end_ms=end, duration_ms=end - start,
                status="kept", discard_reason=None, adjustment=adjustment,
                overlap_with=None, lines=redistribute_lines(subtitles, start, end),
            )
        )

    # Overlap rule: rank order decides; compare each survivor with the ones kept so far.
    kept: list[ClipOutcome] = []
    final: list[ClipOutcome] = []
    for outcome in outcomes:
        if outcome.status != "kept":
            final.append(outcome)
            continue
        clash = None
        for other in kept:
            assert outcome.start_ms is not None and outcome.end_ms is not None
            assert other.start_ms is not None and other.end_ms is not None
            overlap = _overlap_ms(outcome.start_ms, outcome.end_ms, other.start_ms, other.end_ms)
            shorter = min(outcome.duration_ms or 0, other.duration_ms or 0)
            if shorter > 0 and overlap / shorter > overlap_ratio:
                clash = other
                break
        if clash is None:
            kept.append(outcome)
            final.append(outcome)
        else:
            dropped = replace(
                outcome, status="discarded", discard_reason="overlap",
                overlap_with=clash.clip_id, lines=(),
            )
            final.append(dropped)

    config = {"min_ms": min_ms, "max_ms": max_ms, "pause_ms": pause_ms, "overlap_ratio": overlap_ratio}
    stats = {
        "requested": len(final),
        "kept": sum(1 for o in final if o.status == "kept"),
        "discarded": sum(1 for o in final if o.status == "discarded"),
        "discard_reasons": {
            reason: sum(1 for o in final if o.discard_reason == reason)
            for reason in ("duration", "sensitive", "overlap")
        },
    }
    return ValidationReport(outcomes=tuple(final), sentences=sentences, config=config, stats=stats)


def coerce_subtitles(payload: Iterable[dict]) -> list[SubtitleLine]:
    """Small helper shared by scripts and tests: build lines from plain dicts."""
    lines: list[SubtitleLine] = []
    for item in payload:
        words = tuple(Word(**word) for word in item.get("words", ()))
        lines.append(
            SubtitleLine(
                index=item["index"], start_ms=item["start_ms"], end_ms=item["end_ms"],
                text=item["text"], words=words,
            )
        )
    return lines


__all__ = [
    "AlignedLine", "ClipOutcome", "RequestedClip", "Sentence", "SensitiveSpan",
    "SubtitleLine", "ValidationReport", "Word", "coerce_subtitles",
    "redistribute_lines", "segment_sentences", "validate_clips",
]