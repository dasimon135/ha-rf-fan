"""Config flow for the RF Fan integration."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
)
from homeassistant.util import slugify

from .actions import (
    caps_from_data,
    classify_reconfigure_actions,
    color_temp_steps,
    extra_button_count,
    extra_names,
    light_level_steps,
    natural_level_count,
    pick_best_code,
    split_actions,
    validate_codes,
)
from .const import (
    COLOR_CONTROL_OPTIONS,
    CONF_CODES,
    CONF_COLOR_CONTROL,
    CONF_COLOR_TEMP_STEPS,
    CONF_DIRECTION_CONTROL,
    CONF_DISABLE_CARD,
    CONF_ESPHOME_DEVICE,
    CONF_EXTRA_COUNT,
    CONF_EXTRA_NAMES,
    CONF_FAN_NAME,
    CONF_GATEWAY_SERVICE,
    CONF_HAS_FAN_ON,
    CONF_HAS_LIGHT,
    CONF_HAS_SOUND,
    CONF_HAS_TIMER_OFF,
    CONF_LEGACY_ENTRY_ID,
    CONF_LIGHT_CONTROL,
    CONF_LIGHT_LEVEL,
    CONF_LIGHT_LEVEL_STEPS,
    CONF_NATURAL_CONTROL,
    CONF_NATURAL_LEVELS,
    CONF_REPEAT_COUNT,
    CONF_SPEED_COUNT,
    CONF_TIMER_HOURS,
    DEFAULT_COLOR_TEMP_STEPS,
    DEFAULT_LIGHT_LEVEL_STEPS,
    DEFAULT_REPEAT_COUNT,
    DEFAULT_SPEED_COUNT,
    DIRECTION_CONTROL_OPTIONS,
    DOMAIN,
    EVENT_RF_FAN_RECEIVED,
    LEGACY_DOMAIN,
    LIGHT_CONTROL_NONE,
    LIGHT_CONTROL_OPTIONS,
    LIGHT_CONTROL_TOGGLE,
    LIGHT_LEVEL_OPTIONS,
    MAX_EXTRA_COUNT,
    MAX_NATURAL_LEVELS,
    MAX_SPEED_COUNT,
    MAX_STEP_COUNT,
    MIN_NATURAL_LEVELS,
    MIN_SPEED_COUNT,
    MIN_STEP_COUNT,
    NATURAL_CONTROL_DEDICATED,
    NATURAL_CONTROL_OPTIONS,
    TIMER_HOURS,
    extra_action,
)
from .declaration import (
    REASON_BAD_VALUE,
    DeclarationError,
    dump_declaration,
    parse_declaration,
)
from .legacy import async_legacy_installed, legacy_entries, legacy_running
from .raw_code import same_code

LEARN_TIMEOUT_SEC = 30
# After the first frame, keep listening briefly so a held button's repeats can be
# collected and the noise-resistant modal frame chosen.
LEARN_COLLECT_SEC = 1.2

# The pasted document's field, on the add and replace steps (#58).
CONF_DECLARATION = "declaration"
REASON_UNKNOWN_ACTION = "declaration_unknown_action"
REASON_DUPLICATE_CODE = "declaration_duplicate_code"


class RfFanConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow to add a generic RF fan."""

    VERSION = 6
    # 6.2: entries created before 1.5.0 get the unique id every later one has.
    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> RfFanOptionsFlow:
        """Return the options flow."""
        return RfFanOptionsFlow()

    def __init__(self) -> None:
        """Initialize the flow."""
        self._esphome_device: str = ""
        self._gateway_service: str = ""
        self._fan_name: str = ""
        self._speed_count: int = DEFAULT_SPEED_COUNT
        self._light_control: str = LIGHT_CONTROL_TOGGLE
        self._has_fan_on: bool = False
        self._has_light: bool = True
        self._caps: dict[str, object] = {}
        self._extra_count: int = 0
        # How many natural-airflow levels the remote has keys for, 0 for the
        # single-level shape. Kept beside `_extra_count` rather than in `_steps`,
        # and the distinction is exactly the one `_steps` documents below: this
        # count DOES decide which codes get learned.
        self._natural_levels: int = 0
        self._extra_names: dict[str, str] = {}
        # How many positions the stepped controls model. Kept beside the
        # capabilities rather than inside them: `caps_from_data` feeds
        # `split_actions`, which decides which codes to learn, and neither count
        # changes that — an eight-step lamp is learned with the same two keys as
        # a ten-step one.
        self._steps: dict[str, int] = {}
        self._learn_codes: dict[str, str] = {}
        self._learn_action_index: int = 0
        self._learn_task: asyncio.Task[str | None] | None = None
        # Error key for the recovery form ("learn_timeout" / "duplicate_code"),
        # None while the capture loop is running normally.
        self._learn_error: str | None = None
        self._reconfigure: bool = False
        self._existing_codes: dict[str, str] = {}
        self._pending_actions: list[str] | None = None
        self._repeat_count: int = DEFAULT_REPEAT_COUNT
        # The last pasted declaration, so a refused one comes back as it was.
        self._declaration_text: str = ""

    _SERVICE_SUFFIX = "_transmit_rf_fan"

    @staticmethod
    def unique_id_for(esphome_device: str, fan_name: str) -> str:
        """Stable id for a fan: gateway + name.

        slugify normalizes the dash/underscore ambiguity of ESPHome device names,
        so the same fan resolves to the same id however the gateway was typed.
        """
        return f"{slugify(esphome_device)}_{slugify(fan_name)}"

    def _gateway_service_prefixes(self) -> list[str]:
        """Raw esphome service prefixes exposing a transmit_rf_fan service."""
        esphome_services = self.hass.services.async_services().get("esphome", {})
        return sorted(
            service_name[: -len(self._SERVICE_SUFFIX)]
            for service_name in esphome_services
            if service_name.endswith(self._SERVICE_SUFFIX)
        )

    def _available_esphome_devices(self) -> list[str]:
        """List ESPHome devices exposing a transmit_rf_fan service (display names)."""
        return [prefix.replace("_", "-") for prefix in self._gateway_service_prefixes()]

    def _resolve_gateway_service(self, display_name: str) -> str:
        """Resolve a display name back to the RAW esphome service prefix.

        The raw prefix is read from the live service registry (no lossy
        dash/underscore guess). Falls back to a best-effort derivation when the
        name was typed manually while the gateway is offline.
        """
        normalized = display_name.replace("_", "-")
        for prefix in self._gateway_service_prefixes():
            if prefix.replace("_", "-") == normalized:
                return prefix
        return display_name.replace("-", "_")

    def _base_schema(self, *, include_device: bool) -> vol.Schema:
        """Build the step 1 schema, reusable for reconfiguration."""
        fields: dict[Any, Any] = {}
        if include_device:
            available = self._available_esphome_devices()
            if available:
                # The gateway already picked, when the form comes back with an error.
                chosen = (
                    self._esphome_device
                    if self._esphome_device in available
                    else available[0]
                )
                fields[vol.Required(CONF_ESPHOME_DEVICE, default=chosen)] = (
                    SelectSelector(SelectSelectorConfig(options=available))
                )
            else:
                # No gateway online: the name can still be typed by hand.
                fields[vol.Optional(CONF_ESPHOME_DEVICE, default=self._esphome_device)] = (
                    str
                )
        fields[vol.Required(CONF_FAN_NAME, default=self._fan_name)] = str
        # A dropdown rather than a free number: the count decides how many codes have
        # to be learned, so an accidental 40 is an expensive typo. The old cap of 6
        # had no technical reason behind it and is gone (9-speed remotes exist).
        fields[vol.Required(CONF_SPEED_COUNT, default=self._speed_count)] = vol.In(
            list(range(MIN_SPEED_COUNT, MAX_SPEED_COUNT + 1))
        )
        fields[vol.Required(CONF_LIGHT_CONTROL, default=self._light_control)] = SelectSelector(
            SelectSelectorConfig(options=LIGHT_CONTROL_OPTIONS, translation_key="light_control")
        )
        fields[vol.Required(CONF_HAS_FAN_ON, default=self._has_fan_on)] = bool
        # Selectors, not checkboxes: each of these capabilities exists in more than
        # one remote shape, and the shape decides which codes get learned.
        # Each stepped capability is followed by the number of positions it models.
        # Asked for unconditionally rather than only when the capability is enabled:
        # this is a single form, so a count that appeared and disappeared with the
        # selector above it would need a second step to be filled in at all.
        # The menus those counts choose from. Airflow levels get their own, because
        # zero is a real answer there -- it is the single-level remote this
        # integration started with -- while a stepped control with no positions at
        # all is not a thing anyone owns.
        step_choices = list(range(MIN_STEP_COUNT, MAX_STEP_COUNT + 1))
        level_choices = [0, *range(MIN_NATURAL_LEVELS, MAX_NATURAL_LEVELS + 1)]
        for capability, options, count_key, count_default, count_choices in (
            (CONF_DIRECTION_CONTROL, DIRECTION_CONTROL_OPTIONS, None, 0, ()),
            (
                CONF_NATURAL_CONTROL,
                NATURAL_CONTROL_OPTIONS,
                CONF_NATURAL_LEVELS,
                self._natural_levels,
                level_choices,
            ),
            (
                CONF_COLOR_CONTROL,
                COLOR_CONTROL_OPTIONS,
                CONF_COLOR_TEMP_STEPS,
                self._steps.get(CONF_COLOR_TEMP_STEPS, DEFAULT_COLOR_TEMP_STEPS),
                step_choices,
            ),
            (
                CONF_LIGHT_LEVEL,
                LIGHT_LEVEL_OPTIONS,
                CONF_LIGHT_LEVEL_STEPS,
                self._steps.get(CONF_LIGHT_LEVEL_STEPS, DEFAULT_LIGHT_LEVEL_STEPS),
                step_choices,
            ),
        ):
            fields[
                vol.Required(capability, default=self._caps.get(capability, options[0]))
            ] = SelectSelector(
                SelectSelectorConfig(options=options, translation_key=capability)
            )
            if count_key is not None:
                fields[vol.Required(count_key, default=count_default)] = vol.In(
                    list(count_choices)
                )
        # Sleep timers: a multi-select, not a boolean. Demanding all four durations
        # is what stopped a remote with off/2/4/8 declaring timers at all (#59), and
        # which durations a remote has is not derivable from anything else.
        # `vol.Optional`, because "no timers" is simply the empty selection.
        fields[
            vol.Optional(
                CONF_TIMER_HOURS,
                default=[str(hours) for hours in self._caps.get(CONF_TIMER_HOURS, ())],
            )
        ] = SelectSelector(
            SelectSelectorConfig(
                options=[str(hours) for hours in TIMER_HOURS],
                multiple=True,
                translation_key="timer_hours",
            )
        )
        for capability in (
            CONF_HAS_TIMER_OFF,
            CONF_HAS_SOUND,
        ):
            fields[vol.Required(capability, default=bool(self._caps.get(capability, False)))] = bool
        # Free-form keys: a count here, the names on the step that follows. A
        # dropdown for the same reason as the speed count -- every one of these is a
        # button somebody has to teach, so an accidental 40 is an expensive typo.
        fields[vol.Required(CONF_EXTRA_COUNT, default=self._extra_count)] = vol.In(
            list(range(0, MAX_EXTRA_COUNT + 1))
        )
        return vol.Schema(fields)

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Bring one entry over from the old `rf_fan` domain (see legacy.py).

        The new entry carries the old one's id; its setup adopts the registry rows
        and then removes the old entry.
        """
        from . import async_migrate_entry

        old = self.hass.config_entries.async_get_entry(import_data[CONF_LEGACY_ENTRY_ID])
        if old is None or old.domain != LEGACY_DOMAIN:
            return self.async_abort(reason="legacy_gone")
        if legacy_running(old):
            return self.async_abort(reason="restart_to_finish")
        # The old entry may be several schema versions behind, and the new one is
        # created at the current version: nothing would ever migrate its data.
        if not await async_migrate_entry(self.hass, old):
            return self.async_abort(reason="legacy_too_new")
        await self.async_set_unique_id(self._legacy_unique_id(old))
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=old.title,
            data={**old.data, CONF_LEGACY_ENTRY_ID: old.entry_id},
            options=dict(old.options),
        )

    def _legacy_unique_id(self, old: ConfigEntry) -> str:
        """The unique id an old entry keeps; computed for one that never got any."""
        return old.unique_id or self.unique_id_for(
            old.data[CONF_ESPHOME_DEVICE], old.data.get(CONF_FAN_NAME, old.title)
        )

    async def async_step_legacy_installed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The previous version is still installed and running: the user removes it.

        Never deleted from here: custom_components/rf_fan is also clevrdavid/rf_fan's
        folder, and nothing outside this integration's own is ours to remove. The
        step holds until the folder is gone; the import waits for the restart.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            if not await async_legacy_installed(self.hass):
                # Gone from disk, still loaded: only a restart stops the old code.
                return self.async_abort(reason="restart_to_finish")
            errors["base"] = "legacy_still_installed"
        return self.async_show_form(
            step_id="legacy_installed",
            errors=errors,
            description_placeholders={
                "count": str(len(legacy_entries(self.hass))),
                "path": f"custom_components/{LEGACY_DOMAIN}",
            },
        )

    async def async_step_import_legacy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer to bring the previous version's fans over."""
        pending = legacy_entries(self.hass)
        if user_input is None:
            return self.async_show_form(
                step_id="import_legacy",
                description_placeholders={"fans": ", ".join(e.title for e in pending)},
            )
        if not pending:
            return self.async_abort(reason="legacy_gone")
        # This flow carries the first; the rest get flows of their own. The first one
        # coming over sets the integration up, and async_setup then starts a flow for
        # every fan not yet claimed -- this one included. Its unique id is taken
        # BEFORE anything starts, so that duplicate is the flow that aborts, not this
        # one (it did, as already_in_progress, while the id was taken last).
        await self.async_set_unique_id(self._legacy_unique_id(pending[0]))
        self._abort_if_unique_id_configured()
        for old in pending[1:]:
            self.hass.async_create_task(
                self.hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": SOURCE_IMPORT},
                    data={CONF_LEGACY_ENTRY_ID: old.entry_id},
                )
            )
        return await self.async_step_import({CONF_LEGACY_ENTRY_ID: pending[0].entry_id})

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: declare the fan by hand, or paste a declaration (#58)."""
        if legacy_entries(self.hass):
            if await async_legacy_installed(self.hass):
                return await self.async_step_legacy_installed()
            if any(legacy_running(old) for old in legacy_entries(self.hass)):
                return self.async_abort(reason="restart_to_finish")
            return await self.async_step_import_legacy()
        return self.async_show_menu(
            step_id="user", menu_options=["declare", "paste_declaration"]
        )

    async def async_step_declare(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """General fan information, by hand."""
        errors: dict[str, str] = {}
        available_devices = self._available_esphome_devices()

        if user_input is not None:
            # Read first, whatever is wrong: the form comes back as it was filled in,
            # and every refusal below is one complaint, not a reset.
            selected_device = user_input.get(CONF_ESPHOME_DEVICE, "").strip()
            if not selected_device and len(available_devices) == 1:
                selected_device = available_devices[0]
            self._esphome_device = selected_device
            self._fan_name = user_input[CONF_FAN_NAME].strip()
            error = self._read_declaration(user_input)
            unique_id = self.unique_id_for(selected_device, self._fan_name)

            if not selected_device:
                if len(available_devices) > 1:
                    errors[CONF_ESPHOME_DEVICE] = "required_esphome_device"
                else:
                    errors[CONF_ESPHOME_DEVICE] = "unknown_esphome_device"
            elif available_devices and selected_device not in available_devices:
                errors[CONF_ESPHOME_DEVICE] = "unknown_esphome_device"
            elif unique_id in self._async_current_ids(include_ignore=False):
                # The same answer reconfiguring gives: aborting threw the whole form
                # away over one field.
                errors[CONF_FAN_NAME] = "name_already_used"
            elif error is not None:
                errors[CONF_NATURAL_LEVELS] = error
            else:
                self._gateway_service = self._resolve_gateway_service(selected_device)
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                if self._extra_count:
                    return await self.async_step_extra_names()
                self._extra_names = {}
                return await self.async_step_method()

        return self.async_show_form(
            step_id="declare",
            data_schema=self._base_schema(include_device=True),
            description_placeholders={
                "detected": ", ".join(available_devices) if available_devices else "none",
            },
            errors=errors,
        )

    async def async_step_paste_declaration(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A new fan from a pasted declaration: the gateway and a name, then the file.

        The name typed here wins over the file's, which is only a suggestion: a
        shared file names the sharer's fan.
        """
        errors: dict[str, str] = {}
        placeholders = {"key": ""}
        available_devices = self._available_esphome_devices()

        if user_input is not None:
            selected_device = user_input.get(CONF_ESPHOME_DEVICE, "").strip()
            if not selected_device and len(available_devices) == 1:
                selected_device = available_devices[0]
            self._esphome_device = selected_device
            self._declaration_text = str(user_input.get(CONF_DECLARATION, ""))
            typed_name = str(user_input.get(CONF_FAN_NAME, "")).strip()

            if not selected_device:
                errors[CONF_ESPHOME_DEVICE] = (
                    "required_esphome_device"
                    if len(available_devices) > 1
                    else "unknown_esphome_device"
                )
            elif available_devices and selected_device not in available_devices:
                errors[CONF_ESPHOME_DEVICE] = "unknown_esphome_device"
            else:
                try:
                    codes = self._apply_declaration(
                        self._declaration_text, name=typed_name or None
                    )
                except DeclarationError as err:
                    errors[CONF_DECLARATION] = err.reason
                    placeholders["key"] = err.key
                else:
                    unique_id = self.unique_id_for(selected_device, self._fan_name)
                    if not self._fan_name:
                        errors[CONF_FAN_NAME] = "required"
                    elif unique_id in self._async_current_ids(include_ignore=False):
                        errors[CONF_FAN_NAME] = "name_already_used"
                    else:
                        self._gateway_service = self._resolve_gateway_service(
                            selected_device
                        )
                        await self.async_set_unique_id(unique_id)
                        self._abort_if_unique_id_configured()
                        return await self._async_continue_with_codes(codes)
            self._fan_name = typed_name

        fields: dict[Any, Any] = {}
        for key, value in self._base_schema(include_device=True).schema.items():
            if str(key) == CONF_ESPHOME_DEVICE:
                fields[key] = value
        fields[vol.Optional(CONF_FAN_NAME, default=self._fan_name)] = str
        fields[self._declaration_field()] = TextSelector(TextSelectorConfig(multiline=True))
        return self.async_show_form(
            step_id="paste_declaration",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _declaration_field(self) -> vol.Required:
        """The text field, holding the last paste so a refusal does not empty it."""
        return vol.Required(CONF_DECLARATION, default=self._declaration_text)

    def _reset_declaration(self) -> None:
        """Back to a new fan's answers, so a file replaces rather than merges.

        The form's defaults are read from these attributes; reconfiguring has
        loaded the entry's into them, and a key the file leaves out must take the
        value a new fan gets, not the one being replaced.
        """
        self._speed_count = DEFAULT_SPEED_COUNT
        self._light_control = LIGHT_CONTROL_TOGGLE
        self._has_fan_on = False
        self._has_light = True
        self._caps = {}
        self._steps = {}
        self._natural_levels = 0
        self._extra_count = 0
        self._extra_names = {}

    def _apply_declaration(self, text: str, *, name: str | None) -> dict[str, str]:
        """Take a pasted declaration into the flow; return its codes.

        Raises DeclarationError, naming the key at fault, for anything the form
        itself would refuse: the values go through the declaration form's own
        schema and reader, so a file cannot declare a fan the form could not.
        Nothing is stored on the entry here; a refusal leaves it untouched.

        `name` is the name to use; None takes the file's.
        """
        declaration = parse_declaration(text)
        self._reset_declaration()
        fan_name = declaration.name if name is None else name
        try:
            values = self._base_schema(include_device=False)(
                {**declaration.form, CONF_FAN_NAME: fan_name}
            )
        except vol.Invalid as err:
            path = getattr(err, "path", None) or []
            raise DeclarationError(REASON_BAD_VALUE, str(path[0]) if path else "") from err
        error = self._read_declaration(values)
        if error is not None:
            raise DeclarationError(error)
        self._fan_name = fan_name

        if declaration.repeat_count is not None:
            if not 1 <= declaration.repeat_count <= 8:
                raise DeclarationError(REASON_BAD_VALUE, CONF_REPEAT_COUNT)
            self._repeat_count = declaration.repeat_count

        declared_keys = [extra_action(i) for i in range(1, self._extra_count + 1)]
        for action in declaration.extra_names:
            if action not in declared_keys:
                raise DeclarationError(REASON_UNKNOWN_ACTION, f"{CONF_EXTRA_NAMES}.{action}")
        self._extra_names = {
            action: declaration.extra_names.get(action, "") for action in declared_keys
        }

        required, optional = self._split_actions()
        offered = {*required, *optional}
        for action in declaration.codes:
            if action not in offered:
                raise DeclarationError(REASON_UNKNOWN_ACTION, f"{CONF_CODES}.{action}")
        for action, problem in validate_codes(declaration.codes, required, optional).items():
            if problem == "duplicate_code":
                raise DeclarationError(REASON_DUPLICATE_CODE, f"{CONF_CODES}.{action}")
        return dict(declaration.codes)

    async def _async_continue_with_codes(self, codes: dict[str, str]) -> ConfigFlowResult:
        """Finish with a declaration's codes, asking only for the required ones missing.

        The same mechanism reconfiguring uses: the missing actions become the pending
        subset, and the manual form or the learning loop works on those alone.
        """
        required, _optional = self._split_actions()
        missing = [action for action in required if not codes.get(action)]
        self._learn_codes = dict(codes)
        if not missing:
            return self._finish(dict(codes))
        self._pending_actions = missing
        self._learn_action_index = 0
        return await self.async_step_method()

    def _declaration_form(self) -> dict[str, Any]:
        """The declaration form's answers, as this flow holds them."""
        return {
            CONF_SPEED_COUNT: self._speed_count,
            CONF_LIGHT_CONTROL: self._light_control,
            CONF_HAS_FAN_ON: self._has_fan_on,
            **self._caps,
            CONF_NATURAL_LEVELS: self._natural_levels,
            **self._steps,
            CONF_EXTRA_COUNT: self._extra_count,
        }

    async def async_step_extra_names(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name the free-form keys, once their number is known.

        A separate step because the count decides how many fields there are, and a
        config-flow schema is built before it can read the answer to a field on its
        own form.

        A blank name is accepted and falls back to a generic one: the label is
        presentation, and no configuration should be blocked over one.
        """
        if user_input is not None:
            self._extra_names = {}
            for index in range(1, self._extra_count + 1):
                action = extra_action(index)
                label = str(user_input.get(action, "")).strip()
                # Blank stays blank: the button then takes its translated name. A
                # literal fallback stored here read "Extra key 2" in every language.
                self._extra_names[action] = label
            # Reconfiguring rejoins its own recap, which is where a kept code is
            # offered for re-learning and a forgotten one is dropped.
            if self._reconfigure:
                return await self.async_step_reconfigure_review()
            return await self.async_step_method()

        fields: dict[Any, Any] = {}
        for index in range(1, self._extra_count + 1):
            action = extra_action(index)
            fields[vol.Optional(action, default=self._extra_names.get(action, ""))] = str

        return self.async_show_form(
            step_id="extra_names", data_schema=vol.Schema(fields)
        )

    def _action_label(self, action: str) -> str:
        """An action key, with the name its owner gave it for a free-form key."""
        name = self._extra_names.get(action)
        return f"{action} ({name})" if name else action

    def _extra_names_summary(self) -> str:
        """"1 = Memory - 2 = Ionisation", for a step description.

        The learning screen labels each field from the translation keyed by its
        action name, and Home Assistant has no per-field placeholder to slip a
        user's label into. The mapping goes above the form instead.
        """
        return " - ".join(
            f"{index} = {self._extra_names[extra_action(index)]}"
            for index in range(1, self._extra_count + 1)
            if self._extra_names.get(extra_action(index))
        )

    async def async_step_method(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose between manual entry and learning."""
        if user_input is not None:
            if user_input["method"] == "learn":
                # A subset is pending when reconfiguring, or after a pasted
                # declaration: the codes already known are kept, not relearned.
                if self._pending_actions is None:
                    self._learn_codes = {}
                self._learn_task = None
                self._learn_error = None
                self._learn_action_index = 0
                return await self.async_step_learn()
            return await self.async_step_codes()

        return self.async_show_form(
            step_id="method",
            data_schema=vol.Schema(
                {
                    # A selector rather than vol.In: it is the only form that gets
                    # its labels translated (vol.In shows the raw keys).
                    vol.Required("method", default="manual"): SelectSelector(
                        SelectSelectorConfig(
                            options=["manual", "learn"], translation_key="learn_method"
                        )
                    )
                }
            ),
        )

    async def async_step_codes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual step: mapping of action -> RF code."""
        errors: dict[str, str] = {}
        actions = self._actions_to_process()

        if user_input is not None:
            codes = dict(self._learn_codes) if self._pending_actions is not None else {}
            codes.update(
                {
                    action: str(user_input.get(action, "")).strip()
                    for action in actions
                    if str(user_input.get(action, "")).strip()
                }
            )
            optional_actions = self._optional_actions()
            # Reconfiguring shows only the actions being (re)learned. The codes of
            # the ones kept out of sight are still spoken for.
            shown = {*actions, *optional_actions}
            errors = validate_codes(
                codes,
                actions,
                optional=optional_actions,
                taken=[code for action, code in codes.items() if action not in shown],
            )
            if not errors:
                return self._finish(codes)

        schema_fields: dict[Any, Any] = {}
        optional = set(self._optional_actions())
        for action in actions:
            if action in optional:
                schema_fields[vol.Optional(action)] = str
            else:
                schema_fields[vol.Required(action)] = str

        return self.async_show_form(
            step_id="codes",
            data_schema=vol.Schema(schema_fields),
            errors=errors,
            # The field labels come from translations and can only say "extra key
            # 3"; the owner named it one screen earlier, so the mapping goes here.
            description_placeholders={
                "extra_names": f"\n\n{summary}"
                if (summary := self._extra_names_summary())
                else ""
            },
        )

    def _read_declaration(self, user_input: dict[str, Any]) -> str | None:
        """Store every answer of the declaration form; return an error key or None.

        One reader for the three places that show this form. Spelled out at each
        of them, the branch that refuses a rename had forgotten the airflow levels
        and the extra-key count, so the form came back with both reset under an
        error about something else.

        The name and the gateway are not read here: they decide the entry's
        identity, and each caller validates them differently.
        """
        self._speed_count = int(user_input[CONF_SPEED_COUNT])
        self._light_control = user_input[CONF_LIGHT_CONTROL]
        self._has_fan_on = bool(user_input[CONF_HAS_FAN_ON])
        self._has_light = self._light_control != LIGHT_CONTROL_NONE
        self._caps = caps_from_data(user_input)
        self._steps = {
            CONF_COLOR_TEMP_STEPS: color_temp_steps(dict(user_input)),
            CONF_LIGHT_LEVEL_STEPS: light_level_steps(dict(user_input)),
        }
        self._extra_count = extra_button_count(dict(user_input))
        return self._read_natural_levels(user_input)

    def _read_natural_levels(self, user_input: dict[str, Any]) -> str | None:
        """Store the declared airflow-level count, or name why it cannot be stored.

        Levels only mean something on a `dedicated` remote: a level IS a value, and
        a key that merely flips carries none. Refused rather than quietly dropped --
        the form would otherwise accept a remote nobody can model and go on to learn
        the wrong keys for it, and which half of the answer was meant is not
        guessable from the form.
        """
        levels = natural_level_count(dict(user_input))
        if levels and self._caps.get(CONF_NATURAL_CONTROL) != NATURAL_CONTROL_DEDICATED:
            self._natural_levels = 0
            return "natural_levels_need_dedicated"
        self._natural_levels = levels
        return None

    def _split_actions(self) -> tuple[list[str], list[str]]:
        """The (required, optional) pair for the fan as currently declared."""
        return split_actions(
            self._speed_count,
            self._light_control,
            has_fan_on=self._has_fan_on,
            extra_count=self._extra_count,
            natural_levels=self._natural_levels,
            **self._caps,
        )

    def _optional_actions(self) -> list[str]:
        """Actions the flow offers but never demands.

        Today this is `fan_off_reverse` and nothing else. It is passed to
        `validate_codes` on every path, including the reconfigure subset, because a
        remote that has no such key must still be able to finish the form.
        """
        return self._split_actions()[1]

    def _all_actions(self) -> list[str]:
        """Every action the flow offers for the declared fan, in learning order.

        One place, deliberately. This used to be spelled out at each call site, and
        a capability added to one of them was simply missing from the other: the
        reconfigure recap never asked for a free-form key's code, so the key could
        be declared and never learned (#18, found by @elmr91 on 1.8.1b1). A second
        caller that forgets an argument is not a mistake anyone can see.

        Required first, then optional. Which of its members may be left blank is
        decided by `_optional_actions`, never by position -- the recap and the
        manual form both walk this same list.
        """
        required, optional = self._split_actions()
        return [*required, *optional]

    def _actions_to_process(self) -> list[str]:
        """List the actions to process, in order."""
        if self._pending_actions is not None:
            return self._pending_actions
        return self._all_actions()

    async def async_step_learn(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Progress screen: listen for the current action.

        This step returns ONLY ``SHOW_PROGRESS`` or ``SHOW_PROGRESS_DONE``:
        from a progress screen, HA does not allow any other transition. Storing
        the code and moving on to the next action happen in
        ``async_step_learn_resolve``, which carries a different ``step_id``. This
        change of ``step_id`` is essential: it is what triggers the
        ``data_entry_flow_progressed`` event that refreshes the frontend
        (see ``FlowManager._async_configure``). Looping on the same ``step_id``
        (``show_progress`` → ``show_progress_done(next_step_id="learn")``) does
        not change the ``step_id`` → no refresh → the spinner stays frozen
        even though the backend has already moved on.
        """
        actions = self._actions_to_process()

        # Listening is done: move on to resolution (changes step_id).
        if self._learn_task is not None and self._learn_task.done():
            return self.async_show_progress_done(next_step_id="learn_resolve")

        # Start listening if needed, then show progress.
        if self._learn_task is None:
            self._learn_task = self.hass.async_create_task(
                self._async_wait_for_rf_signal()
            )
        return self.async_show_progress(
            step_id="learn",
            progress_action="listen_rf_signal",
            progress_task=self._learn_task,
            description_placeholders={
                "action": self._action_label(actions[self._learn_action_index]),
                "timeout": str(LEARN_TIMEOUT_SEC),
            },
        )

    async def async_step_learn_resolve(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Resolve a finished listen (or the recovery form), then continue.

        ``step_id`` distinct from ``learn``: the ``learn`` →
        ``learn_resolve`` transition changes the ``step_id``, which triggers the
        frontend refresh. This is also where we handle the cases that cannot
        be returned directly from the progress screen (recovery form
        after a timeout, creation of the entry).
        """
        actions = self._actions_to_process()

        if user_input is not None:
            # Recovery form submission: skip or paste a code.
            self._learn_error = None
            if bool(user_input.get("skip")):
                self._learn_action_index += 1
            else:
                manual_code = str(user_input.get("code", "")).strip()
                if manual_code:
                    self._learn_error = self._store_learned_code(manual_code)
        elif self._learn_task is not None:
            # A listen has just finished: store the code or flag the failure.
            learned_code = self._learn_task.result()
            self._learn_task = None
            if learned_code is None:
                self._learn_error = "learn_timeout"
            else:
                self._learn_error = self._store_learned_code(learned_code)

        # All actions processed: create the entry.
        if self._learn_action_index >= len(actions):
            return self._finish(self._learn_codes)

        # The previous capture failed: offer manual entry / skip.
        if self._learn_error:
            return self.async_show_form(
                step_id="learn_resolve",
                data_schema=vol.Schema(
                    {
                        vol.Optional("code", default=""): str,
                        vol.Optional("skip", default=False): bool,
                    }
                ),
                description_placeholders={
                    "action": self._action_label(actions[self._learn_action_index]),
                    "timeout": str(LEARN_TIMEOUT_SEC),
                },
                errors={"base": self._learn_error},
            )

        # Otherwise: listen for the next action.
        return await self.async_step_learn()

    def _store_learned_code(self, code: str) -> str | None:
        """Assign a captured code to the current action, or return an error key.

        The repeats of a held button keep arriving after the flow has moved on, so
        the same frame is easily captured twice. Two actions sharing a code make the
        reverse lookup (received frame -> action) ambiguous, so it is refused.
        """
        action = self._actions_to_process()[self._learn_action_index]
        if any(
            same_code(other_code, code)
            for other_action, other_code in self._learn_codes.items()
            if other_action != action and other_code
        ):
            return "duplicate_code"
        self._learn_codes[action] = code
        self._learn_action_index += 1
        return None

    async def _async_wait_for_rf_signal(self) -> str | None:
        """Wait for RF events from the gateway and return the most repeated code.

        After the first frame, keep collecting briefly: a real (held) button press
        repeats the same frame, so the modal frame wins over random 433 MHz noise.
        """
        frames: list[str] = []
        first_frame = asyncio.Event()

        @callback
        def _handle_event(event: Any) -> None:
            data = event.data
            device = data.get("device")
            if (
                isinstance(device, str)
                and device
                and device.replace("-", "_") != self._gateway_service
            ):
                return

            code = data.get("code")
            if not isinstance(code, str) or not code.strip():
                return

            frames.append(code.strip())
            first_frame.set()

        unsubscribe = self.hass.bus.async_listen(EVENT_RF_FAN_RECEIVED, _handle_event)

        try:
            try:
                await asyncio.wait_for(first_frame.wait(), timeout=LEARN_TIMEOUT_SEC)
            except TimeoutError:
                return None
            # Gather a few more frames to catch repeats before choosing.
            await asyncio.sleep(LEARN_COLLECT_SEC)
        finally:
            unsubscribe()

        return pick_best_code(frames)

    def _finish(self, codes: dict[str, str]) -> ConfigFlowResult:
        """Create or update the final config entry."""
        data = {
            CONF_ESPHOME_DEVICE: self._esphome_device,
            CONF_GATEWAY_SERVICE: self._gateway_service,
            CONF_FAN_NAME: self._fan_name,
            CONF_SPEED_COUNT: self._speed_count,
            CONF_LIGHT_CONTROL: self._light_control,
            CONF_HAS_FAN_ON: self._has_fan_on,
            CONF_HAS_LIGHT: self._has_light,
            **self._caps,
            **self._steps,
            CONF_NATURAL_LEVELS: self._natural_levels,
            CONF_EXTRA_COUNT: self._extra_count,
            CONF_EXTRA_NAMES: dict(self._extra_names),
            CONF_REPEAT_COUNT: self._repeat_count,
            CONF_CODES: codes,
        }
        if self._reconfigure:
            entry = self._get_reconfigure_entry()
            # The options' repeat count shadows the data's. It only differs from
            # this flow's when a pasted declaration set one, which must then win.
            options = dict(entry.options)
            if options.get(CONF_REPEAT_COUNT, self._repeat_count) != self._repeat_count:
                options[CONF_REPEAT_COUNT] = self._repeat_count
            # Carry a rename through to the entry itself: the title is what the
            # Integrations page shows, the unique id is what prevents a duplicate.
            return self.async_update_reload_and_abort(
                entry,
                data=data,
                options=options,
                title=self._fan_name,
                unique_id=self.unique_id_for(self._esphome_device, self._fan_name),
            )
        return self.async_create_entry(title=self._fan_name, data=data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing entry: pick what is actually being changed.

        Re-capturing one mis-learned button is the common case and has nothing to
        do with the fan's capabilities, so it gets its own path instead of forcing
        the whole declaration form to be re-submitted first.
        """
        entry = self._get_reconfigure_entry()
        data = entry.data

        self._reconfigure = True
        self._esphome_device = data[CONF_ESPHOME_DEVICE]
        self._gateway_service = data.get(
            CONF_GATEWAY_SERVICE, data[CONF_ESPHOME_DEVICE].replace("-", "_")
        )
        self._fan_name = data.get(CONF_FAN_NAME, entry.title)
        self._speed_count = int(data.get(CONF_SPEED_COUNT, DEFAULT_SPEED_COUNT))
        self._light_control = data.get(CONF_LIGHT_CONTROL, LIGHT_CONTROL_TOGGLE)
        self._has_fan_on = bool(data.get(CONF_HAS_FAN_ON, False))
        self._has_light = self._light_control != LIGHT_CONTROL_NONE
        self._caps = caps_from_data(data)
        self._steps = {
            CONF_COLOR_TEMP_STEPS: color_temp_steps(dict(data)),
            CONF_LIGHT_LEVEL_STEPS: light_level_steps(dict(data)),
        }
        self._natural_levels = natural_level_count(dict(data))
        self._extra_count = extra_button_count(dict(data))
        self._extra_names = extra_names(dict(data))
        self._existing_codes = dict(data.get(CONF_CODES, {}))
        self._repeat_count = int(
            entry.options.get(
                CONF_REPEAT_COUNT, data.get(CONF_REPEAT_COUNT, DEFAULT_REPEAT_COUNT)
            )
        )
        return self.async_show_menu(
            step_id="reconfigure",
            menu_options=[
                "reconfigure_codes",
                "reconfigure_capabilities",
                "reconfigure_export",
                "reconfigure_paste",
            ],
        )

    async def async_step_reconfigure_codes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Keep the declared capabilities and go straight to the per-action recap."""
        return await self.async_step_reconfigure_review()

    async def async_step_reconfigure_capabilities(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Re-declare the fan (name, speeds, capabilities), then learn the delta."""
        entry = self._get_reconfigure_entry()

        if user_input is None:
            return self.async_show_form(
                step_id="reconfigure_capabilities",
                data_schema=self._base_schema(include_device=False),
            )

        fan_name = user_input[CONF_FAN_NAME].strip()
        # A rename changes the entry identity: refuse one that another fan on the
        # same gateway already answers to, rather than ending up with two entries
        # HA cannot tell apart.
        new_unique_id = self.unique_id_for(self._esphome_device, fan_name)
        if any(
            other.unique_id == new_unique_id and other.entry_id != entry.entry_id
            for other in self._async_current_entries()
        ):
            # Read anyway, so the form comes back as it was filled in. Its own
            # error, if any, waits for the resubmission: one complaint at a time.
            self._fan_name = fan_name
            self._read_declaration(user_input)
            return self.async_show_form(
                step_id="reconfigure_capabilities",
                data_schema=self._base_schema(include_device=False),
                errors={CONF_FAN_NAME: "name_already_used"},
            )

        self._fan_name = fan_name
        error = self._read_declaration(user_input)
        if error is not None:
            return self.async_show_form(
                step_id="reconfigure_capabilities",
                data_schema=self._base_schema(include_device=False),
                errors={CONF_NATURAL_LEVELS: error},
            )
        if self._extra_count:
            return await self.async_step_extra_names()
        self._extra_names = {}
        return await self.async_step_reconfigure_review()

    async def async_step_reconfigure_review(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Recap: to learn / kept (re-learn?) / forgotten, then capture."""
        recap_actions = self._all_actions()
        to_learn, kept, forgotten = classify_reconfigure_actions(
            recap_actions, self._existing_codes
        )

        if user_input is not None:
            relearn = [a for a in kept if bool(user_input.get(f"relearn_{a}"))]
            self._learn_codes = {a: self._existing_codes[a] for a in kept}
            self._pending_actions = [
                a for a in recap_actions if a in to_learn or a in relearn
            ]
            if not self._pending_actions:
                return self._finish(dict(self._learn_codes))
            self._learn_action_index = 0
            return await self.async_step_method()

        schema_fields: dict[Any, Any] = {
            vol.Optional(f"relearn_{a}", default=False): bool for a in kept
        }
        return self.async_show_form(
            step_id="reconfigure_review",
            data_schema=vol.Schema(schema_fields),
            description_placeholders={
                "to_learn": ", ".join(to_learn) or "—",
                "kept": ", ".join(kept) or "—",
                "forgotten": ", ".join(forgotten) or "—",
            },
        )


    async def async_step_reconfigure_export(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show this fan's declaration as a document to copy; change nothing.

        Built from what this flow read, which is the entry normalised by the same
        readers the fan uses: an entry from before a capability existed exports it
        with the value it is actually run with. Only codes the declaration still
        offers are written, so the document always reads back.
        """
        if user_input is not None:
            return self.async_abort(reason="declaration_exported")
        offered = self._all_actions()
        text = dump_declaration(
            name=self._fan_name,
            form=self._declaration_form(),
            extra_names=self._extra_names,
            repeat_count=self._repeat_count,
            codes={
                action: self._existing_codes[action]
                for action in offered
                if self._existing_codes.get(action)
            },
        )
        return self.async_show_form(
            step_id="reconfigure_export",
            description_placeholders={"declaration": f"```yaml\n{text}```"},
        )

    async def async_step_reconfigure_paste(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace this fan's declaration and codes with a pasted document.

        The gateway and the name stay the entry's: the file describes a remote, not
        where it is installed, and a shared file names somebody else's fan.
        """
        errors: dict[str, str] = {}
        placeholders = {"key": ""}
        if user_input is not None:
            self._declaration_text = str(user_input.get(CONF_DECLARATION, ""))
            try:
                codes = self._apply_declaration(self._declaration_text, name=self._fan_name)
            except DeclarationError as err:
                errors[CONF_DECLARATION] = err.reason
                placeholders["key"] = err.key
            else:
                return await self._async_continue_with_codes(codes)
        return self.async_show_form(
            step_id="reconfigure_paste",
            data_schema=vol.Schema(
                {self._declaration_field(): TextSelector(TextSelectorConfig(multiline=True))}
            ),
            errors=errors,
            description_placeholders=placeholders,
        )


class RfFanOptionsFlow(OptionsFlow):
    """Options flow for RF fan."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure the RF transmission options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_REPEAT_COUNT,
                        default=self.config_entry.options.get(
                            CONF_REPEAT_COUNT,
                            self.config_entry.data.get(CONF_REPEAT_COUNT, DEFAULT_REPEAT_COUNT),
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=8)),
                    vol.Required(
                        CONF_DISABLE_CARD,
                        default=self.config_entry.options.get(CONF_DISABLE_CARD, False),
                    ): bool,
                }
            ),
        )
