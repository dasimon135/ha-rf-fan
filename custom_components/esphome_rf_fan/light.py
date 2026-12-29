"""Light platform for RF Fan."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .actions import caps_from_data
from .const import (
    ACTION_LIGHT_BRIGHT_DOWN,
    ACTION_LIGHT_BRIGHT_UP,
    ACTION_LIGHT_OFF,
    ACTION_LIGHT_ON,
    ACTION_LIGHT_TOGGLE,
    AXIS_LEVEL,
    COLOR_CONTROL_CYCLE,
    CONF_HAS_LIGHT,
    CONF_LIGHT_CONTROL,
    DEFAULT_LIGHT_LEVEL_STEPS,
    EVENT_RF_FAN_RECEIVED,
    LIGHT_CONTROL_ON_OFF,
    LIGHT_CONTROL_TOGGLE,
    LIGHT_LEVEL_RELATIVE,
)
from .entity import RfFanBaseEntity

_LOGGER = logging.getLogger(__name__)


def brightness_to_position(brightness: int, steps: int = DEFAULT_LIGHT_LEVEL_STEPS) -> int:
    """Map Home Assistant's 1-255 brightness onto a 0-based step position.

    Position p means "p presses up from the bottom", so position 0 is the dimmest
    the lamp goes while still on — never off. Turning the light off is a separate
    action, not the bottom of the range.
    """
    position = round(brightness * steps / 255) - 1
    return max(0, min(steps - 1, position))


def position_to_brightness(position: int, steps: int = DEFAULT_LIGHT_LEVEL_STEPS) -> int:
    """Map a step position back onto 1-255, so the top position reads as full."""
    return max(1, min(255, round(255 * (position + 1) / steps)))


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the light entity if the fan has a light."""
    if not config_entry.data.get(CONF_HAS_LIGHT, True):
        return

    async_add_entities([RfFanLightEntity(hass, config_entry)])


