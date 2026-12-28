"""Recognise a learned raw-timings code in a frame sniffed from the remote.

Pure logic, no Home Assistant import: it runs in the HA-free test suite.

A raw gateway reports what it heard as signed microseconds (`raw:150,-5839,1144,…`).
Those numbers move by a few microseconds on every press, so two presses of one key
are never the same string. What does not move is the shape: which marks and which
spaces are long, and which are short. That shape is what is compared here.

The protocol is still not interpreted. The limits between short, long, and "gap
between two frames" are read off the codes this fan has learned, and a received
frame counts only if its whole shape equals a learned one. A frame with one wrong
element matches nothing, which is the safe way to be wrong.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

RAW_PREFIX = "raw:"

# Fewer marks than this is a sync pulse or a fragment, not a frame to compare.
MIN_FRAME_MARKS = 12
# Two levels are only told apart when the long one is clearly longer.
MIN_LEVEL_RATIO = 1.6
# A space this much longer than the long space separates two frames.
GAP_RATIO = 1.8
# A space shorter than this share of the short space is a dropout: a weak signal
# splits one long mark in two. Measured on a Cecotec remote heard from a distance,
# at 175 to 276 µs where the shortest real space is about 370.
DROPOUT_RATIO = 0.8


def parse_raw(code: str) -> list[int] | None:
    """Return the signed timings of a `raw:` code, or None if it is not one."""
    if not code.startswith(RAW_PREFIX):
        return None
    try:
        timings = [int(part) for part in code[len(RAW_PREFIX) :].split(",") if part.strip()]
    except ValueError:
        return None
    return timings or None


def raw_duration(code: str) -> float:
    """Return how long a raw code lasts on the air, in seconds (0 if not raw)."""
    return sum(abs(timing) for timing in parse_raw(code) or ()) / 1_000_000


def _levels(durations: list[int]) -> tuple[int, int]:
    """Return the (short, long) levels, leaving out the extreme tenths.

    The gaps between frames are a few percent of the spaces, so they fall in the
    tenth that is left out, and so does the odd noise pulse.
    """
    ordered = sorted(durations)
    last = len(ordered) - 1
    return ordered[round(last * 0.1)], ordered[round(last * 0.9)]


def _threshold(levels: tuple[int, int]) -> float:
    """Return the short/long limit, or infinity when there is only one level."""
    short, long = levels
    return (short + long) / 2 if long >= short * MIN_LEVEL_RATIO else float("inf")


class RawMatcher:
    """Map a received raw frame to the learned code it is another copy of."""

    def __init__(self, codes: Iterable[str]) -> None:
        """Read the limits and the shape of every learned raw code."""
        learned = {code: timings for code in codes if (timings := parse_raw(code))}
        self._by_shape: dict[str, str] = {}
        # Every entity of a fan asks about the same frame, one after the other.
        self._last: tuple[str, str | None] | None = None

        marks = [t for timings in learned.values() for t in timings if t > 0]
        spaces = [-t for timings in learned.values() for t in timings if t < 0]
        if not marks or not spaces:
            return
        space_levels = _levels(spaces)
        self._mark_limit = _threshold(_levels(marks))
        self._space_limit = _threshold(space_levels)
        self._gap = space_levels[1] * GAP_RATIO
        self._dropout = space_levels[0] * DROPOUT_RATIO

        ambiguous: set[str] = set()
        for code, timings in learned.items():
            shape = self._agreed(self._frames(timings))
            if shape is None:
                continue
            if shape in self._by_shape:
                ambiguous.add(shape)
            self._by_shape[shape] = code
        # Two keys of the same shape cannot be told apart, so neither is followed.
        for shape in ambiguous:
            del self._by_shape[shape]

    def match(self, code: str) -> str | None:
        """Return the learned code that `code` is a copy of, or None."""
        if self._last is None or self._last[0] != code:
            self._last = (code, self._match(code))
        return self._last[1]

    def _match(self, code: str) -> str | None:
        if not self._by_shape or not (timings := parse_raw(code)):
            return None
        # A press repeats its frame, and from a distance only some copies arrive
        # whole. One is enough: it has to equal a learned shape from end to end.
        shape = self._agreed(f for f in self._frames(timings) if f in self._by_shape)
        return None if shape is None else self._by_shape[shape]

    @staticmethod
    def _agreed(shapes: Iterable[str]) -> str | None:
        """Return the most frequent shape, or None when two are tied for it."""
        ranked = Counter(shapes).most_common(2)
        if not ranked or (len(ranked) == 2 and ranked[0][1] == ranked[1][1]):
            return None
        return ranked[0][0]

    def _frames(self, timings: list[int]) -> list[str]:
        """Split timings into frames, each written as a string of short/long."""
        frames: list[str] = []
        current: list[str] = []
        marks = 0

        def close() -> None:
            if marks >= MIN_FRAME_MARKS:
                frames.append("".join(current))

        for timing in self._without_dropouts(timings):
            if timing > 0:
                current.append("M" if timing > self._mark_limit else "m")
                marks += 1
            elif -timing > self._gap:
                close()
                current, marks = [], 0
            elif current:
                current.append("S" if -timing > self._space_limit else "s")
        if current and current[-1] in "sS":
            # A capture that stops on a space: the frame itself ends on a mark.
            current.pop()
        close()
        return frames

    def _without_dropouts(self, timings: list[int]) -> list[int]:
        """Join the marks that a dropout split in two."""
        joined: list[int] = []
        for timing in timings:
            if (
                timing > 0
                and len(joined) >= 2
                and joined[-2] > 0
                and 0 < -joined[-1] < self._dropout
            ):
                space = -joined.pop()
                joined[-1] += space + timing
            else:
                joined.append(timing)
        return joined


def same_code(first: str, second: str) -> bool:
    """True when two codes are one key: the same string, or the same raw shape.

    Used where a duplicate has to be refused. Two raw captures of one key are
    never the same string, so comparing them as written lets every repeat through.
    """
    if first == second:
        return True
    if not (first.startswith(RAW_PREFIX) and second.startswith(RAW_PREFIX)):
        return False
    return RawMatcher((first,)).match(second) == first
