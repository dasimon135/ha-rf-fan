"""Switch platform for RF Fan (sound toggle)."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import ACTION_SOUND_TOGGLE, CONF_HAS_SOUND, EVENT_RF_FAN_RECEIVED
from .entity import RfFanBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sound switch if the fan supports sound."""
    if not config_entry.data.get(CONF_HAS_SOUND, False):
        return

    async_add_entities([RfFanSoundSwitch(hass, config_entry)])


class RfFanSoundSwitch(RfFanBaseEntity, RestoreEntity, SwitchEntity):
    """Sound switch with assumed state (single toggle)."""

    # The beep is a device setting rather than something being switched on/off.
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize the sound switch."""
        super().__init__(hass, config_entry)
        self._attr_unique_id = f"{config_entry.entry_id}_sound"
        self._attr_translation_key = "sound"
        self._is_on: bool | None = None
        self._power_lock = asyncio.Lock()
        self._event_unsub = None

    @property
    def is_on(self) -> bool | None:
        """Return the assumed sound state."""
        return self._is_on

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Declare an in-place rename safe (see `RfFanBaseEntity`)."""
        super().async_entity_id_changed(old_entity_id)

    async def async_added_to_hass(self) -> None:
        """Restore the assumed sound state, then subscribe to RF events."""
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in ("on", "off"):
            self._is_on = last_state.state == "on"
        self._event_unsub = self.hass.bus.async_listen(EVENT_RF_FAN_RECEIVED, self._handle_rf_event)

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe the callbacks."""
        if self._event_unsub is not None:
            self._event_unsub()
            self._event_unsub = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the sound."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the sound."""
        await self._async_set(False)

    async def _async_set(self, turn_on: bool) -> None:
        """Press the toggle key unless the sound is already believed there.

        One request at a time, from reading the belief to updating it: the press
        goes over the network, and a second request arriving during that wait read
        a belief the first had not updated yet, and pressed the key again.
        """
        async with self._power_lock:
            if self._is_on is turn_on:
                return
            if await self._async_transmit_action(ACTION_SOUND_TOGGLE):
                self._is_on = turn_on
                self.async_write_ha_state()

    @callback
    def _handle_rf_event(self, event: Any) -> None:
        """Toggle the sound state from the received RF action."""
        action = self._received_action(event)
        if action == ACTION_SOUND_TOGGLE and self._is_on is not None:
            self._is_on = not self._is_on
            self.async_write_ha_state()
