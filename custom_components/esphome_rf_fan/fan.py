"""Fan platform for RF Fan."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.fan import (
    DIRECTION_FORWARD,
    DIRECTION_REVERSE,
    FanEntity,
    FanEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import (
    ExtraStoredData,
    RestoredExtraData,
    RestoreEntity,
)

from .actions import caps_from_data, natural_level_count
from .const import (
    ACTION_FAN_NATURAL,
    ACTION_FAN_NATURAL_REVERSE,
    ACTION_FAN_OFF,
    ACTION_FAN_OFF_REVERSE,
    ACTION_FAN_ON,
    ACTION_FAN_REVERSE,
    CONF_SPEED_COUNT,
    DIRECTION_CONTROL_NONE,
    DIRECTION_CONTROL_PER_SPEED,
    EVENT_RF_FAN_RECEIVED,
    NATURAL_CONTROL_DEDICATED,
    NATURAL_CONTROL_NONE,
    PRESET_NATURAL,
    PRESET_NORMAL,
    natural_action,
    preset_natural,
    speed_action,
)
from .entity import RfFanBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the fan entity."""
    async_add_entities([RfFanEntity(hass, config_entry)])


class RfFanEntity(RfFanBaseEntity, RestoreEntity, FanEntity):
    """Generic RF fan with assumed state."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize the fan entity."""
        super().__init__(hass, config_entry)
        self._attr_unique_id = f"{config_entry.entry_id}_fan"
        # Primary entity of the device: name=None makes it carry the device
        # name (avoids a redundant "…Fan" suffix).
        self._attr_name = None
        self._speed_count: int = int(config_entry.data[CONF_SPEED_COUNT])
        # Home Assistant derives `percentage_step` from this, and plans
        # `fan.increase_speed` / `fan.decrease_speed` with it. Left at its default
        # of 100, both services re-sent the current speed and never moved it.
        self._attr_speed_count = self._speed_count
        self._is_on: bool | None = None
        self._percentage: int | None = None
        # One request at a time, from reading the belief to updating it: a press
        # goes over the network, and a second request arriving during that wait
        # read a belief the first had not updated yet. Two requests for the same
        # direction pressed the toggle key twice and cancelled each other out.
        #
        # An asyncio lock cannot be taken twice by the same request, so only the
        # services take it. What they share (`_async_start`, `_async_stop`,
        # `_async_send_speed`, `_async_apply_preset`...) runs with it already held
        # and must never call a service method back.
        self._request_lock = asyncio.Lock()
        self._event_unsub = None
        self._timer_unsub = None

        # Optional capabilities (config flow)
        caps = caps_from_data(dict(config_entry.data))
        self._direction_control: str = caps["direction_control"]
        self._has_direction: bool = self._direction_control != DIRECTION_CONTROL_NONE
        self._per_speed_direction: bool = (
            self._direction_control == DIRECTION_CONTROL_PER_SPEED
        )
        self._natural_control: str = caps["natural_control"]
        self._has_preset: bool = self._natural_control != NATURAL_CONTROL_NONE
        self._dedicated_preset: bool = (
            self._natural_control == NATURAL_CONTROL_DEDICATED
        )
        # How many airflow LEVELS this remote has keys for, 0 for the single-level
        # shape. Only a `dedicated` remote can declare levels -- a key that merely
        # flips carries no value to set -- and the config flow refuses the other
        # pairing, so a non-zero count already implies `_dedicated_preset`.
        self._natural_levels: int = natural_level_count(dict(config_entry.data))
        self._levelled_preset: bool = bool(self._natural_levels)

        # Supported features computed per instance based on the capabilities
        features = (
            FanEntityFeature.TURN_ON
            | FanEntityFeature.TURN_OFF
            | FanEntityFeature.SET_SPEED
        )
        if self._has_direction:
            features |= FanEntityFeature.DIRECTION
        if self._has_preset:
            features |= FanEntityFeature.PRESET_MODE
        self._attr_supported_features = features

        # One preset per declared level, plus `normal`. The single-level shape
        # keeps the exact spelling it has always had: a preset name IS the entity's
        # state, so renaming it would break every automation that compares against
        # it and every line of recorder history already written.
        self._preset_levels: dict[str, int] = {
            preset_natural(level): level
            for level in range(1, self._natural_levels + 1)
        }
        if self._has_preset:
            self._attr_preset_modes = [
                PRESET_NORMAL,
                *(self._preset_levels or (PRESET_NATURAL,)),
            ]

        # Assumed state of the optional capabilities
        self._direction: str | None = None
        self._preset: str | None = None
        # A `dedicated` airflow key is deaf while the fan is stopped, so a preset
        # asked for then is remembered and pressed once the fan is running.
        self._pending_preset: str | None = None

    @property
    def is_on(self) -> bool | None:
        """Return the assumed on/off state."""
        return self._is_on

    @property
    def percentage(self) -> int | None:
        """Return the speed as a percentage."""
        return self._percentage

    @property
    def current_direction(self) -> str | None:
        """Return the assumed rotation direction."""
        return self._direction

    @property
    def preset_mode(self) -> str | None:
        """Return the assumed preset."""
        return self._preset

    async def async_increase_speed(self, percentage_step: int | None = None) -> None:
        """One speed up, or Home Assistant's arithmetic when a step is given."""
        async with self._request_lock:
            await self._async_step_speed(1, percentage_step)

    async def async_decrease_speed(self, percentage_step: int | None = None) -> None:
        """One speed down (off below the lowest), or Home Assistant's arithmetic."""
        async with self._request_lock:
            await self._async_step_speed(-1, percentage_step)

    async def _async_step_speed(self, delta: int, percentage_step: int | None) -> None:
        """Move one notch on the fan's own speed index.

        Home Assistant plans a step-less call on a percentage grid of its own, and
        this fan stores `round(index * 100 / n)`: 17 % for speed 1 of 6 reads as
        just above speed 1 there, so its plan jumps a speed on the way up. Working
        on the index keeps the stored percentages as they are, which automations
        compare against.

        A given step is Home Assistant's own sum, done here because its version
        goes back through `async_set_percentage`, which takes the lock.
        """
        if percentage_step is not None:
            wanted = (self._percentage or 0) + delta * percentage_step
            await self._async_send_speed(max(0, min(100, wanted)))
            return
        running = self._is_on and self._percentage
        current = self._speed_index(self._percentage) if running else 0
        target = max(0, min(self._speed_count, current + delta))
        await self._async_send_speed(round(target * 100 / self._speed_count))

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Declare an in-place rename safe (see `RfFanBaseEntity`)."""
        super().async_entity_id_changed(old_entity_id)

    async def async_added_to_hass(self) -> None:
        """Restore the assumed state, then subscribe to RF events."""
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in ("on", "off"):
            self._is_on = last_state.state == "on"
            pct = last_state.attributes.get("percentage")
            if isinstance(pct, (int, float)):
                self._percentage = int(pct)
            if self._has_direction:
                direction = last_state.attributes.get("direction")
                if direction in (DIRECTION_FORWARD, DIRECTION_REVERSE):
                    self._direction = direction
            if self._has_preset:
                preset = last_state.attributes.get("preset_mode")
                # Membership rather than a fixed pair: the declared level count can
                # change on a reconfigure, and a preset the remote no longer has is
                # not a state this entity may claim to be in.
                if preset in (self._attr_preset_modes or ()):
                    self._preset = preset
            # The shown preset comes back with the state; the press it may still be
            # waiting for has to come back with it. Without it the fan starts in
            # normal airflow under a `natural` label, and picking `natural` again
            # does nothing, since that already is the state.
            extra = await self.async_get_last_extra_data()
            pending = extra.as_dict().get("pending_preset") if extra else None
            if (
                self._dedicated_preset
                and not self._is_on
                and pending is not None
                and pending == self._preset
            ):
                self._pending_preset = pending
        self._event_unsub = self.hass.bus.async_listen(EVENT_RF_FAN_RECEIVED, self._handle_rf_event)
        self._timer_unsub = async_dispatcher_connect(
            self.hass, self._timer_elapsed_signal(), self._on_timer_elapsed
        )
        if self._runtime.timer_lapsed_while_down and self._is_on:
            # The sensor was restored first (see `timer_lapsed_while_down`). The
            # first state is written once this returns.
            self._is_on = False
            self._percentage = 0

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        """Keep a deferred airflow press across a restart (see `async_added_to_hass`)."""
        return RestoredExtraData({"pending_preset": self._pending_preset})

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe the callbacks."""
        if self._event_unsub is not None:
            self._event_unsub()
            self._event_unsub = None
        if self._timer_unsub is not None:
            self._timer_unsub()
            self._timer_unsub = None

    @callback
    def _on_timer_elapsed(self) -> None:
        """The sleep timer ran out, so the fan has switched itself off (#85).

        Nothing is transmitted: the fan did it. The timer is a belief too: the
        remote's timer keys are followed (#86), but only on a gateway that reports
        codes, and a press the gateway missed is not heard. A timer that elapsed is
        still the common case, and the one a person set it for.
        """
        if not self._is_on:
            return
        self._is_on = False
        self._percentage = 0
        self.async_write_ha_state()

    def _clear_timer(self) -> None:
        """Clear the assumed sleep-timer when the fan is switched off."""
        if self._runtime.timer_ends_at is not None:
            self._runtime.timer_ends_at = None
            async_dispatcher_send(self.hass, self._timer_signal())

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn on the fan, optionally at a given speed and/or preset."""
        async with self._request_lock:
            await self._async_start(percentage, preset_mode)

    async def _async_start(self, percentage: int | None, preset_mode: str | None) -> None:
        """Start the fan, then press the airflow key if one is asked for or waiting."""
        if percentage is not None:
            await self._async_send_speed(percentage)
        elif await self._async_transmit_action(ACTION_FAN_ON, optional=True):
            self._is_on = True
            if self._percentage is None or self._percentage <= 0:
                self._percentage = round(100 / self._speed_count)
            self.async_write_ha_state()
        else:
            # No `fan_on` key: a speed key is what starts this fan. The one it is
            # already showing when it runs -- speed 1 here used to drop a fan at
            # full speed to its lowest while the state went on reading 100 % -- and
            # through the same path as any other speed, because a speed key is a
            # speed key: it ends a `dedicated` preset and settles the direction.
            running = self._is_on and self._percentage
            await self._async_send_speed(
                self._percentage if running else round(100 / self._speed_count)
            )

        # Applied last: the airflow preset is a separate button on the remote, and
        # the fan has to be running for it to take effect.
        if preset_mode is not None:
            await self._async_apply_preset(preset_mode)
        elif self._pending_preset is not None:
            # Asked for while the fan was stopped, where the key does nothing. The
            # fan is running now, so this is the first moment it can be heard.
            await self._async_apply_preset(self._pending_preset)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the fan."""
        async with self._request_lock:
            await self._async_stop()

    async def _async_stop(self) -> None:
        """Turn off the fan, in the direction it is actually running.

        A `per_speed` remote encodes the direction in every frame it sends, its off
        key included. Stopping a reversed fan with the forward off code does stop
        it, but leaves the receiver storing "forward" while Home Assistant still
        shows reverse -- so the next speed code starts it the wrong way round (#59,
        measured by @Ltek).

        `fan_off_reverse` is optional, and the fallback is the whole point: an entry
        configured before this existed has no such code, gets `fan_off` exactly as
        before, and never sees a failed transmission.
        """
        sent = False
        if self._per_speed_direction and self._direction == DIRECTION_REVERSE:
            sent = await self._async_transmit_action(ACTION_FAN_OFF_REVERSE, optional=True)
        if not sent:
            sent = await self._async_transmit_action(ACTION_FAN_OFF)
        if sent:
            self._is_on = False
            self._percentage = 0
            self._clear_timer()
            self.async_write_ha_state()

    def _speed_index(self, percentage: int) -> int:
        """Map a percentage onto a 1-based speed index."""
        step = 100 / self._speed_count
        return max(1, min(self._speed_count, round(percentage / step)))

    def _speed_action_for(self, index: int) -> str:
        """Speed action key for an index, in the current direction.

        With `direction_control: per_speed` the direction is not an action but a
        dimension of the speed code set, so it is resolved here. An unknown
        direction sends the forward set, which is also what makes the direction
        known from then on.
        """
        reverse = self._per_speed_direction and self._direction == DIRECTION_REVERSE
        return speed_action(index, reverse=reverse)

    def _natural_action_for(self, level: int | None = None) -> str:
        """Natural-airflow action key for a level, in the current direction.

        The mirror of `_speed_action_for`, one level down: a `per_speed` remote
        gives this key a code per direction as well, so sending the summer code
        while the fan is running in winter reaches the wrong receiver state — or
        nothing at all. An unknown direction sends the forward code, exactly as
        the speeds do.

        The reverse speeds need no such check because `per_speed` has always
        required them. This key is new, so an entry created before it existed is
        legitimately `per_speed` with a preset and no winter code; falling back
        leaves it behaving exactly as it did, rather than going silently dead
        until it is reconfigured.
        """
        reverse = self._per_speed_direction and self._direction == DIRECTION_REVERSE
        if level is not None:
            # A levelled remote learns its winter keys in the same pass as its
            # summer ones, so no entry can be missing one -- but the fallback costs
            # nothing and keeps a single rule for both shapes.
            if reverse and self._codes.get(natural_action(level, reverse=True)):
                return natural_action(level, reverse=True)
            return natural_action(level)
        if reverse and self._codes.get(ACTION_FAN_NATURAL_REVERSE):
            return ACTION_FAN_NATURAL_REVERSE
        return ACTION_FAN_NATURAL

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the speed."""
        async with self._request_lock:
            await self._async_send_speed(percentage)

    async def _async_send_speed(self, percentage: int) -> None:
        """Set the speed via a fan_speed_X action."""
        if percentage <= 0:
            await self._async_stop()
            return

        speed_index = self._speed_index(percentage)
        sent = await self._async_transmit_action(self._speed_action_for(speed_index))
        if sent:
            self._is_on = True
            self._percentage = round(speed_index * (100 / self._speed_count))
            # Read before the speed key clears it: a preset asked for while the fan
            # was stopped has been waiting for exactly this frame.
            deferred = self._pending_preset
            # A speed key is how a `dedicated` remote leaves the preset -- measured,
            # and the reason this shape exists (#34).
            self._leave_dedicated_preset()
            if self._per_speed_direction and self._direction is None:
                # The forward set is what just went on the air, so the direction is
                # no longer a guess.
                self._direction = DIRECTION_FORWARD
            self.async_write_ha_state()
            if deferred is not None:
                # The fan is running now, so this is the first moment the airflow
                # key can be heard -- whichever service started it. The bundled
                # card's speed segments and the more-info slider both come through
                # here rather than through `turn_on`.
                await self._async_apply_preset(deferred)

    async def async_set_direction(self, direction: str) -> None:
        """Set the rotation direction."""
        async with self._request_lock:
            await self._async_apply_direction(direction)

    async def _async_apply_direction(self, direction: str) -> None:
        """Set the rotation direction.

        Two remote shapes, and they differ in how much they can promise:

        - `toggle`: one key that flips the direction. From an unknown direction a
          single toggle cannot guarantee the absolute target — inherent to assumed
          state, and the reason the mode below exists.
        - `per_speed`: no direction key at all. The remote stores the mode and emits
          a different speed code per direction, so setting the direction means
          re-sending the current speed from the other code set. The result is
          absolute: the direction is known, not dead-reckoned.
        """
        if self._direction == direction:
            return

        if self._per_speed_direction:
            previous = self._direction
            self._direction = direction
            if self._is_on and self._percentage:
                index = self._speed_index(self._percentage)
                # The new direction is set first because it is what picks the code.
                # Nothing went on the air if that raises (code never learned, #87,
                # or the gateway refused it): the fan has not changed direction, so
                # neither may the assumed state.
                try:
                    sent = await self._async_transmit_action(self._speed_action_for(index))
                except HomeAssistantError:
                    self._direction = previous
                    raise
                if not sent:
                    self._direction = previous
                    return
                # That was a speed key, and on a `dedicated` remote a speed key is
                # what leaves the airflow preset (#34).
                self._leave_dedicated_preset()
            # Fan off: nothing to re-send, and the direction applies to the next
            # speed code sent. Recording it now is what makes that code the right one.
            self.async_write_ha_state()
            return

        sent = await self._async_transmit_action(ACTION_FAN_REVERSE)
        if sent:
            self._direction = direction
            self.async_write_ha_state()

    def _leave_dedicated_preset(self) -> None:
        """Record that a speed took the fan out of the airflow preset.

        Only for a `dedicated` remote: there a speed key genuinely ends the preset.
        A `toggle` remote has never been measured doing that, and inventing it
        would desynchronise the one shape that works today.
        """
        # The deferred press goes with it. Left armed behind a state that reads
        # `normal`, it went on the air at the next `turn_on`, unasked.
        self._pending_preset = None
        if self._dedicated_preset and self._preset not in (None, PRESET_NORMAL):
            self._preset = PRESET_NORMAL

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Enter or leave the natural airflow preset."""
        async with self._request_lock:
            await self._async_apply_preset(preset_mode)

    async def _async_apply_preset(self, preset_mode: str) -> None:
        """Enter or leave the natural airflow preset.

        The two shapes leave it by pressing different keys, because they are
        different keys:

        - `toggle`: one key that flips. Entering and leaving are the same press,
          which is why nothing else here has to know the current preset.
        - `dedicated`: the key SETS the preset, so pressing it again changes
          nothing. What leaves the preset is a speed key -- the current speed,
          re-sent, so the fan carries on at the speed Home Assistant already shows
          (#34, measured by @elmr91). Entering while the fan is stopped is deferred
          rather than transmitted: the key is deaf then, and a press that cannot
          land must not be recorded as one.
        """
        # `_pending_preset` is what keeps this from swallowing the deferred press:
        # the preset was recorded when the fan was stopped, so the assumed state
        # already says natural while the key has never been pressed.
        if self._preset == preset_mode and self._pending_preset is None:
            return

        if not self._dedicated_preset:
            sent = await self._async_transmit_action(self._natural_action_for())
            if sent:
                self._preset = preset_mode
                self.async_write_ha_state()
            return

        if preset_mode != PRESET_NORMAL:
            # `None` on the single-level shape, which is what `_natural_action_for`
            # reads as "the one airflow key".
            level = self._preset_levels.get(preset_mode)
            if not (self._is_on and self._percentage):
                # Deferred, and shown: the fan is stopped, so the next start is what
                # carries it. Mirrors how `per_speed` records a direction with the
                # fan off, for the same reason -- the code that acts on it comes later.
                self._preset = preset_mode
                self._pending_preset = preset_mode
                self.async_write_ha_state()
                return
            if await self._async_transmit_action(self._natural_action_for(level)):
                self._preset = preset_mode
                self._pending_preset = None
                self.async_write_ha_state()
            return

        # Leaving: send the speed the fan is already assumed to be running at. With
        # the fan stopped there is no speed to send, and nothing to leave.
        self._pending_preset = None
        if not (self._is_on and self._percentage):
            self._preset = preset_mode
            self.async_write_ha_state()
            return
        index = self._speed_index(self._percentage)
        if await self._async_transmit_action(self._speed_action_for(index)):
            self._preset = preset_mode
            self.async_write_ha_state()

    @callback
    def _handle_rf_event(self, event: Any) -> None:
        """Update the local state when the physical remote is used."""
        action = self._received_action(event)
        if action is None:
            return

        if action in (ACTION_FAN_OFF, ACTION_FAN_OFF_REVERSE):
            self._is_on = False
            self._percentage = 0
            # Both off keys name their direction, so hearing one is an ABSOLUTE
            # reading of a state that is otherwise dead-reckoned. Only trust it when
            # the remote actually has the pair: with `fan_off` alone that key is
            # direction-agnostic, and inferring "forward" from it would invent a
            # fact the frame does not carry.
            if self._per_speed_direction and ACTION_FAN_OFF_REVERSE in self._codes:
                self._direction = (
                    DIRECTION_REVERSE
                    if action == ACTION_FAN_OFF_REVERSE
                    else DIRECTION_FORWARD
                )
            self._clear_timer()
            self.async_write_ha_state()
            return

        if action == ACTION_FAN_ON:
            if not self._is_on:
                # The airflow key is deaf while the fan is stopped, so a fan started
                # from the remote runs in normal airflow, and a preset asked for
                # meanwhile never went on the air. Left armed, it was pressed after
                # the next speed key: the one gesture that leaves it.
                self._leave_dedicated_preset()
            self._is_on = True
            if self._percentage is None or self._percentage <= 0:
                self._percentage = round(100 / self._speed_count)
            self.async_write_ha_state()
            return

        if action == ACTION_FAN_REVERSE:
            self._direction = (
                DIRECTION_FORWARD
                if self._direction == DIRECTION_REVERSE
                else DIRECTION_REVERSE
            )
            self.async_write_ha_state()
            return

        if self._levelled_preset:
            for level in range(1, self._natural_levels + 1):
                for reverse in (False, True):
                    if action != natural_action(level, reverse=reverse):
                        continue
                    # A levelled key SETS its level and never flips it, so it reads
                    # exactly like a speed code. It does NOT start the fan: on this
                    # shape of remote the airflow key is deaf while the fan is
                    # stopped (#34), so recording an "on" here would invent a fact
                    # the frame does not carry.
                    self._preset = preset_natural(level)
                    self._pending_preset = None
                    if self._per_speed_direction:
                        self._direction = (
                            DIRECTION_REVERSE if reverse else DIRECTION_FORWARD
                        )
                    self.async_write_ha_state()
                    return

        if action in (ACTION_FAN_NATURAL, ACTION_FAN_NATURAL_REVERSE):
            # A `dedicated` key SETS the preset: following it as a flip drifts by
            # one press every time the fan is already in the preset, which on this
            # shape of remote is exactly when it gets pressed again.
            self._preset = (
                PRESET_NATURAL
                if self._dedicated_preset
                else (PRESET_NORMAL if self._preset == PRESET_NATURAL else PRESET_NATURAL)
            )
            self._pending_preset = None
            # Like a reverse speed code, the winter natural code says which
            # direction the remote is in as well as which preset was pressed. The
            # guard matters: on a `toggle` remote the direction is dead-reckoned
            # from its own key, and a preset press must not overwrite it.
            if self._per_speed_direction:
                self._direction = (
                    DIRECTION_REVERSE
                    if action == ACTION_FAN_NATURAL_REVERSE
                    else DIRECTION_FORWARD
                )
            self.async_write_ha_state()
            return

        # A reverse speed code identifies the speed AND the direction at once, which
        # is why `per_speed` tracks the physical remote better than a toggle can: a
        # toggle press tells you the direction changed, this tells you what it is.
        if self._per_speed_direction:
            for index in range(1, self._speed_count + 1):
                if action == speed_action(index, reverse=True):
                    self._is_on = True
                    self._percentage = round(index * (100 / self._speed_count))
                    self._direction = DIRECTION_REVERSE
                    self._leave_dedicated_preset()
                    self.async_write_ha_state()
                    return

        for idx in range(1, self._speed_count + 1):
            if action == speed_action(idx):
                self._is_on = True
                self._percentage = round(idx * (100 / self._speed_count))
                if self._per_speed_direction:
                    self._direction = DIRECTION_FORWARD
                self._leave_dedicated_preset()
                self.async_write_ha_state()
                return
