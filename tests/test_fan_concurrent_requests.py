"""Two fan requests arriving together are handled one after the other.

The belief is read, a key goes on the air over the network, then the belief is
updated. A second request landing during that wait read a belief the first had not
updated yet: on a key that flips (direction, natural airflow) both pressed and
cancelled each other out, and two "one speed up" moved a single speed.

Every test asserts the complete list of frames.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from tests.ha_helpers import (
    TRANSMIT_SERVICE,
    actions_sent,
    one_id,
    setup_full,
    setup_relative,
    slow_gateway,
)


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading of the custom component for all tests in the module."""
    yield


async def _fan(hass: HomeAssistant, service: str, **data: Any) -> None:
    """Call a fan service; a request stuck on the lock fails instead of hanging."""
    async with asyncio.timeout(5):
        await hass.services.async_call(
            "fan", service, {"entity_id": one_id(hass, "fan"), **data}, blocking=True
        )


def _attr(hass: HomeAssistant, name: str) -> Any:
    return hass.states.get(one_id(hass, "fan")).attributes[name]


TOGGLE_KEYS = [
    ("set_direction", "direction", "direction", "forward", "reverse", "fan_reverse"),
    ("set_preset_mode", "preset_mode", "preset_mode", "normal", "natural", "fan_natural"),
]


@pytest.mark.parametrize(("service", "field", "attr", "start", "end", "key"), TOGGLE_KEYS)
async def test_two_requests_for_the_same_state_press_a_toggle_key_once(
    hass: HomeAssistant, service, field, attr, start, end, key
) -> None:
    """The second request finds the state already reached and stays silent."""
    _entry, calls = await setup_full(hass)
    await _fan(hass, service, **{field: start})
    calls.clear()
    slow_gateway(hass, calls)

    await asyncio.gather(*(_fan(hass, service, **{field: end}) for _ in range(2)))

    assert actions_sent(calls) == [key]
    assert _attr(hass, attr) == end


@pytest.mark.parametrize(("service", "field", "attr", "start", "end", "key"), TOGGLE_KEYS)
async def test_two_opposite_requests_both_press(
    hass: HomeAssistant, service, field, attr, start, end, key
) -> None:
    """There and back at the same instant ends where the last one asked."""
    _entry, calls = await setup_full(hass)
    await _fan(hass, service, **{field: start})
    calls.clear()
    slow_gateway(hass, calls)

    await asyncio.gather(
        _fan(hass, service, **{field: end}), _fan(hass, service, **{field: start})
    )

    assert actions_sent(calls) == [key, key]
    assert _attr(hass, attr) == start


@pytest.mark.parametrize(
    ("service", "start", "data", "frames", "end"),
    [
        ("increase_speed", 33, {}, ["fan_speed_2", "fan_speed_3"], 100),
        ("decrease_speed", 100, {}, ["fan_speed_2", "fan_speed_1"], 33),
        ("decrease_speed", 67, {}, ["fan_speed_1", "fan_off"], 0),
        ("increase_speed", 33, {"percentage_step": 34}, ["fan_speed_2", "fan_speed_3"], 100),
        ("decrease_speed", 100, {"percentage_step": 33}, ["fan_speed_2", "fan_speed_1"], 33),
    ],
)
async def test_two_speed_steps_move_two_speeds(
    hass: HomeAssistant, service, start, data, frames, end
) -> None:
    """Each step starts from the speed the previous one reached."""
    _entry, calls = await setup_full(hass)
    await _fan(hass, "set_percentage", percentage=start)
    calls.clear()
    slow_gateway(hass, calls)

    await asyncio.gather(*(_fan(hass, service, **data) for _ in range(2)))

    assert actions_sent(calls) == frames
    assert _attr(hass, "percentage") == end


async def test_speed_and_preset_in_one_request_go_through(hass: HomeAssistant) -> None:
    """One request made of two presses does not wait for itself."""
    _entry, calls = await setup_relative(hass, natural_control="dedicated")
    slow_gateway(hass, calls)

    await _fan(hass, "turn_on", percentage=67, preset_mode="natural")

    assert actions_sent(calls) == ["fan_speed_2", "fan_natural"]
    assert _attr(hass, "preset_mode") == "natural"


@pytest.mark.parametrize(
    ("service", "data", "speed"),
    [
        ("turn_on", {}, "fan_speed_1"),
        ("set_percentage", {"percentage": 67}, "fan_speed_2"),
        ("increase_speed", {}, "fan_speed_1"),
    ],
)
async def test_a_deferred_preset_goes_through_with_the_start(
    hass: HomeAssistant, service, data, speed
) -> None:
    """The airflow press held back while stopped follows whatever starts the fan."""
    _entry, calls = await setup_relative(hass, natural_control="dedicated")
    await _fan(hass, "turn_off")
    await _fan(hass, "set_preset_mode", preset_mode="natural")
    calls.clear()
    slow_gateway(hass, calls)

    await _fan(hass, service, **data)

    assert actions_sent(calls) == [speed, "fan_natural"]


async def test_a_failed_press_lets_the_next_request_through(hass: HomeAssistant) -> None:
    """A gateway that refuses the first press does not silence the second."""
    _entry, calls = await setup_full(hass)
    await _fan(hass, "set_direction", direction="forward")
    calls.clear()
    attempts = 0

    async def _fail_once(call) -> None:
        nonlocal attempts
        attempts += 1
        first = attempts == 1
        await asyncio.sleep(0)
        if first:
            raise HomeAssistantError("node offline")
        calls.append(dict(call.data))

    hass.services.async_register("esphome", TRANSMIT_SERVICE, _fail_once)

    results = await asyncio.gather(
        *(_fan(hass, "set_direction", direction="reverse") for _ in range(2)),
        return_exceptions=True,
    )

    assert [type(r) for r in results] == [HomeAssistantError, type(None)]
    assert actions_sent(calls) == ["fan_reverse"]
    assert _attr(hass, "direction") == "reverse"
