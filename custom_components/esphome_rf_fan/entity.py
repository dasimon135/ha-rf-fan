"""Base entity for RF Fan."""

from __future__ import annotations

import asyncio
import logging
from asyncio import CancelledError, sleep
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .actions import (
    caps_from_data,
    color_temp_options,
    color_temp_steps,
    light_level_steps,
    transmit_repeat_count,
    walk_steps,
)
from .const import (
    COLOR_CONTROL_RELATIVE,
    CONF_CODES,
    CONF_ESPHOME_DEVICE,
    CONF_FAN_NAME,
    CONF_GATEWAY_SERVICE,
    CONF_REPEAT_COUNT,
    DEFAULT_REPEAT_COUNT,
    DOMAIN,
    ECHO_SUPPRESS_SEC,
    RECEIVE_DEBOUNCE_SEC,
    STEP_GAP_SEC,
    STEP_UP,
)
from .data import RfFanConfigEntry, RfFanRuntimeData
from .raw_code import raw_duration

_LOGGER = logging.getLogger(__name__)


class RfFanBaseEntity(Entity):
    """Base entity for the RF fan."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_assumed_state = True

    def __init__(self, hass: HomeAssistant, config_entry: RfFanConfigEntry) -> None:
        """Initialize the base entity."""
        self.hass = hass
        self._config_entry = config_entry
        self._esphome_device: str = config_entry.data[CONF_ESPHOME_DEVICE]
        # Raw service prefix stored at flow time (v2 entries); tolerant fallback
        # derivation for entries that have not been migrated yet.
        self._gateway_service: str = config_entry.data.get(
            CONF_GATEWAY_SERVICE, self._esphome_device.replace("-", "_")
        )
        self._fan_name: str = config_entry.data[CONF_FAN_NAME]
        self._codes: dict[str, str] = config_entry.data[CONF_CODES]
        # How many positions the stepped controls model on THIS fan. Declared in the
        # config flow because no part of it can be discovered: the hardware never
        # reports a level, so the count is a fact about the remote, not about us.
        self._color_temp_steps: int = color_temp_steps(dict(config_entry.data))
        self._light_level_steps: int = light_level_steps(dict(config_entry.data))
        self._color_temp_options: list[str] = color_temp_options(self._color_temp_steps)
        # Whether the colour ends join up is a property of the REMOTE, not of the
        # value, so every entity that moves the position needs to know the shape.
        self._color_control: str = caps_from_data(dict(config_entry.data))[
            "color_control"
        ]

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            name=self._fan_name,
            manufacturer="Generic RF",
            model="RF Fan",
        )

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Let Home Assistant change the entity_id in place (2026.11+).

        Nothing here is keyed on the entity_id: the dispatcher signals carry the
        config entry id and the RF listener is on the bus, so there is nothing to
        re-key. Home Assistant only treats a class as covered when that class
        itself defines this method, so each one with its own `async_added_to_hass`
        overrides it and lands here. Before 2026.11 the base class has no such
        method and the call is never made.
        """
        parent = getattr(super(), "async_entity_id_changed", None)
        if parent is not None:
            parent(old_entity_id)

    def _repeat_count(self) -> int:
        """Return the RF repeat count."""
        return int(
            self._config_entry.options.get(
                CONF_REPEAT_COUNT,
                self._config_entry.data.get(
                    CONF_REPEAT_COUNT, DEFAULT_REPEAT_COUNT
                ),
            )
        )

    async def _async_transmit_action(self, action: str, *, optional: bool = False) -> bool:
        """Transmit an RF action via ESPHome.

        An action with no learned code raises HomeAssistantError, so the press is
        answered in the UI and names the way back (Reconfigure -> Relearn RF codes).
        Learning lets a key be skipped and the entry keeps every declared control,
        so this is reachable from any of them (#87).

        `optional=True` is for the two keys a remote may lack because another key
        does the same job (`fan_on`, `fan_off_reverse`): the call then returns False
        and the caller falls back. Hard failures -- the gateway service is not
        registered, or the service call itself fails -- always raise.
        """
        code = self._codes.get(action)
        if not code:
            if optional:
                _LOGGER.debug("No code for optional action %s; falling back", action)
                return False
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="action_not_learned",
                translation_placeholders={"action": action, "fan_name": self._fan_name},
            )

        service_name = f"{self._gateway_service}_transmit_rf_fan"
        if not self.hass.services.has_service("esphome", service_name):
            _LOGGER.warning(
                "ESPHome gateway service esphome.%s is not available; cannot send %s",
                service_name,
                action,
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._gateway_issue_id(),
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="gateway_service_missing",
                translation_placeholders={
                    "fan_name": self._fan_name,
                    "device": self._esphome_device,
                    "service": f"esphome.{service_name}",
                },
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="gateway_service_missing",
                translation_placeholders={
                    "device": self._esphome_device,
                    "service": f"esphome.{service_name}",
                },
            )

        # The service is back: clear the repair issue if one was raised.
        ir.async_delete_issue(self.hass, DOMAIN, self._gateway_issue_id())

        # Toggle actions keep repeat_count but rounded down to an odd value, so the
        # fan ends up flipped exactly once whether or not it debounces the burst;
        # absolute actions use the configured count as-is (see const.TOGGLE_ACTIONS).
        repeat_count = transmit_repeat_count(action, self._repeat_count())
        # Arm the anti-echo window BEFORE the call: the gateway can sniff and report
        # our own frame while we are still awaiting the service call.
        self._note_transmission(code)
        try:
            await self.hass.services.async_call(
                "esphome",
                service_name,
                {
                    "action": action,
                    "code": code,
                    "repeat_count": repeat_count,
                },
                blocking=True,
            )
        except Exception as err:
            _LOGGER.warning("RF send error (%s): %s", action, err)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="transmit_failed",
                translation_placeholders={
                    "action": action,
                    "device": self._esphome_device,
                    "error": str(err),
                },
            ) from err

        # Re-arm from the moment the call actually returned.
        self._note_transmission(code)
        return True

    def _gateway_issue_id(self) -> str:
        """Repair-issue id for a missing gateway service, specific to the entry."""
        return f"gateway_service_missing_{self._config_entry.entry_id}"

    def _note_transmission(self, code: str) -> None:
        """Open the anti-echo window for a code we just put on the air."""
        now = self.hass.loop.time()
        echoes = self._runtime.echo_codes
        # Drop stale entries so the map cannot grow unbounded over time.
        for stale in [known for known, until in echoes.items() if until <= now]:
            del echoes[stale]
        echoes[code] = now + ECHO_SUPPRESS_SEC

    def _received_code(self, event_data: dict[str, Any]) -> str | None:
        """The code a frame carries, as it was learned whenever it can be recognised.

        Raw timings move by a few microseconds on every press, so a raw frame is
        never equal to the learned string. Swapping it for the learned code here
        lets the echo window, the de-bounce and the action lookup keep comparing
        strings. Anything else comes back unchanged.
        """
        code = event_data.get("code")
        if not isinstance(code, str) or not code:
            return None
        return self._runtime.raw_matcher.match(code) or code

    def _is_echo(self, event_data: dict[str, Any]) -> bool:
        """True if the received frame is our own transmission coming back.

        Matching is per code, so a genuine press of a different remote button just
        after a Home Assistant command is not discarded. The window is not consumed
        on the first match: `repeat_count` > 1 produces several echoes, and every
        platform of the entry listens to the same bus event.
        """
        now = self.hass.loop.time()
        code = self._received_code(event_data)
        if code is not None:
            return self._runtime.echo_codes.get(code, 0.0) > now
        # No code reported by the gateway: nothing to match on, so fall back to a
        # blanket window over all reception.
        return any(until > now for until in self._runtime.echo_codes.values())

    def _is_repeat(self, event: Any) -> bool:
        """True if this frame is another copy of the press that produced the last one.

        A remote does not send one frame per press: it sends the same frame four to
        six times so that at least one arrives, and the gateway reports every one of
        them. Counting them all turns one press of a toggle key into a flicker and
        one press of a step key into six steps — issue #24, where the colour select
        walked Warm → Cold → Neutral → Warm → Cold → Neutral from a single press.

        The window slides: every frame of a burst pushes it forward, so a burst of
        any length collapses to its first frame while a deliberate second press,
        which takes a human far longer than RECEIVE_DEBOUNCE_SEC, lands outside it.

        Called after `_is_echo`, and only for frames that survive it: a repeat of our
        own transmission is already discarded, and there is no burst to track in it.

        The verdict is computed once per frame and reused, because every platform of
        the entry listens to the same bus event. Recomputing it per listener would
        let the first entity slide the window and leave all the others concluding
        the frame was a repeat — the same "one event, many listeners" constraint that
        `_is_echo` handles by never consuming its window.
        """
        runtime = self._runtime
        judged = runtime.receive_verdict
        if judged is not None and judged[0] is event:
            return judged[1]

        code = self._received_code(event.data)
        if code is not None:
            now = self.hass.loop.time()
            # A raw frame is reported once it is over, and a held key fills the
            # receiver's buffer with one frame of about 300 ms after another. What
            # separates two presses is the silence before this one started.
            started = now - raw_duration(event.data["code"])
            seen = runtime.receive_seen
            # Pruning with the same threshold the test uses means "still in the map"
            # and "seen within the window" are the same statement, and keeps the map
            # from growing over the life of the entry.
            for stale in [
                known for known, at in seen.items() if started - at > RECEIVE_DEBOUNCE_SEC
            ]:
                del seen[stale]
            repeat = code in seen
            seen[code] = now
        else:
            # No code reported by the gateway: there is nothing to key a burst on,
            # and swallowing a frame we cannot identify would lose real presses.
            repeat = False

        runtime.receive_verdict = (event, repeat)
        return repeat

    async def _async_walk(
        self,
        axis: str,
        *,
        up_action: str,
        down_action: str | None,
        target: int,
        size: int,
        wrap: bool,
        get_position: Callable[[], int | None],
        set_position: Callable[[int], None],
    ) -> int | None:
        """Step a dead-reckoned position to `target`, one key press at a time.

        The transport half of the walk; the arithmetic lives in
        `actions.walk_steps`. Steps are separated by STEP_GAP_SEC so a debouncing
        receiver counts them individually, and each keeps the full `repeat_count`:
        a step is absolute (one notch in a known direction), not a flip.

        `down_action` is None for a remote whose colour key only cycles forward. There
        is then only one direction available, so the walk always goes up and `wrap`
        must be True — the position comes back round.

        Restart semantics: a walk already running on the same `axis` is cancelled
        first, and this one starts from where that one actually stopped. `set_position`
        is called after every frame that goes on the air, never once at the end, so
        the position a cancellation leaves behind is the truth about the hardware
        rather than an intention. Returns the position actually reached.
        """
        running = self._runtime.walks.pop(axis, None)
        if running is not None and not running.done():
            running.cancel()

        # Registered BEFORE the old walk has finished unwinding, and the old walk is
        # awaited inside the new one. Awaiting it here, with the axis empty, let a
        # third call in that gap start a walk beside this one. A background task of
        # the entry, so an unload or a reload stops it instead of leaving it pressing
        # keys against runtime data nothing reads any more.
        task = self._config_entry.async_create_background_task(
            self.hass,
            self._async_walk_body(
                after=running,
                up_action=up_action,
                down_action=down_action,
                target=target,
                size=size,
                wrap=wrap,
                get_position=get_position,
                set_position=set_position,
            ),
            f"rf_fan walk {axis}",
        )
        self._runtime.walks[axis] = task
        try:
            await task
        except CancelledError:
            # The walk was cancelled from outside: superseded, the light switched
            # off, or the entry unloaded. Expected, not an error. Only a cancellation
            # of THIS call, the service call awaiting the walk, propagates.
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
        finally:
            if self._runtime.walks.get(axis) is task:
                del self._runtime.walks[axis]
        return get_position()

    def _cancel_walks(self) -> None:
        """Stop every walk in flight, on both axes, without raising in their callers.

        For a lamp that has just gone off: nothing reaches it any more, so a further
        step would be pressed for nothing and counted as if it had landed. The service
        call awaiting each walk treats this as an outside cancellation and returns.
        """
        walks = self._runtime.walks
        for axis in list(walks):
            walks.pop(axis).cancel()

    async def _async_walk_body(
        self,
        *,
        after: asyncio.Task[None] | None = None,
        up_action: str,
        down_action: str | None,
        target: int,
        size: int,
        wrap: bool,
        get_position: Callable[[], int | None],
        set_position: Callable[[int], None],
    ) -> None:
        """Emit the individual steps of a walk (see `_async_walk`)."""
        if after is not None:
            # Plan from where the superseded walk actually stopped. `wait` does not
            # raise for a cancelled task, and it lets OUR cancellation through.
            await asyncio.wait([after])
        position = get_position()
        if down_action is None:
            # Forward-only cycling key: the shortest path may point backwards, but
            # there is nothing to press to go that way.
            direction, steps = STEP_UP, (target - (position or 0)) % size
        else:
            direction, steps = walk_steps(position, target, size, wrap=wrap)

        action = up_action if direction == STEP_UP else down_action
        delta = 1 if direction == STEP_UP else -1
        for index in range(steps):
            if not await self._async_transmit_action(action):
                # Nothing went on the air: the hardware has not moved, so the
                # assumed position may not either. (An unlearned code raises
                # instead, out of the walk and into the call awaiting it.)
                return
            current = get_position()
            moved = (0 if current is None else current) + delta
            set_position(moved % size if wrap else max(0, min(size - 1, moved)))
            if index < steps - 1:
                await sleep(STEP_GAP_SEC)

    @property
    def _runtime(self) -> RfFanRuntimeData:
        """Typed runtime data for the entry (set in __init__.py async_setup_entry)."""
        return self._config_entry.runtime_data

    def _kelvin_signal(self) -> str:
        """Dispatcher signal name for the color position, specific to the entry."""
        return f"{DOMAIN}_{self._config_entry.entry_id}_kelvin"

    def _timer_signal(self) -> str:
        """Dispatcher signal name for the sleep timer, specific to the entry."""
        return f"{DOMAIN}_{self._config_entry.entry_id}_timer"

    def _timer_elapsed_signal(self) -> str:
        """Dispatcher signal sent when the assumed sleep timer runs out."""
        return f"{DOMAIN}_{self._config_entry.entry_id}_timer_elapsed"

    def _level_signal(self) -> str:
        """Dispatcher signal name for the brightness position, specific to the entry."""
        return f"{DOMAIN}_{self._config_entry.entry_id}_level"

    def _light_state_signal(self) -> str:
        """Dispatcher signal name for the assumed light state, specific to the entry.

        Two entities hold one belief -- the light entity, which moves it by pressing
        keys, and the declaration select, which moves it by being told. Whichever
        changes it announces it here so the other follows.
        """
        return f"{DOMAIN}_{self._config_entry.entry_id}_light_state"

    def _advance_kelvin_position(self, delta: int = 1) -> int:
        """Move the color position by `delta` steps and return it.

        Whether the ends join up is a property of the remote, not of the value.

        - `cycle`: one key, and coming round is the only move it has. Wrapping is
          not a convenience here, it is what the hardware does.
        - `relative`: two keys that stop at the ends, exactly like the brightness
          pair. @elmr91 pressed "warmer" on the top position: the lamp did not
          move, and the assumed position rolled back to the first one (#18). A
          wrap there does not shorten a walk, it desynchronises one — the same
          class of damage as counting a repeated frame twice.
        """
        runtime = self._runtime
        moved = runtime.kelvin_position + delta
        if self._color_control == COLOR_CONTROL_RELATIVE:
            runtime.kelvin_position = max(0, min(self._color_temp_steps - 1, moved))
        else:
            runtime.kelvin_position = moved % self._color_temp_steps
        return runtime.kelvin_position

    def _is_own_event(self, event_data: dict[str, Any]) -> bool:
        """Check that the RF event comes from the configured gateway."""
        device = event_data.get("device")
        if not isinstance(device, str) or not device:
            return True
        # Normalize the ESPHome dash/underscore ambiguity on both sides.
        return device.replace("-", "_") == self._gateway_service

    def _received_action(self, event: Any) -> str | None:
        """The remote press a bus event stands for, or None when it is not one.

        The order is the point. Origin first: a neighbouring gateway running the
        same YAML reports the same code string for the same press, and letting its
        copy into the de-bounce made ours arrive as a "repeat" and vanish. Then the
        echo before the de-bounce: our own transmission coming back is not a press
        at all, so it must never be recorded as the start of a burst.
        """
        if not self._is_own_event(event.data):
            return None
        if self._is_echo(event.data) or self._is_repeat(event):
            return None
        return self._event_action(event.data)

    def _event_action(self, event_data: dict[str, Any]) -> str | None:
        """Extract the received RF action from the ESPHome event."""
        if not self._is_own_event(event_data):
            return None

        action = event_data.get("action")
        if isinstance(action, str) and action and action != "sniff":
            return action

        code = self._received_code(event_data)
        if code is None:
            return None

        for mapped_action, mapped_code in self._codes.items():
            if mapped_code == code:
                return mapped_action

        # Nothing matched. Record it so the diagnostics can show it, and log it
        # once: every platform of the entry listens to the same bus event, so
        # guarding on the stored value keeps this to one line per new code.
        runtime = self._runtime
        if runtime.last_unmatched_code != code:
            runtime.last_unmatched_code = code
            _LOGGER.debug(
                "Received RF code %s matches no learned action for %s. Learned "
                "codes: %s. A code learned through a different gateway "
                "configuration will not match — relearn it",
                code,
                self._fan_name,
                sorted(self._codes.values()),
            )
        return None
