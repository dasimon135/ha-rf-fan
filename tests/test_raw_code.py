"""Recognising a raw frame as a copy of a learned code, without Home Assistant.

The frames are synthetic, but built with the figures measured on a real Cecotec
remote: about 1140/-380 µs for a one, 325/-1200 for a zero, six milliseconds between
frames, and long marks split by a 175 to 276 µs dropout when heard from a distance.
"""

from __future__ import annotations

import random

import pytest
from raw_code import RawMatcher, raw_duration, same_code

ONE = "110100101100111000101011010011"
TWO = "110100101100111000101101010101"
THREE = "110100101100111000110011001100"


def capture(
    *frames: str, seed: int = 0, dropout_at: tuple[int, ...] = (), jitter: int = 25
) -> str:
    """Build the raw code a gateway reports for a burst of frames."""
    rng = random.Random(seed)
    timings: list[int] = []
    for bits in frames:
        for index, bit in enumerate(bits):
            mark, space = (1100, 400) if bit == "1" else (300, 1200)
            mark += rng.randint(-jitter, jitter)
            space += rng.randint(-jitter, jitter)
            if index in dropout_at and bit == "1":
                timings += [450, -250, mark - 700]
            else:
                timings.append(mark)
            timings.append(-6000 if index == len(bits) - 1 else -space)
    return "raw:" + ",".join(str(t) for t in timings[:-1])


LEARNED = {bits: capture(*[bits] * 4, seed=n) for n, bits in enumerate((ONE, TWO, THREE))}


@pytest.fixture
def matcher() -> RawMatcher:
    """A matcher that knows three keys."""
    return RawMatcher(LEARNED.values())


@pytest.mark.parametrize("bits", [ONE, TWO, THREE])
def test_another_press_of_a_key_is_recognised(matcher: RawMatcher, bits: str) -> None:
    """The timings differ from the learned ones; the key does not."""
    press = capture(*[bits] * 5, seed=99)
    assert press != LEARNED[bits]
    assert matcher.match(press) == LEARNED[bits]


def test_one_whole_frame_among_damaged_ones_is_enough(matcher: RawMatcher) -> None:
    """From a distance, often a single copy arrives complete."""
    press = capture(TWO[:28], TWO, TWO[:17], seed=5)
    assert matcher.match(press) == LEARNED[TWO]


def test_long_marks_split_by_a_dropout_are_joined(matcher: RawMatcher) -> None:
    """A weak signal cuts a long mark in two; the frame is still readable."""
    press = capture(ONE, seed=7, dropout_at=(0, 1, 3, 6))
    assert matcher.match(press) == LEARNED[ONE]


def test_a_frame_with_one_wrong_bit_matches_nothing(matcher: RawMatcher) -> None:
    """Missing a press is recoverable; acting on the wrong key is not."""
    wrong = ("0" if ONE[4] == "1" else "1").join((ONE[:4], ONE[5:]))
    assert matcher.match(capture(wrong, wrong, seed=3)) is None


def test_a_truncated_frame_matches_nothing(matcher: RawMatcher) -> None:
    """Half a frame is not a press."""
    assert matcher.match(capture(ONE[:20], seed=3)) is None


def test_noise_matches_nothing(matcher: RawMatcher) -> None:
    """A receiver with nothing to hear reports random pulses."""
    rng = random.Random(1)
    for _ in range(200):
        noise = [rng.randint(100, 1300) * (1 if i % 2 == 0 else -1) for i in range(301)]
        assert matcher.match("raw:" + ",".join(map(str, noise))) is None


def test_a_capture_holding_two_keys_equally_matches_nothing(matcher: RawMatcher) -> None:
    """There is no telling which one was meant."""
    assert matcher.match(capture(ONE, TWO, seed=2)) is None


def test_keys_of_the_same_shape_are_not_followed() -> None:
    """Two learned codes that look alike cannot be told apart."""
    matcher = RawMatcher([capture(ONE, ONE, seed=1), capture(ONE, ONE, seed=2), LEARNED[TWO]])
    assert matcher.match(capture(ONE, seed=3)) is None
    assert matcher.match(capture(TWO, seed=3)) == LEARNED[TWO]


def test_information_carried_by_the_spaces_is_read() -> None:
    """Some remotes keep every mark the same and vary the space (pulse distance)."""

    def distance(bits: str, shift: int) -> str:
        frame: list[int] = []
        for bit in bits:
            frame += [500 + shift, -(4000 if bit == "1" else 2000) + shift]
        frame += [500, -9000]
        return "raw:" + ",".join(map(str, (frame * 3)[:-1]))

    learned = [distance(ONE, 0), distance(TWO, 0)]
    matcher = RawMatcher(learned)
    assert matcher.match(distance(ONE, 20)) == learned[0]
    assert matcher.match(distance(TWO, 20)) == learned[1]


@pytest.mark.parametrize("code", ["1:0011", "raw:", "raw:12,abc", "c_s1", "raw:500,-400"])
def test_what_is_not_a_usable_raw_code_is_left_alone(matcher: RawMatcher, code: str) -> None:
    """Other formats keep their exact comparison, and garbage never raises."""
    assert matcher.match(code) is None
    assert RawMatcher([code]).match(code) is None


def test_duration_counts_marks_and_spaces() -> None:
    """In seconds, and zero for a code that has no timings."""
    assert raw_duration("raw:1000,-2000,500") == pytest.approx(0.0035)
    assert raw_duration("1:0101") == 0


def test_two_captures_of_one_key_are_the_same_code() -> None:
    """Their timings differ, so the strings do: the shape is what is compared."""
    first = capture(*[ONE] * 4, seed=11)
    second = capture(*[ONE] * 4, seed=12)

    assert first != second
    assert same_code(first, second)


def test_captures_of_two_keys_are_different_codes() -> None:
    assert not same_code(capture(*[ONE] * 4, seed=11), capture(*[TWO] * 4, seed=12))


def test_codes_that_are_not_raw_are_compared_as_written() -> None:
    assert same_code("1:0101", "1:0101")
    assert not same_code("1:0101", "1:0110")
    assert not same_code("1:0101", capture(*[ONE] * 4, seed=11))