class RfFanLightEntity(RfFanBaseEntity, RestoreEntity, LightEntity):
    """Generic RF light: on/off, plus dead-reckoned brightness when the remote steps it.

    `ColorMode.BRIGHTNESS` is declared only when the remote actually has +/- keys.
    Declaring it otherwise would put a slider in front of the user that cannot move
    anything. Where it is declared, the brightness is genuinely assumed: the lamp
    never reports back, so the position is "presses counted from the bottom" and the
    resynchronise button is the way back when it drifts.
    """

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize the light entity."""
        super().__init__(hass, config_entry)
        self._attr_unique_id = f"{config_entry.entry_id}_light"
        self._attr_translation_key = "light"
        self._is_on: bool | None = None
        # Serialises power requests; see `async_turn_on`.
        self._power_lock = asyncio.Lock()
        # The last toggle press made for a power request: (context id, turn_on).
        self._last_toggle_press: tuple[str, bool] | None = None
        self._event_unsub = None
        self._signal_unsub = None
        self._state_unsub = None

        caps = caps_from_data(dict(config_entry.data))
        self._has_level: bool = caps["light_level"] == LIGHT_LEVEL_RELATIVE
        # Read as the config flow reads it: an entry without the key is a toggle.
        self._two_key_power: bool = (
            config_entry.data.get(CONF_LIGHT_CONTROL, LIGHT_CONTROL_TOGGLE)
            == LIGHT_CONTROL_ON_OFF
        )

        if self._has_level:
            self._attr_color_mode = ColorMode.BRIGHTNESS
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
        else:
            self._attr_color_mode = ColorMode.ONOFF
            self._attr_supported_color_modes = {ColorMode.ONOFF}

    @property
    def is_on(self) -> bool | None:
        """Return the assumed on/off state."""
        return self._is_on

    @property
    def brightness(self) -> int | None:
        """Return the assumed brightness, or None while the position is unknown."""
        if not self._has_level:
            return None
        position = self._runtime.level_position
        return (
            None
            if position is None
            else position_to_brightness(position, self._light_level_steps)
        )

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Declare an in-place rename safe (see `RfFanBaseEntity`)."""
        super().async_entity_id_changed(old_entity_id)

    async def async_added_to_hass(self) -> None:
        """Restore the assumed state (without a color bump), then subscribe to RF events."""
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in ("on", "off"):
            self._is_on = last_state.state == "on"
            # Share the restored state so the color select gates correctly on startup.
            self._runtime.light_on = self._is_on
            if self._has_level and self._runtime.level_position is None:
                restored = last_state.attributes.get(ATTR_BRIGHTNESS)
                if isinstance(restored, (int, float)) and restored > 0:
                    self._runtime.level_position = brightness_to_position(
                        int(restored), self._light_level_steps
                    )
            async_dispatcher_send(self.hass, self._kelvin_signal())
        self._event_unsub = self.hass.bus.async_listen(EVENT_RF_FAN_RECEIVED, self._handle_rf_event)
        self._state_unsub = async_dispatcher_connect(
            self.hass, self._light_state_signal(), self._on_light_state_declared
        )
        if self._has_level:
            self._signal_unsub = async_dispatcher_connect(
                self.hass, self._level_signal(), self._on_level_changed
            )

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe the callbacks."""
        if self._event_unsub is not None:
            self._event_unsub()
            self._event_unsub = None
        if self._signal_unsub is not None:
            self._signal_unsub()
            self._signal_unsub = None
        if self._state_unsub is not None:
            self._state_unsub()
            self._state_unsub = None

    @callback
    def _on_level_changed(self) -> None:
        """Refresh when the position select declares a different brightness."""
        self.async_write_ha_state()

    def _bump_kelvin(self) -> None:
        """Advance the color position by one step, on the remotes that work that way.

        This models one shape and one only: a single cycling key, on a fixture that
        walks its colour forward every time it is powered. A +/- pair has no reason
        to behave that way, and nobody has measured one that does -- while the cost
        of assuming it is real, because a clamped range (#32) accumulates the
        spurious steps against the top stop instead of rolling them around, until
        the assumed position pins there and the lamp has not moved at all (#38).

        If a `relative` lamp is ever measured advancing on power-on, that is a
        capability of its own rather than something to infer from the colour keys.
        """
        if self._color_control != COLOR_CONTROL_CYCLE:
            return
        self._advance_kelvin_position()
        async_dispatcher_send(self.hass, self._kelvin_signal())

    def _publish_light_state(self) -> None:
        """Share the assumed on/off state (so the color select can gate on it) and refresh."""
        self._runtime.light_on = self._is_on
        if self._is_on is False:
            self._cancel_walks()
        async_dispatcher_send(self.hass, self._kelvin_signal())
        async_dispatcher_send(self.hass, self._light_state_signal())
        self.async_write_ha_state()

    @callback
    def _on_light_state_declared(self) -> None:
        """Adopt a state declared elsewhere, without pressing anything.

        The declaration select writes the shared belief and says so; this is the
        light entity agreeing with it. Guarded because the light announces on the
        same signal when it moves the belief itself, and re-adopting its own value
        would be a write for nothing.
        """
        declared = self._runtime.light_on
        if declared is self._is_on:
            return
        self._is_on = declared
        # The belief moved without a press: the next request presses, whatever its context.
        self._last_toggle_press = None
        if declared is False:
            self._cancel_walks()
        async_dispatcher_send(self.hass, self._kelvin_signal())
        self.async_write_ha_state()

    def _set_level_position(self, position: int) -> None:
        """Record a brightness step that actually went on the air, and refresh."""
        self._runtime.level_position = position
        async_dispatcher_send(self.hass, self._level_signal())
        self.async_write_ha_state()

    async def _async_walk_brightness(self, brightness: int) -> None:
        """Step the lamp to the position matching `brightness`."""
        await self._async_walk(
            AXIS_LEVEL,
            up_action=ACTION_LIGHT_BRIGHT_UP,
            down_action=ACTION_LIGHT_BRIGHT_DOWN,
            target=brightness_to_position(brightness, self._light_level_steps),
            size=self._light_level_steps,
            # A brightness range has two end stops; it does not come round.
            wrap=False,
            get_position=lambda: self._runtime.level_position,
            set_position=self._set_level_position,
        )

    async def _async_transmit_power(self, *, turn_on: bool) -> bool:
        """Put a power command on the air.

        An absolute `light_on`/`light_off` always goes out: it lands the lamp where
        it was asked, whatever it was doing, so re-sending one is a free
        re-assertion of a drifted state.

        The `light_toggle` fallback does not go out towards the state the lamp is
        already believed to be in. It is a flip, not a request: "Hey Google, turn
        off the lights" calls `light.turn_off` on every exposed light, and on a lamp
        believed off the flip lit it while Home Assistant kept saying off.

        That used to be the resynchronisation gesture (#45): press OFF on a lamp
        believed off to flip a lamp that was really lit. The "Assumed light state"
        select replaced it -- it declares the truth without a press -- and the raw
        flip stays one press away on the gateway's own button, which bypasses the
        integration's belief entirely. An unknown state still transmits: nothing is
        established until something goes out.

        One more exception, and it is not about the state at all: ONE request reaching
        the lamp twice. A `light.turn_on` aimed at an area reaches the lamp directly
        and again through every light group of that area, which relays the call
        under the caller's `Context` (Home Assistant's groups and Magic Areas' both
        do). On the `light_toggle` fallback the second press flipped the lamp back
        behind Home Assistant's back. So the fallback is not pressed again for the
        same context and the same direction as the press just made -- the belief
        alone cannot catch it, since both arrivals may read it before either press
        lands. A script's on, off, on alternates direction and presses three
        times, and an absolute
        `light_on`/`light_off` is re-sent regardless, since repeating it is harmless.
        The claim is taken before anything is awaited, so the two arrivals may come
        in either order, or at once. Returns False for the dropped repeat, which
        leaves the belief to the press that did go out.
        """
        absolute = ACTION_LIGHT_ON if turn_on else ACTION_LIGHT_OFF
        if self._codes.get(absolute) or (
            self._two_key_power and not self._codes.get(ACTION_LIGHT_TOGGLE)
        ):
            # Also taken when a two-key remote has no code for this direction and no
            # toggle to fall back on, so the error names the key the reconfigure
            # recap lists as "to learn", not a toggle this remote never had (#87).
            return await self._async_transmit_action(absolute)
        if self._is_on is turn_on:
            _LOGGER.debug(
                "Light already believed %s: not pressing %s",
                "on" if turn_on else "off",
                ACTION_LIGHT_TOGGLE,
            )
            return False
        press = None if self._context is None else (self._context.id, turn_on)
        if press is not None and press == self._last_toggle_press:
            _LOGGER.debug("Not pressing %s twice for one request", ACTION_LIGHT_TOGGLE)
            return False
        self._last_toggle_press = press
        sent = False
        try:
            sent = await self._async_transmit_action(ACTION_LIGHT_TOGGLE)
        finally:
            if not sent:
                self._last_toggle_press = None
        return sent

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the light, and step it to a requested brightness.

        Home Assistant sets a brightness through this same service, so this is two
        commands wearing one name. Powering a lamp that is already lit is not part
        of what a brightness request asked for, and on a toggle-only remote that
        stray press switched the lamp off at every move of the slider (#41).

        A bare `light.turn_on` presses the key unless it is the `light_toggle`
        fallback and the lamp is already believed on -- see `_async_transmit_power`.
        """
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        # One power request at a time, from reading the belief to updating it. The
        # press goes over the network, and a second request arriving during that
        # wait read the belief the first had not updated yet: two requests for the
        # same state both pressed the toggle, and the lamp ended where it started.
        async with self._power_lock:
            was_on = self._is_on
            # The power key rides along rather than being asked for: nothing to do.
            rides_along = self._has_level and brightness is not None and was_on is True
            if not rides_along and not await self._async_transmit_power(turn_on=True):
                return

            self._is_on = True
            # The hardware only advances the color on a real OFF->ON transition.
            if not was_on:
                self._bump_kelvin()
            self._publish_light_state()

        # Applied after the power: the +/- keys only reach a lamp that is already lit.
        if self._has_level and brightness is not None:
            await self._async_walk_brightness(int(brightness))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the light."""
        async with self._power_lock:
            if await self._async_transmit_power(turn_on=False):
                self._is_on = False
                self._publish_light_state()

    def _step_level(self, delta: int) -> None:
        """Move the assumed brightness one notch, clamping at both ends."""
        current = self._runtime.level_position
        moved = (0 if current is None else current) + delta
        self._runtime.level_position = max(0, min(self._light_level_steps - 1, moved))
        async_dispatcher_send(self.hass, self._level_signal())
        self.async_write_ha_state()

    @callback
    def _handle_rf_event(self, event: Any) -> None:
        """Update the light state from the received RF actions."""
        action = self._received_action(event)
        if action is None:
            return

        if action == ACTION_LIGHT_ON:
            was_on = self._is_on
            self._is_on = True
            if not was_on:
                self._bump_kelvin()
            self._publish_light_state()
            return

        if action == ACTION_LIGHT_OFF:
            self._is_on = False
            self._publish_light_state()
            return

        if action == ACTION_LIGHT_TOGGLE and self._is_on is not None:
            self._is_on = not self._is_on
            if self._is_on:
                self._bump_kelvin()
            self._publish_light_state()
            return

        # A press on the physical +/- keys is a known delta, so the assumed
        # brightness follows the remote as well as it follows Home Assistant.
        if action == ACTION_LIGHT_BRIGHT_UP:
            self._step_level(1)
        elif action == ACTION_LIGHT_BRIGHT_DOWN:
            self._step_level(-1)
