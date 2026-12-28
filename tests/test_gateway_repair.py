"""The repair raised when the gateway's transmit service is missing."""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir

from custom_components.esphome_rf_fan.const import DOMAIN
from tests.ha_helpers import full_entry, one_id


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading of the custom component for all tests in the module."""
    yield


async def test_removing_a_fan_takes_its_gateway_repair_with_it(hass: HomeAssistant) -> None:
    """The repair names a fan: once the fan is gone, nothing can ever clear it.

    It is not fixable and only a successful transmission deletes it, so it stayed
    in the repairs list until the next restart, about a fan that no longer exists.
    """
    entry = full_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "fan", "turn_off", {"entity_id": one_id(hass, "fan")}, blocking=True
        )
    issue_id = f"gateway_service_missing_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
