"""Following the physical remote through a raw-timings gateway (requires phcc)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant

from tests.ha_helpers import fire_rf, one_id, setup_full
from tests.test_raw_code import LEARNED, ONE, THREE, TWO, capture

RAW_CODES = {
    "light_toggle": LEARNED[ONE],
    "fan_speed_2": LEARNED[TWO],
    "fan_off": LEARNED[THREE],
}


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading of the custom component for all tests in the module."""
    yield


async def _lamp_on(hass: HomeAssistant, entry) -> str:
    """Give the lamp a known state: a toggle key cannot flip an unknown one."""
    light_id = one_id(hass, "light")
    await hass.services.async_call("light", "turn_on", {"entity_id": light_id}, blocking=True)
    entry.runtime_data.echo_codes.clear()
    assert hass.states.get(light_id).state == "on"
    return light_id


async def test_speed_and_off_are_followed(hass: HomeAssistant) -> None:
    """A press whose timings differ from the learned ones moves the fan."""
    entry, calls = await setup_full(hass, extra_codes=RAW_CODES)
    fan_id = one_id(hass, "fan")

    await fire_rf(hass, capture(TWO, TWO, seed=50))
    assert hass.states.get(fan_id).state == "on"
    assert hass.states.get(fan_id).attributes["percentage"] == 67

    await fire_rf(hass, capture(THREE, THREE, seed=51))
    assert hass.states.get(fan_id).state == "off"
    assert calls == []
    assert entry.runtime_data.last_unmatched_code is None


async def test_our_own_echo_does_not_flip_the_light(hass: HomeAssistant) -> None:
    """The echo comes back with other timings and must still be recognised."""
    await setup_full(hass, extra_codes=RAW_CODES)
    light_id = one_id(hass, "light")
    await hass.services.async_call("light", "turn_on", {"entity_id": light_id}, blocking=True)

    await fire_rf(hass, capture(ONE, ONE, seed=52))

    assert hass.states.get(light_id).state == "on"


async def test_a_held_key_is_one_press(hass: HomeAssistant) -> None:
    """Holding a key gives several long captures, each reported when it ends.

    They are further apart than the de-bounce window, but there is no silence
    between them: the light must flip once.
    """
    entry, _ = await setup_full(hass, extra_codes=RAW_CODES)
    light_id = await _lamp_on(hass, entry)
    seen = entry.runtime_data.receive_seen

    for seed in range(3):
        await fire_rf(hass, capture(*[ONE] * 6, seed=60 + seed))
        assert hass.states.get(light_id).state == "off"
        for code in seen:
            seen[code] -= 0.33


async def test_two_presses_flip_the_light_twice(hass: HomeAssistant) -> None:
    """A second press after a pause is a second press."""
    entry, _ = await setup_full(hass, extra_codes=RAW_CODES)
    light_id = await _lamp_on(hass, entry)
    seen = entry.runtime_data.receive_seen

    await fire_rf(hass, capture(*[ONE] * 4, seed=70))
    assert hass.states.get(light_id).state == "off"
    for code in seen:
        seen[code] -= 1.0
    await fire_rf(hass, capture(*[ONE] * 4, seed=71))
    assert hass.states.get(light_id).state == "on"


async def test_an_unreadable_raw_frame_changes_nothing(hass: HomeAssistant) -> None:
    """It is kept for the diagnostics, like any other unknown code."""
    entry, _ = await setup_full(hass, extra_codes=RAW_CODES)
    light_id = await _lamp_on(hass, entry)
    damaged = capture(ONE[:20], seed=80)

    await fire_rf(hass, damaged)

    assert hass.states.get(light_id).state == "on"
    assert entry.runtime_data.last_unmatched_code == damaged
