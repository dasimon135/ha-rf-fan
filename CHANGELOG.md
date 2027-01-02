# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.4.1] - 2027-01-02

### Requests that arrive together no longer cancel each other

Fixes only: no option, entity ID or learned code changes, and nothing to do beyond a
restart.

Checked on the maintainer's own Home Assistant, with a six-speed Cecotec fan on a
raw-timings gateway: it loads with nothing in the log, and the speeds and the lamp
respond as before. Requests could not be made to cross there, because that gateway
answers within milliseconds. That fix and the others below rest on the test suite.

### Fixed

- **Two requests for the same state at the same instant no longer cancel each other
  on a toggle key.** With a lamp whose only power key is a toggle, an automation and
  a tap arriving together both pressed the key: the lamp ended where it started
  while Home Assistant showed the new state. The same went for the sound switch.
  Requests are now handled one at a time, so the second finds the work done.
- **The fan handles its requests one at a time too.** Two requests for the same
  direction, or the same airflow on a remote with a single airflow toggle, pressed
  the key twice and cancelled each other. Two opposite ones pressed it once and
  ended on the first. Two "one speed up" arriving together moved a single speed.
- **Learning on a raw-timings gateway now refuses a key that is already learned.**
  Two captures of one key never have the same timings, and duplicates were compared
  as written, so the repeat of a held key was stored for the next action without a
  word. Home Assistant then sent the first key when asked for the second, and stopped
  following both on the remote. Captures are now compared by shape, in guided
  learning, in pasted codes and in a declaration. For the same reason the capture
  kept after a press is now the key heard most often, where it used to be the first
  frame received, noise included.
- **A sleep timer that runs out while Home Assistant is stopped now turns the fan
  off.** After a restart or an update that straddled the switch-off time, the fan
  stayed `on` for good while the real one had stopped.
- **A fan added back after the last one was removed gets its card again.** Removing
  the last fan takes the card's dashboard resource with it, and only a restart
  brought it back: the new fan showed "Custom element doesn't exist" until then.
- **Removing a fan removes its "gateway service missing" repair.** It stayed in the
  repairs list until the next restart, about a fan that no longer existed.

### Changed

- The steps for upgrading from 1.x say **Marketplace**, the name HACS has in Home
  Assistant since 2026.11.
- The CI workflows state their read-only permissions.

## [2.4.0] - 2026-12-26

### The full card puts what you use every day first

Every button of the full card had the same weight, so the direction, set once a
season, competed with the lamp. Now a power button, numbered speeds, the lamp with
its colour beside it and the sleep timers stay in sight. Direction, airflow, sound,
the extra keys and the colour recalibration are folded under **Settings**, whose
line says how the first three are set.

Only the card changes: no entity, option or learned code does, and your card
configuration stays valid. The `compact` and `tile` layouts look the same. The popup
opened from a tile is the full card, so it gets the new look.

Tried on the maintainer's own Home Assistant, with a six-speed Cecotec fan whose lamp
has three colours. A lamp with brightness or with more than four colours was only
checked with simulated entities.

### Changed

- The colour buttons leave with the lamp when it is off, instead of staying greyed.
- Nothing is highlighted on a stopped fan any more while Settings is folded.

### Added

- The timer key that is running stays lit, whether it was pressed in Home Assistant or
  on the remote.
- The buttons tell a screen reader which one is selected, the keyboard keeps its place
  after a press, and the blades stay still when the system asks for reduced motion.

## [2.3.0] - 2026-12-25

### The physical remote is followed on raw-timings gateways too

If your remote is one rc_switch cannot decode, its codes were learned as `raw:`
timings. Home Assistant could then drive the fan, but never noticed when somebody
used the real remote. Now it does.

Nothing to relearn, no option to set, and the gateway does not need reflashing for
this. Fans whose codes are not `raw:` behave exactly as before.

**It is only as good as what the gateway hears.** A press received too damaged is
ignored rather than guessed. For keys that send the same code both ways (light,
sound, direction), a missed press leaves Home Assistant showing the opposite of
reality; for the light, a long press on the card's light button corrects it. If
presses are missed, check `filter_bandwidth` under `cc1101:` in the gateway's YAML:
the template uses `203kHz`, and a wider value lets more noise in.

Checked on the maintainer's own six-speed Cecotec fan, from the usual spot in the
room: with the filter at 464 kHz, more than half of the presses were lost; at
203 kHz, nine out of nine arrived (stop, light, speed 1), Home Assistant showed
each change, and it still drives the fan. Speeds 3 and 6 and the sound key were
only recognised from recordings; the remaining keys rest on the test suite.

### Added

- **Raw frames are compared by shape.** Raw timings change by a few microseconds on
  every press, so a press never equalled its learned code. What is compared now is
  which pulses are long and which are short, and long pulses that a weak signal
  split in two are joined back. A frame that fits more than one learned code is
  ignored.

### Changed

- The startup warning shown while the 1.x package is still installed now says to
  delete `custom_components/rf_fan/` by hand, as the README and the setup dialog
  do: **Remove** in HACS deletes the new version, not the old one.
- The README leads with installing from the default HACS store, and keeps the
  custom repository steps as a fallback.

## [2.2.1] - 2026-11-27

### Upgrading from 1.x no longer deletes anything outside this integration

Nothing to do when updating if you are already on 2.x: no option, entity ID or
learned code changes. This release only touches the one-time move from 1.x.

Rehearsed on a throwaway Home Assistant 2026.11.3 with 1.11.0 installed and one
fan: the dialog asked for the folder, refused the import until the restart, then
brought the fan over with its entity IDs. Running on the maintainer's own
instance, which had already moved to 2.x, so the 1.x path did not run there.

### Changed

- **Upgrading from 1.x: you remove the old version yourself.** The add-integration
  dialog no longer deletes `custom_components/rf_fan/` when you accept: that folder
  is also where `clevrdavid/rf_fan` installs, and an integration should never remove
  anything outside its own folder, as the HACS review pointed out
  ([hacs/default#10711](https://github.com/hacs/default/pull/10711)). The dialog now
  asks you to delete that folder yourself (not with Remove in HACS, which would
  delete the new version) and to restart Home Assistant. Until the folder is gone
  it shows the same step again, and until the restart it brings nothing over:
  deleting the folder does not stop the 1.x code already running, and importing
  then would give every fan two masters. After the restart, the import is
  unchanged: learned codes, options, devices and entity IDs all come over.
  Nothing changes if you have already upgraded.

## [2.2.0] - 2026-11-21

### A fan's declaration in one file, and keys never learned now speak up

Nothing to do when updating beyond a restart: no option, entity ID or learned code
changes. The add-integration dialog now opens on a menu, and **Declare it by hand**
is the form it used to open on.

Checked on the maintainer's own instance (a six-speed Cecotec fan on a raw-timings
gateway): the integration loaded with nothing in the log, the real fan's declaration
exported, and that document read back in full through **Paste a declaration**, with
a misspelt key refused by name. Not run there: an actual creation or replacement
from a document, the follow-up step for missing codes, and a key that was never
learned (every key of that fan is learned). Those rest on the test suite.

### Added

- **A fan's declaration as one file**
  ([#58](https://github.com/dasimon135/ha-rf-fan/issues/58)). **Reconfigure → Export
  the declaration** shows a fan's capabilities, extra-key names, repeat count and
  learned codes as one YAML document, without the gateway. Paste it under **Add
  integration → RF Fan → Paste a declaration** to set up another fan with the same
  remote, or under **Reconfigure → Replace with a pasted declaration** to restore one.
  A document is checked against the same rules as the declaration form, and the error
  names the key at fault. Codes it lacks are asked for afterwards, and only those. A
  shared file for a remote model is enough to set up a fan without capturing a single
  key.

  Adding a fan now opens on a menu: **Declare it by hand** is the form it opened on
  until now.

### Fixed

- **A control whose code was never learned now says so when it is used**
  ([#87](https://github.com/dasimon135/ha-rf-fan/issues/87)). Learning lets a key be
  skipped, which is how you get past a key your remote does not have, and the fan
  keeps every control you declared. Pressing one of those sent nothing and showed
  nothing. It now answers with an error naming the key and the fan, and pointing at
  **Reconfigure → Relearn RF codes**, where the missing keys are already listed as
  "to learn". Two keys stay optional and fall back silently, because another key
  does their job: a skipped `fan_on` starts the fan with a speed key, and a skipped
  `fan_off_reverse` stops it with `fan_off`.

  On a remote whose direction lives in the speed codes, a direction change that
  could not be sent, for that reason or because the gateway refused it, no longer
  leaves Home Assistant believing the fan turned round: the next speed went out
  from the wrong code set.

## [2.1.0] - 2026-11-14

### The card's tile says more, and corrects the lamp

Nothing to do when updating beyond the usual browser refresh: no option, entity
ID or learned code changes. Both gestures were checked by hand on the
maintainer's own instance.

### Added

- **Correct the lamp from the card, without sending anything.** A long press on
  the tile's light button tells Home Assistant the lamp is in the other state, for
  a toggle-only lamp that drifted from what was believed: the remote was used out
  of range of the gateway, or the lamp was already on. It sets the *Assumed light
  state* select and puts nothing on the air; a short press still sends the code.
  Home Assistant confirms it with a toast, and on a phone the press no longer opens
  the browser's menu.
- **The tile says more on its second line**: `Speed 3/6 · Natural · until 22:30`.
  The airflow preset shows when it is not `normal`, and a running sleep timer shows
  the time it switches the fan off, an end time rather than a countdown, so it is
  never stale. A stopped fan still reads `Off`.

## [2.0.1] - 2026-11-12

### Ready for Home Assistant 2026.11

Nothing to do when updating: no option, entity ID or learned code changes.

### Changed

- **Renaming an entity ID no longer removes and re-adds the entity** on Home
  Assistant 2026.11 and later. Since 2026.11, Home Assistant changes an entity ID
  in place, except for custom entities that set themselves up without saying they
  can take it; those keep the old remove-and-re-add path until 2027.11. Nothing in
  this integration depends on the entity ID, so every entity now says so. Before
  2026.11 nothing changes.
- **The device information is a `DeviceInfo`** rather than a plain dict, which
  Home Assistant 2026.11 still accepts but marks as to be deprecated.
- **The manifest declares its categories** (`climate.fans_ventilation`,
  `buttons_remotes`), the ones Home Assistant's own Bond integration uses.

Validated on a real Home Assistant 2026.11 with a Cecotec fan on 2026-11-11:
the integration loads with an empty log, and an entity renamed and renamed back
keeps its state. Home Assistant logs nothing either way, so which of
the two rename paths it took is shown by the test suite, not on the instance.

## [2.0.0] - 2026-10-20

### The domain is now `esphome_rf_fan`, and your fans come over by themselves

`rf_fan` is also the domain of `clevrdavid/rf_fan`, a Broadlink fan integration
in the default HACS store. Both installed into `custom_components/rf_fan/`, so
installing one silently replaced the other, and this integration could not be
listed in the default store under that name
([hacs/default#10711](https://github.com/hacs/default/pull/10711)). A config
entry cannot change domain, so 2.0.0 copies each fan into the new domain and
hands it everything the old one owned.

**What you keep:** every learned code, every option, the device with the name
and area you gave it, and every entity ID. Nothing is relearned, and
automations, scripts and dashboards that name `fan.…`, `light.…` or
`custom:rf-fan-card` keep working.

**Upgrading takes two restarts:**

1. Update **RF Fan** in HACS and restart Home Assistant. Your fans keep running
   on 1.11.0 for now: HACS installs 2.0.0 beside it, in
   `custom_components/esphome_rf_fan/`, and leaves `custom_components/rf_fan/`
   where it is.
2. Go to **Settings → Devices & services → Add integration → RF Fan**. It offers
   to remove the previous version: accept, then restart Home Assistant.
3. Add **RF Fan** once more. It lists your fans and offers to bring them over:
   accept.

Between steps 2 and 3 your fans show as unavailable, and the log may report
once that the integration `rf_fan` cannot be found or is not loaded (an
`IntegrationNotLoaded` error when the old entry is removed). Both are expected
and go away on their own; nothing needs doing.

**What changes:** the card is served from
`/esphome_rf_fan_frontend/rf-fan-card.js` (a dashboard resource left at the old
path is moved there, not duplicated), the release zip is `esphome_rf_fan.zip`,
and debug logging is now `custom_components.esphome_rf_fan`. A template that
calls `integration_entities('rf_fan')` must say `esphome_rf_fan`.

**What does not change:** the gateway's `esphome.rf_fan_received` event and its
`transmit_rf_fan` service, so no gateway needs reflashing; the card type
`custom:rf-fan-card`; the blueprint's path.

`clevrdavid/rf_fan`'s entries and folder are never touched: the old folder is
only removed when its manifest points at this repository.

Validated on a real Home Assistant 2026.10.2 with a Cecotec fan on 2026-10-20,
following the three steps above: all eleven entities kept their IDs, the device
kept its area, the card resource moved, and the fan is driven from Home
Assistant as before.

## [1.11.0] - 2026-10-04

### Changed

- **A toggle-only lamp is no longer flipped towards the state it is believed to be
  in.** "Hey Google, turn off the lights" calls `light.turn_off` on every exposed
  light; on a lamp whose only light key is `light_toggle` and that Home Assistant
  already believed off, that pressed the toggle and lit the lamp, while the state
  stayed off. `light.turn_off` on a lamp believed off, and `light.turn_on` on a lamp
  believed on, now send nothing. This reverses what 1.8.0 settled in
  [#45](https://github.com/dasimon135/ha-rf-fan/issues/45): pressing OFF on a lamp
  believed off no longer resynchronises it. Use the **Assumed light state** select
  instead, which corrects the belief without transmitting, or press the gateway's
  own light button, which the integration does not hear. Remotes with absolute
  `light_on` / `light_off` codes are unchanged: those are still re-sent every time.
  Checked on a toggle-only Cecotec fan on 2026-10-04, including the area card's light
  button.

### Fixed

- **The single-pin gateway example builds again.**
  `esphome/rf_fan_radiolib_legacy.yaml` used the `juanboro/esphome-radiolib-cc1101`
  component, which pulls RadioLib unpinned; RadioLib no longer compiles against the
  ESP-IDF that current ESPHome ships (`driver/ledc.h: No such file or directory`). The
  example now runs on ESPHome's built-in `cc1101` component, with the same wiring (one
  shared GDO0 pin) and the same radio settings. The file keeps its name so existing
  links still work. CI now compiles this example instead of only validating it, since
  validation passed throughout. The same migration was flashed on a single-pin Cecotec
  gateway on 2026-10-04: it transmits, and it still receives the physical remote. With
  `dump: raw` left on, ambient 433 MHz noise fills the log with short bursts, so set
  `dump` back to `[]` once learning works, as the example says.

- **Timer keys pressed on the physical remote are now followed**
  ([#86](https://github.com/dasimon135/ha-rf-fan/issues/86)). The fan, the light, the
  colour and the sound already followed the remote; the sleep timer did not. A timer
  key pressed on the remote now sets the timer sensor's switch-off time, and the
  cancel key clears it, through the same filters as every other key (the gateway it
  came from, the echo of Home Assistant's own transmission, the repeats of one
  press). This also closes the gap left by 1.10.5: a timer cancelled from the remote
  no longer switches the fan to off in Home Assistant when its old deadline passes,
  and a timer set from the remote now does. Like every other key, this needs a
  gateway that reports codes; a raw-timings gateway reports nothing a learned code
  can be matched to. Not validated on hardware: the only fan available here sits
  behind a raw-timings gateway, so this rests on the test suite alone.

## [1.10.5] - 2026-09-27

### Fixed

- **The fan now reads off when its sleep timer runs out**
  ([#85](https://github.com/dasimon135/ha-rf-fan/issues/85)). The timer sensor cleared
  itself at that moment, but nothing told the fan entity, so Home Assistant went on
  showing it running at its last speed. Nothing is transmitted: the fan switched
  itself off.

  The timer is a belief as well. One cancelled from the physical remote is not heard
  ([#86](https://github.com/dasimon135/ha-rf-fan/issues/86)), and in that case the fan
  now reads off while it still runs. A speed press, or the remote, puts that right. A
  timer that elapsed is by far the common case, and it is the one a person sets a
  timer for. If the timer sensor entity is disabled, nothing changes.
- **Removing the last fan could leave the card's dashboard resource behind**
  ([#88](https://github.com/dasimon135/ha-rf-fan/issues/88)). With automatic dashboard
  card loading disabled and the card registered by hand, the removal could read
  the resource list before Home Assistant had loaded it, see nothing, and keep the
  entry. That entry pointed at a file that stops being served at the next restart.

### Validated

On the maintainer's own instance, loaded without a line in the log. The fan was
started at speed 1 with a one-hour timer, and at the timer's end Home Assistant
moved it to off in the same second the timer sensor cleared, with nothing
transmitted. **Not observed:** whether the fan physically stopped at that moment
(nobody was in the room). The #88 path (card loading disabled, resource
registered by hand, last fan removed) was not exercised: it rests on the tests.

## [1.10.4] - 2026-09-27

### Fixed

- **One request reaching a toggle-only lamp twice pressed its key twice.** A
  `light.turn_on` aimed at an area reaches the lamp directly, and again through every
  light group of that area: Home Assistant's own groups and Magic Areas' relay the
  call to their members. On a lamp whose only power key is `light_toggle`, the second
  press flipped it back, and Home Assistant went on showing it lit. Nothing reached
  the logbook, since the belief never changed.

  A group relays the call under the caller's `Context`, so the lamp now presses its
  toggle key once per context and direction, whichever of the two calls arrives
  first, or both at once.

  **What does not change:** a separate `light.turn_on` or `light.turn_off` still
  presses the key whatever the assumed state. That press is how a lamp that drifted
  is brought back in line ([#45](https://github.com/dasimon135/ha-rf-fan/issues/45)),
  and this fix leaves it alone. `light.toggle` presses every time. A script that
  turns the lamp on, off, and on again still presses three times. `light_on` and
  `light_off` codes are re-sent as before, since repeating them is harmless. The
  "Assumed light state" select still presses nothing.

### Validated

Deployed to the maintainer's own instance and loaded after a restart. **The double
press itself was not reproduced there:** the area call through a Magic Areas group
rests on reading that integration's source and on the tests, which reproduce it
with a Home Assistant light group.

## [1.10.3] - 2026-09-24

### Fixed

- **Adding a fan under a name already used on that gateway** is now an error on the
  name field. It aborted the whole form, and every answer on it was lost. A missing
  gateway no longer resets the other answers either, and the gateway already picked
  stays picked when the form comes back with an error.
- **A free-form key left unnamed takes its translated name** ("Touche supplémentaire
  1" in French). It was stored as the English "Extra key 1", so the translation
  shipped in `fr.json` was never used. Keys named before this keep their stored name.
- **Walks on the light:** three moves in quick succession could leave two walks
  pressing keys at once, and reloading the entry (a reconfigure does) left a walk in
  flight pressing keys against runtime data nothing read any more.
- **Translations:** the explanation of the extra-key count was defined twice and
  never shown, it is now the field's help text; the reconfigure form labels that
  field; a second setup of the same fan has a message; and the recovery screen no
  longer says "no RF signal" under a duplicate-code error.
- **Blueprint:** the temperature thresholds accept Fahrenheit (they were capped at
  40 and labelled °C, which made the blueprint unusable on a °F sensor).
- **Card:** Enter or Space on the focused fan picture toggles the fan, a rename shows
  without waiting for the next state change, a timer whose hours cannot be read is
  labelled with its name instead of a bare "h", the visual editor offers `tile_tap`
  and `calibrate_entity`, and the compact layout reports its smaller size.

### Validated

On the maintainer's own instance before this release: loaded without a line in the log,
and on the real gateway the wall-switch script started the fan at its lowest speed,
the light went on and off, and the card rendered.

**What was not exercised on hardware:** the add-form and translation changes (no fan
was added), the walk fixes (this lamp has no +/- keys), the blueprint, and the card's
keyboard and editor changes. Those rest on their tests, each seen failing first.

Nothing to do after updating. A free-form key named before this keeps the name that
was stored for it.

## [1.10.2] - 2026-09-24

### Fixed

- **`fan.increase_speed` and `fan.decrease_speed` never changed the speed.** Called
  without a `percentage_step`, which is how scripts, automations and voice assistants
  call them, Home Assistant plans the next speed from the entity's `speed_count`. The
  fan never set it, so it read the default of 100 and every call re-sent the speed the
  fan was already at. A wall switch wired to "one notch faster" did nothing. Both
  services now move exactly one speed, and one below the lowest turns the fan off, as
  they do for any fan. The stored percentages do not change, so an automation that
  compares against one keeps working.
- **A `dedicated` airflow preset stayed shown after the fan had left it**, on three
  paths. A direction change on a `per_speed` remote re-sends a speed code, which is
  what leaves the preset. The remote's ON key starts a stopped fan in normal airflow,
  and it also left a preset asked for meanwhile armed, to be pressed right after the
  next speed key. And a restart kept the shown preset but lost the press it was
  waiting for, after which choosing it again did nothing.
- **Switching the light off stops a brightness or colour walk in flight.** It went on
  pressing the +/- keys for a lamp that was off, and counting them.
- **Entries created before 1.5.0 now get a unique id** (config entry 6.2), so the same
  fan can no longer be added twice on the same gateway. If two entries already are the
  same fan, the second is left alone and named in the log.
- **Free-form keys are shown by the name you gave them** on the learning screen and on
  the manual codes form, which only said `extra_1`.
- **Card:** it no longer freezes in the dashboard editor after the first edit, a long
  press no longer swallows the next tap, and on another integration's fan it no longer
  guesses which of that device's buttons is its own (a restart button could become
  "recalibrate").

### Documentation

- **A raw-timings gateway wants a repeat count of 1, and the README only ever said
  to raise it** ([#78](https://github.com/dasimon135/ha-rf-fan/issues/78)). `idle: 12ms`
  captures a press whole, so a remote that repeats itself within one press puts every
  one of those frames inside the learned code: on a Cecotec ceiling fan, one code is
  241 timings, four frames 6 ms apart. The repeat count then multiplies presses rather
  than frames, and at its default of 3 the fan beeps three times while a toggled light
  blinks before it settles. Relearning does not help, because the code is right.
- **The repeat count is on `Configure`, not `Reconfigure`.** It lives in the options
  flow, titled *RF Transmission Options*; `Reconfigure` is the menu that relearns codes
  and has never carried it. The troubleshooting section sent readers to the wrong screen.

### Validated

On the maintainer's own instance, on a Cecotec fan whose remote has no `fan_on` key,
before this release: the wall-switch scripts that call `fan.increase_speed` and
`fan.decrease_speed` with no step moved the fan from 33 % to 50 % and back, where
they had always re-sent the current speed. The config entry, created before 1.5.0,
migrated to 6.2 and received its unique id. The light was switched on and off, the
card rendered, and nothing from `rf_fan` reached the log.

**What was not exercised on hardware:** the `dedicated` airflow preset (this fan's
airflow key toggles) and a brightness walk (this lamp has no +/- keys). Those fixes
rest on their tests, each of which was seen failing before its fix.

Nothing to do after updating: the entry moves to 6.2 on its own at the next restart,
no action key changes name, and nothing is relearned.

## [1.10.1] - 2026-09-20

### Fixed

Found by a full read of the code rather than reported. Each of them left Home
Assistant showing a state the hardware was not in, and each now has a test that
was seen failing first.

- **A second gateway in range could swallow a press of the physical remote.** Two
  gateways running the same YAML report the same code string for the same press.
  The receive de-bounce is keyed on that string and was consulted before the
  frame's origin, so a neighbour's copy arriving first made ours look like a
  repeat, and the press was dropped.
- **`fan.turn_on` on a running fan dropped it to speed 1 while the state kept the
  old percentage.** On a remote with no `fan_on` key the fallback is a speed key;
  it is now the speed the fan is showing, and it goes through the same path as any
  other speed, so it also ends a `dedicated` airflow preset and settles a
  `per_speed` direction.
- **An airflow preset asked for while the fan was stopped** is now pressed by
  whichever service starts the fan. The bundled card's speed segments and the
  more-info slider call `fan.set_percentage`, which ignored it. It then stayed
  armed behind a state that read `normal` and went on the air at the next
  `fan.turn_on`, unasked; it is dropped when a speed key leaves the preset.
- **The brightness resynchronisation button** cancels a brightness move still in
  flight, and is cancelled by the next one, like any other move on that control.
  It used to press its way down beside a walk still climbing, then declare the
  bottom reached.
- **Relearning by pasting a code** now refuses one that a kept action already
  owns, as capturing one always has.
- **A refused rename** no longer resets the airflow levels and the extra-key count
  on the form it sends back.
- **Diagnostics** label the colour position the way the select does (1…N unless
  the lamp has the three named positions), and carry the brightness position.
- **Card:** a preset name is escaped before it goes into the markup. The card
  accepts any `fan.*` entity, so that name is not always this integration's.

### Changed

- **The card walks the entity registry once per registry instead of once per
  state change.** Home Assistant hands a card a new `hass` on every state change
  anywhere in the house, and each one used to filter every entity of the install
  to find the fan's siblings, twice when it led to a render.
- Removed three constants nothing referenced (`LIGHT_LEVEL_STEPS`,
  `COLOR_TEMP_OPTIONS`, `KELVIN_STEP_GAP_SEC`) and a transmit helper the
  resynchronisation fix made unused.

### Documentation

- **The replay troubleshooting section gives every rc_switch protocol's inline
  block, and the gateway YAMLs show protocol 1's**
  ([#78](https://github.com/dasimon135/ha-rf-fan/issues/78)). The comment at the
  `protocol:` line used to show the Hampton Bay block from #59 as its example, which
  is protocol 6: `sync: [31, 1]`, `inverted: true`. In a file whose `rc_protocol`
  defaults to `"1"`, it read as a template to fill in, and a protocol 1 remote given
  that block with its own unit sends a frame the fan does not recognise. The README
  now tabulates all eight protocols from ESPHome's own table, says to change only
  `pulse_length`, and warns that an inline block's omitted keys fall back to
  protocol 1's values.

### Validated

This build has run on the maintainer's own instance since 20 September, through two
restarts: config entry loaded, states restored, nothing from `rf_fan` in the log.
`fan.set_percentage`, `fan.turn_on` on the running fan and `fan.turn_off` were
called against the real gateway, on a remote with no `fan_on` key, so `turn_on`
went through the new fallback; the bundled card was rendered in its tile layout and
follows the fan and the lamp.

**What was not observed on hardware:** which speed the fan physically held across
that `turn_on` — nobody was watching it, and the test is what pins it — and
anything about a `dedicated` airflow preset or a second gateway, neither of which
exists here. Those three fixes rest on their tests, each of which was seen failing
before its fix.

Nothing to migrate: config entries stay at version 6, no action key changes name,
and nothing is relearned.

## [1.10.0] - 2026-09-09

### Added

- **Natural airflow can come in levels.** A remote whose airflow key offers
  *Breeze 1 / 2 / 3* now declares how many levels it has, and each becomes a preset
  mode on the fan entity: `natural 1` … `natural N` beside `normal`. That gives the
  level a home it never had — `fan.set_preset_mode` for automations, `preset_mode`
  in the recorder, and one chip per level on the bundled card — without a single
  new entity. Reported by @Ltek on [#59], designed on [#61].
- One learned code per level, and per direction on a remote that has no direction
  key: `fan_natural_1` … `fan_natural_N`, plus `fan_natural_1_reverse` … . Same
  rule the speeds already follow.

### Changed

- The capability form asks for the number of airflow levels beside the airflow
  selector. **Zero is the default and means the shape that shipped**: one airflow
  key, one `natural` preset, nothing renamed and nothing relearned.
- Levels are refused on an airflow key that only *flips*. A level is a value and a
  toggle carries none, so the form says so instead of silently dropping half the
  answer.

### Why the model is what it is

The behaviour that decides it — does a speed press leave the airflow preset —
was never measured on @Ltek's fan. His own capture document answered it instead.
Splitting his 26-bit codes into a 16-bit prefix, a 4-bit value and a 6-bit key
field shows Breeze carrying **the same key field as a forward speed**, with the
level in the same four bits that hold the speed number: speeds 0-9, Breeze 1/2/3
as 11/12/13. One field holds one value, so from Breeze 2 the Speed 5 key emits the
code already stored as Speed 5, byte for byte, and the fan cannot still be in
Breeze afterwards. That is exactly what `natural_control: dedicated` has meant
since [#34].

### Documentation

- **Troubleshooting → "The light key changes the fan speed".** On some remotes the
  light and dim keys have no frames of their own: each frame carries the *current
  speed* in a field of its own, and the physical remote fills that field with
  whatever is running so its light command never disturbs the fan. This integration
  replays a code exactly as it was learned, that speed included — capture the light
  key with the fan off and every light toggle from Home Assistant sends the stop
  command. The fix needs nothing from the code: a light code written by hand,
  carrying a value the fan has no speed for, toggles the light and leaves the blades
  alone. Found on his own hardware by @Ltek ([#59]), with his frames as the worked
  example and how to locate the fields on an undecoded remote.
- **Which extra keys may be exposed to voice assistants and scenes.** A key that does
  one thing — a store, an ioniser, a beep — changes nothing this integration tracks
  and is safe there. A key that walks the fan through states it never reports back
  leaves every assumption wrong at once, with nothing in the press to say so. The
  section documented the drift; it now states the rule that follows from it.
  Promised to @elmr91 on [#18].

[#18]: https://github.com/dasimon135/ha-rf-fan/issues/18

### Validated

This build has run on the maintainer's own instance since 6 September: config entry
`loaded`, migrated to version 6, `natural_levels` at zero, all sixteen learned codes
intact, nothing from `rf_fan` in the error log.

**The levelled path itself has been actuated on no hardware.** Nobody here owns a
remote with airflow levels; the model comes from reading @Ltek's capture document,
not from a measurement on a fan. [#61] is where to say what a real one does.

### Migration

Config entries move to version 6 on the first restart. Every existing entry
declares zero levels, which *is* the single-level shape it was set up as, so no
action key changes name and nothing is relearned.

[#34]: https://github.com/dasimon135/ha-rf-fan/issues/34
[#59]: https://github.com/dasimon135/ha-rf-fan/issues/59
[#61]: https://github.com/dasimon135/ha-rf-fan/issues/61

## [1.9.1] - 2026-09-06

### Fixed

- The tile layout is one Home Assistant grid row tall (56 px) instead of 62 px, so
  it lines up with the native tile card and with Mushroom cards in the same column.
  The icon dot goes from 42 px to 36 px, the fan glyph from 26 px to 24 px, and the
  name/state pair gets Home Assistant's text metrics (14 px on a 20 px line, 12 px on
  a 16 px line) instead of an unset line-height that made it the tallest child at 38 px.
  The name is a hair smaller, matching the native tile card. Card 1.9.1.

## [1.9.0] - 2026-09-05

### Added

- The bundled card can be themed. Every colour of its own is now the fallback of a
  CSS variable a theme can set — `--rf-fan-accent` (active controls, hover borders;
  falls back to `--primary-color`), `--rf-fan-light` (the light button and the
  amber chip) and `--rf-fan-tint-low` / `--rf-fan-tint-high` (the first and last
  segment of a multi-colour light). Nothing changes when a theme sets none of them.
  A test scans the shipped file so a literal colour cannot creep back in.
  Card 1.9.0.

## [1.8.1] - 2026-09-05

Everything below shipped through four pre-releases (`1.8.1b1` … `1.8.1b4`) between
29 August and 5 September, measured on real remotes by @elmr91 and @Ltek. It is
promoted here unchanged: a pre-release only reaches installations that opt into
beta versions, and this content — the card that stopped loading, the repeat count
that sent one frame instead of three — is owed to everyone.

### Added

- **Direction-aware off** ([#59](https://github.com/dasimon135/ha-rf-fan/issues/59),
  measured by @Ltek). A remote with a speed code per direction puts the direction in
  every frame it sends, its off key included — so stopping a reversed fan with the
  forward off code stopped it while leaving the receiver storing "forward", and the
  next speed code started it the wrong way round.

  A `per_speed` fan can now be given an optional `fan_off_reverse` code, used when the
  fan is assumed to be running in reverse. Optional is the whole design: an entry set
  up before this existed has no such code, falls back to `fan_off`, and behaves
  exactly as it did. It is also the first optional action the flow has ever had, so
  the manual form and the reconfigure recap now distinguish "may be left blank" from
  "missing" — a blank optional field validates, a colliding one still does not.

  Hearing either off key from the physical remote is now an *absolute* reading of the
  direction rather than a dead-reckoned one — but only when both are declared, since
  `fan_off` alone carries no direction to read.

- **Sleep-timer durations are individually optional**, and a **timer-cancel key**
  ([#59](https://github.com/dasimon135/ha-rf-fan/issues/59)). `has_timers` demanded
  all four of 1/2/4/8 h, so a remote with off/2/4/8 could not declare timers at all.
  The capability is now a multi-select: tick the durations the remote actually has,
  and get one button per tick.

  An optional `timer_off` code can be declared beside them. Unlike the calibration
  buttons it does emit — the fan is holding a countdown of its own and only a frame
  calls it off — and it clears the assumed switch-off time once the code is on the
  air, never before.

  Config entries migrate to version 5: `has_timers: true` becomes all four durations,
  which is exactly what it meant. **No action key changes name, so nothing is
  relearned.**

- **Free-form extra buttons** ([#18](https://github.com/dasimon135/ha-rf-fan/issues/18),
  asked for by @elmr91 for the "memory" key on his remote). Declare up to eight keys
  this integration has no concept of, name them, and each becomes a button that
  transmits its code — shown in the bundled card as a chip carrying your own label.

  Nothing is modelled behind one: no state, no position, no meaning. A switch saying
  "memory on" would display a belief that nothing could establish and nothing could
  correct. And no `±` pair either: past the typed colour and brightness controls, a
  pair on a value Home Assistant has no concept of is a press counter nothing can
  read.

  The code is stored against a stable index (`extra_1`) with the label beside it, so
  renaming is free and relearns nothing, and reducing the count forgets the *last*
  key rather than renumbering — a learned code is never reassigned to a different
  button. Counted as a toggle when repeating, because its effect is unknowable and
  the two mistakes are not symmetric: an absolute code sent an odd number of times
  lands where an even number would, while a real toggle sent an even number of times
  nets zero flips and the button appears dead.

  What Home Assistant *has* a concept of stays typed. A typed entity works in scenes,
  in voice assistants and in every native card; a labelled button works only for a
  human reading the label. The design is in
  [`docs/plans/2026-08-29-extra-buttons-design.md`](docs/plans/2026-08-29-extra-buttons-design.md).
- **An "Assumed light state" select** ([#45](https://github.com/dasimon135/ha-rf-fan/issues/45),
  asked for by @elmr91). A lamp driven by a single toggle key never reports back, so
  Home Assistant's belief and the lamp can drift apart. Pressing **off** on a lamp
  already believed off realigns them by *moving the hardware* -- which works when you
  are in front of a lit lamp, and not at all otherwise. This is the other way, and it
  is the one the colour and brightness positions already had: it declares which state
  the lamp is in and transmits nothing.

  A select rather than a button, and absolute rather than a flip: a control that
  inverts a belief is only as good as the belief, which is exactly what is in doubt
  when you reach for it. `EntityCategory.CONFIG`, like its two siblings -- and the
  bundled card refuses every CONFIG select for its colour row, so it cannot be
  mistaken for one.

### Changed

- **The default RF repeat count is 3, not 2**
  ([#59](https://github.com/dasimon135/ha-rf-fan/issues/59), measured by @Ltek). Two was
  wrong twice over, and the second way was worse: `transmit_repeat_count` rounds an even
  count DOWN to odd for toggle actions, so the shipped default gave every light, sound,
  reverse, natural and free-form key exactly **one** frame — the lone frame that the same
  function's docstring says some receivers drop outright (#15). The default contradicted
  its own stated reasoning.

  The first fan anyone has measured settles the other half: @Ltek's light obeyed a short
  burst while his speeds needed three frames, and at the old default those speeds
  silently did nothing. Silently is the point — nothing here is ever confirmed by the
  fan, so a burst that falls short produces no error to debug. He lost days to it before
  finding the setting.

  Three is the smallest value that is odd and that satisfies the only measurement in
  existence. A test now asserts the property rather than the number, so an even default
  cannot come back. `entity.py` also had `2` hard-coded as its runtime fallback instead
  of the constant every other call site uses — the two could have drifted apart, and
  raising the constant alone would not have moved it.
- **The replay troubleshooting section now covers `inverted:`, and says that
  receiving a code proves nothing about transmitting it**
  ([#59](https://github.com/dasimon135/ha-rf-fan/issues/59)). The receiver runs at
  `tolerance: 50%`, so it happily decodes a remote whose unit is 25 % off the
  protocol's nominal timings; the fan has no such tolerance. `inverted:` was
  documented nowhere at all, and getting it wrong puts a bit-perfect, correctly
  timed frame on the air inside out — with nothing in the receive log to warn you,
  because receiving never exercises it. Both shipped gateway YAMLs now say so at the
  `protocol:` line, and the README shows how to read the flag off ESPHome's own
  protocol table, with @Ltek's hardware-validated protocol 6 case as the worked
  example.
- **The card's console banner is printed after the element is registered**, not at
  the top of the file. It used to prove only that the module had *started*: on
  [#44](https://github.com/dasimon135/ha-rf-fan/issues/44) @elmr91's console showed
  the banner while his cards still rendered as errors, which left the question that
  decides the diagnosis — did `customElements.define()` ever run? — unanswerable from
  a screenshot. A banner now means the file finished loading.
- **Regression tests for a partially loaded Home Assistant.** `hui-card` wraps
  `element.hass = …` in a `try` and, on any exception, replaces the card with a bare
  error card permanently and without a message (the frontend only renders an error
  card's detail in editor preview). One throw on one early update is therefore
  indistinguishable from a card that failed to load at all. The card is now held to
  surviving a `hass` whose registry has arrived ahead of the state machine, one with
  no states at all, and one with no registry — and to coming back when they turn up.

- **The card is delivered as a Lovelace resource** rather than a frontend module
  URL ([#44](https://github.com/dasimon135/ha-rf-fan/issues/44), reported and
  narrowed by @elmr91, who lost the card on about one hard reload in three). Each of
  his measurements removed a suspect: not the cache, not the `?v=` cache-busting,
  not his Nginx (he reproduced it over direct HTTP), and not the card failing on a
  half-loaded Home Assistant. What was left was the loader itself, and the
  difference there is structural — Lovelace loads its own resources and **waits**
  for them before rendering a card, while nothing waits for a frontend module URL.
  It is also what HACS does for every custom card, and what worked on his install
  every single time.

  An existing resource for the same path is adopted rather than duplicated, and
  moved to the current version on upgrade — so a copy registered by hand stops being
  a second, stale card. Removing the last fan takes the resource with it, rather
  than leaving a 404 on every dashboard. A Lovelace configuration in YAML mode keeps
  the old mechanism: that resource list is the user's file, not this integration's
  to write to.

### Fixed

- **The card could be registered twice, and once more on every restart**
  ([#44](https://github.com/dasimon135/ha-rf-fan/issues/44), found by @elmr91 on
  `v1.8.1b1`, who woke up to two identical entries). Lovelace's resource collection
  reads its store lazily: `async_items()` does not read it, while
  `async_create_item()` does. On a start where the resources had not been read yet,
  the lookup answered "empty", the registration concluded nothing was there, and the
  create -- which loads first -- appended a second copy of what was already
  registered. The count grew by one per restart, and two copies of a card race to
  define the same element, where the loser cannot be replaced and the older build
  wins.

  The store is now read before the lookup, and any duplicates found are removed --
  fixing the cause alone would have left everyone who restarted on `b1` with a
  manual chore they had no way to understand.
- **Free-form keys could not be added to a fan that already existed**
  ([#18](https://github.com/dasimon135/ha-rf-fan/issues/18), found by @elmr91 on
  `v1.8.1b1`). The declaration form carries the count on both paths and only the
  creation path read it, so reconfiguring asked for no new code and stored nothing —
  the count silently returned to what it had been. The same omission had a second
  home: the reconfigure recap computed the required actions without the count, so
  even a count that survived would never have asked for the key's code.

  Both call sites now go through one `_required_actions()`, because that is the
  shape of the bug: a capability added to one of two identical calls, and nothing
  to see at the other. A capability that can only be declared when the fan is first
  created is not a capability, it is a trap for anyone who already owns one.

## [1.8.0] - 2026-08-28

### Added

- **Stepped controls, for remotes whose buttons MOVE a value instead of setting
  one.** Three new capability shapes, all reported on
  [#18](https://github.com/dasimon135/ha-rf-fan/issues/18) by @elmr91 for an Inspire
  Aruba Plus, and all measured on real hardware before being built:
  - `light_level: relative` — two dedicated brightness keys. The light entity gains
    `ColorMode.BRIGHTNESS`, dead-reckoned over ten modelled steps. Declared only
    when the remote actually has the keys: a slider that cannot move anything is
    worse than no slider.
  - `color_control: relative` — two dedicated colour keys instead of one cycling
    key, so the walk takes whichever way round is shorter, and a press on the
    physical remote is tracked in both directions rather than only forwards.
  - `direction_control: per_speed` — for a remote with **no** reverse key at all,
    which stores the winter/summer mode itself and emits a different speed code per
    direction. The direction becomes *absolute* rather than dead-reckoned: setting
    it re-sends the current speed from the other code set, and one sniffed frame
    carries the speed and the direction together.
- **A brightness resynchronisation button and an assumed-position select** (both
  `EntityCategory.CONFIG`). Dead reckoning has no way back once it drifts, and these
  are the two ways back: the button walks the lamp into its bottom stop, which is
  audible and slow but physically true; the select simply declares the position,
  which is silent and instant but only as good as what you tell it.
- **Speed counts from 2 to 12** (was a fixed choice of 3–6). The old cap had no
  technical reason behind it; 9-speed remotes exist.
- **The number of modelled positions is now declared per fan**, for both the colour
  temperature and the brightness. Both used to be constants — ten brightness steps
  and the three named colour positions. @elmr91 measured his Inspire Aruba Plus at
  eight of each ([#18](https://github.com/dasimon135/ha-rf-fan/issues/18)), which is
  what moved them into the config flow: too few and the top of the slider never
  reaches the hardware's maximum, too many and the last presses do nothing. Existing
  entries keep the old numbers, so nothing changes until the counts are edited.
  Three colour positions keep their names — those strings are the entity's state, so
  renaming them would break automations — and any other count is numbered 1..N.
- **`esphome/rf_fan_raw_gateway.yaml`** — a protocol-agnostic gateway for remotes
  rc_switch cannot decode. It captures the frame's raw transitions through `on_raw`
  and replays them verbatim as `raw:<t1>,<t2>,…`, which the ESPHome contract already
  accepted but no shipped example produced. Reported by @Ltek on the forum, whose
  9-speed remote never fires `on_rc_switch` at all: the log shows raw timing dumps
  and no `Received RCSwitch Raw:` line, so Home Assistant was never told about the
  frame. Transmission goes through the `remote_transmitter` API (RMT-timed, and the
  existing hooks strobe the radio into TX and back) rather than toggling the pin by
  hand. Documented limitation: raw frames jitter between presses and code matching is
  exact string equality, so transmitting works while following the physical remote
  cannot. The gateway also rate-limits published receptions and drops bursts shorter
  than a threshold — a held button otherwise fills the ESPHome API queue.
- **`fan_natural_reverse`, the winter code of the natural-airflow key**
  ([#28](https://github.com/dasimon135/ha-rf-fan/issues/28), reported by @elmr91).
  `direction_control: per_speed` describes a remote whose internal winter/summer
  switch sits in front of every code it sends, and 1.8.0 modelled that for the speeds
  only — so in winter the preset button transmitted the summer code, and either
  nothing happened or the wrong thing did. One extra key to learn, asked for only
  when the fan has the preset **and** the remote is `per_speed`; existing entries of
  any other shape are untouched. A sniffed winter natural frame now reports the
  preset and the direction together, the same way a reverse speed code does.
- **A brightness row on the bundled card**, and blades that turn the way the fan
  says it is turning ([#27](https://github.com/dasimon135/ha-rf-fan/issues/27),
  reported by @elmr91). The card offered a bare on/off lamp button, so the only way
  to reach the brightness of a `light_level: relative` lamp was the standard
  more-info dialog. The row appears only when the light entity declares
  `ColorMode.BRIGHTNESS` — the card applies the same rule as the entity, and does
  not draw a slider that can move nothing. The animation used one set of keyframes
  for both directions, so a fan in winter mode was drawn turning forwards; it is now
  played in reverse, which is one CSS property and cannot drift from the forward
  case. Colour segments past the third also give up padding, so eight numbered
  positions stay on one line in a half-width dashboard column.

### Changed

- **Three capability checkboxes became selectors**, because the remote can express
  each of them in more than one shape: `has_direction` → `direction_control`,
  `has_color_temp` → `color_control`, plus the new `light_level`. Config entries
  migrate automatically (version 3). **No learned code is invalidated** — every
  existing action key keeps its exact name, so nothing has to be relearned.

### Fixed

- **A frame repeated by the remote was counted as several presses**
  ([#24](https://github.com/dasimon135/ha-rf-fan/issues/24)). A remote does not send
  one frame per press: it sends the same frame four to six times so that at least one
  arrives, and every copy was treated as a separate press. A toggle key flickered
  on/off/on, and a step key advanced the assumed position once per frame — one press
  of "brighter" moved the brightness six steps. Receptions are now de-bounced per
  code over a sliding window, the mirror image of the anti-echo window that already
  covered our own transmissions. Absolute actions were never affected: sending speed
  3 six times still means speed 3, which is why this only surfaced once passive
  tracking ([#16](https://github.com/dasimon135/ha-rf-fan/issues/16)) started
  updating state and 1.8.0 gave it numbers to corrupt.
- **The learning screens showed raw keys** such as `relearn_fan_speed_1_reverse`.
  The translation files stopped at `fan_speed_6`: neither the reverse set nor the
  speeds 7 to 12 that this release makes reachable had ever been added. Filling those
  in by hand then missed the four stepping keys this same release introduces —
  `light_kelvin_up` / `_down` and `light_bright_up` / `_down`, which is precisely the
  remote shape that prompted all of it. A test now derives the full action space from
  `split_actions` and fails if any reachable action lacks a label, a re-learn label,
  or a French translation, in any of the three files. This had shipped three times.
- **The card's own labels are complete in both languages.** It carries a two-language
  table rather than reading Home Assistant's translations, so every string it writes
  has to be added there by hand, and the `aria-label`s never were — a screen reader
  announced "Lower", "Raise", "On/Off" and "Close" in English on a French install.
- **The colour position rolled over at the end of its range**
  ([#18](https://github.com/dasimon135/ha-rf-fan/issues/18), measured by @elmr91 on
  `v1.8.0b2`). Pressing "warmer" on the top position moved nothing on the lamp — it
  was already at the end — while the integration jumped back to the first position.
  The walk was written when the only modelled shape was a single cycling key, for
  which coming round really is what the hardware does. A `relative` pair of +/- keys
  is a range, exactly like the brightness, and it now clamps at both ends: reception
  no longer rolls over, and a walk no longer plans a route through an end stop it
  would then believe it had taken. `color_control: cycle` is unchanged.
- **The card was served with a month of cache headers, and a stale copy said nothing**
  ([#29](https://github.com/dasimon135/ha-rf-fan/issues/29), hit by @elmr91). The file
  was registered with `cache_headers=True`, so Home Assistant served it
  `public, max-age=2678400` — 31 days. The `?v=<version>` on the URL the integration
  loads made that harmless for the integration's own copy, since the URL changes with
  every release; a dashboard resource registered by hand has no such luck, and stays
  frozen for a month whatever is on disk. He upgraded twice and his browser kept
  executing the 1.7.0 card. Now served without cache headers: one conditional request
  per page load, for a file that changes every release.

  The second half of the trap was silence. The card guards its `define()` because it
  can legitimately be loaded twice, but that means the copy that loads **first** wins
  and a defined custom element cannot be replaced — so an old build keeps rendering
  and a release looks like it changed nothing. The new copy now says so in the
  console, naming both versions and where the stale one usually lives.
- **The card's colour row drove the wrong select, and refused clicks anyway**
  ([#29](https://github.com/dasimon135/ha-rf-fan/issues/29), reported by @elmr91).
  Two separate defects behind one symptom. The row was bound to the *assumed
  brightness position* select — nine segments under a thermometer icon on a fan
  configured with five colour positions — because the translation-key match added in
  this release does not always reach the card, and the last-resort fallback took
  whichever select came first. It now also filters on `EntityCategory.CONFIG`, which
  needs no key exposed and is right by construction: a CONFIG entity declares the
  integration's belief and emits nothing, so it can never be the colour row. And
  every segment carried `disabled` whenever the *light* read off — a state the card
  read off the lamp and decided for itself, while the colour select next to it
  already declares the answer. The row now follows the entity instead of guessing:
  available means fully usable whatever the lamp reads, and unavailable means
  disabled, dimmed, and carrying the reason (`title` and `aria-disabled`) rather
  than rendering as usual and swallowing the press. The select does go unavailable
  with the lamp off, and it is right to — @elmr91 checked his remote and its colour
  keys do nothing then either — but a control that ignores you in silence is what
  makes a user go and check. Neither defect is specific to the new position counts.
- **The bundled card could drive the wrong sibling entity** once an entry owned two
  selects or two buttons. It picked "the first select" and "the button that is not a
  timer", so a fan with relative brightness could have its colour row wired to the
  assumed-position select (which emits nothing, so the row looked dead) and its
  "recalibrate colour" button wired to the brightness resync (which walks the lamp
  all the way down). Both are now matched on the registry translation key.
- **Two overlapping walks left the assumed position wrong.** Moving a stepped
  control while a previous move was still emitting interleaved the two, and the
  position ended up describing neither. A second move now cancels the first and
  plans from the frames that actually went on the air. Present since the colour
  cycle was introduced — rare with three colours, routine with ten brightness steps.
- **The colour position was bumped on every light power-on, on remotes that have no
  reason to do it** ([#38](https://github.com/dasimon135/ha-rf-fan/issues/38)). The
  bump models a real property of the reference lamp -- a single colour key that
  cycles, on a fixture that walks forward each time it is powered -- but it fired for
  any entry with colour at all, `color_control: relative` included. Nobody has
  measured a two-key lamp behaving that way. It stayed invisible while a relative
  walk still wrapped, because the spurious steps rolled around and looked like
  ordinary drift; clamping the ends made them accumulate instead, so a handful of
  on/off cycles pinned the assumed position at the coldest end while the lamp had not
  moved. The bump is now gated on `color_control: cycle`, which is the shape it
  describes. Should a `relative` lamp ever be measured advancing on power-on, that
  becomes a capability of its own rather than something inferred.
- **A card that never loaded, and a log that would not say why.** The option
  *Disable automatic dashboard card loading* sits on a config entry, but the card is
  registered once for the whole frontend -- so one fan opting out silences the card
  for every fan. @elmr91 lost it on every dashboard because a single entry, set up
  under an earlier release, still had the box ticked
  ([#29](https://github.com/dasimon135/ha-rf-fan/issues/29)); the frontend showed a
  missing card, and the integration mentioned the opt-out at `INFO` without naming
  anybody. It is now a `WARNING` that lists the fans still holding the option, says
  that the effect is global, and the README says the same in its troubleshooting
  section. The behaviour itself is unchanged: one opt-out still disables the
  auto-load everywhere, which is what a single frontend registration can express.
- **`natural_control`, for remotes whose breeze key selects a mode instead of
  toggling one** ([#34](https://github.com/dasimon135/ha-rf-fan/issues/34), measured
  by @elmr91 over three corrections on `v1.8.0b2`). `has_natural_preset` becomes the
  fourth capability to stop being a boolean, and for the same reason as the other
  three: it could only describe one shape of remote.
  - `toggle` -- what every existing entry is migrated to, and unchanged in every
    respect.
  - `dedicated` -- the key **sets** the preset. Pressing it again does nothing on the
    hardware, so Home Assistant leaves the preset the way the remote does: by
    re-sending the current speed. Until now it pressed the breeze key a second time,
    which meant Home Assistant could put such a fan into the preset and never take it
    out. A received breeze frame now sets the preset rather than flipping it, and any
    speed -- commanded or sniffed from the remote -- clears it.
  - A `dedicated` key is deaf while the fan is stopped, so a preset asked for then is
    recorded and pressed on the next start, after the speed code. The same shape as
    the direction a `per_speed` remote records with the fan off.
  - No code changes name and nothing is relearned; `toggle` and `dedicated` learn the
    same `fan_natural` (and `fan_natural_reverse` on a `per_speed` remote).
- **Setting the brightness switched the lamp on and off**
  ([#41](https://github.com/dasimon135/ha-rf-fan/issues/41), reported by @elmr91 on
  `v1.8.0b5`). Home Assistant sets a brightness through `light.turn_on`, and that
  path transmitted the power key before stepping -- unconditionally. On a remote
  whose only light key is `light_toggle`, every move of the slider flipped the lamp,
  and the walk that followed stepped a lamp that had just gone dark. Neither the card
  nor the stepping was at fault: the native more-info slider did the same, and so did
  a scene.

  The line is between a power command that was **asked for** and one that merely
  **rides along**. Setting a brightness asks for a level, not for the power key, so
  on a lamp already believed lit that key is not sent. Everything else -- a bare
  `light.turn_on`, a `light.turn_off` -- still presses it, whatever the assumed
  state.

  That last part was got wrong first: `v1.8.0b8` withheld the press whenever the
  lamp already read the requested state, in both directions, on the grounds that a
  scene asserting "lights out" should not light a lamp. @elmr91 reported within the
  hour what that cost ([#45](https://github.com/dasimon135/ha-rf-fan/issues/45)):
  pressing OFF on a lamp Home Assistant already believes off is how a person
  **resynchronises** an assumed state -- the lamp is really lit, the press puts it
  out, and the two agree again. Home Assistant gives an `assumed_state` light two
  buttons rather than one toggle for exactly that reason. Restored in `v1.8.0b10`,
  and now the only case held back is the one nobody asked for.

  It hid because the brightness tests counted the stepping frames and ignored what
  went out around them. They now assert the complete sequence.

## [1.7.0] - 2026-08-23

### Fixed

- **The dashboard card broke when the module was loaded twice.** The integration
  registers it through `add_extra_js_url`, and a user may also add it as a Lovelace
  resource — which is the only mechanism the Android companion app loads reliably. The
  second pass hit an unguarded `customElements.define()`, which throws, and the card
  then failed everywhere rather than just once. Both registrations and the
  `window.customCards` entry are now guarded.
- **A toggle action ignored `repeat_count` entirely and always went out once**, so a
  receiver that needs several identical frames before it accepts anything never saw
  `light_toggle` — while `fan_on`, sent `repeat_count` times over the same radio with
  the same code shape, worked. Toggles now honour the configured count, rounded *down
  to the nearest odd value*: a receiver that debounces the burst registers one press
  whatever the count, and one that treats every frame as a press registers a net flip
  only when the count is odd, so an odd count is correct under both. The default
  (`repeat_count: 2`) still transmits once, so nothing changes for existing setups.
  `SINGLE_SHOT_ACTIONS` is renamed `TOGGLE_ACTIONS` and the arithmetic lives in
  `actions.transmit_repeat_count`, next to the rest of the Home-Assistant-free logic.
  ([#15](https://github.com/dasimon135/ha-rf-fan/issues/15))
- **The reference ESPHome gateway published codes it could not replay.** The
  `rc_code` lambda returned `x.code`, which `on_rc_switch` hands over as a 64-bit
  integer — so the event carried the code's *decimal* form (`645080348`), while
  `transmit_rc_switch_raw` reads its input as a bit string, one bit per character.
  Every learned code was therefore replayed as a handful of nonsense bits. The
  gateway now rebuilds the bit string explicitly and emits `<protocol>:<bits>`,
  the shape the README documented all along and the shape the rc_switch dumper
  prints. ([#16](https://github.com/dasimon135/ha-rf-fan/issues/16))
- The frame's bit **length** is dropped by `RCSwitchData` and cannot be recovered
  from the integer, so a code with leading zeros was unrecoverable. It is now
  declared explicitly through the `rc_code_bits` substitution, and the rc_switch
  dumper is left enabled so the value can be read straight off the log.

### Added

- `last_unmatched_code` in the diagnostics, plus a debug log line listing it next
  to every learned code. Following the physical remote is exact string matching;
  when the gateway's code shape changes it stops matching anything and used to do
  so in complete silence, which is indistinguishable from the feature not
  existing. ([#16](https://github.com/dasimon135/ha-rf-fan/issues/16))
- `esphome/rf_fan_example.yaml` now uses ESPHome's built-in `cc1101:` component
  with **separate RX (GDO2) and TX (GDO0) pins**. Sharing one GDO0 pin makes the
  pin mode fight between `remote_receiver`, `remote_transmitter` and the radio
  driver, and on ESP32 that can leave RMT capture permanently deaf — reported
  independently by several users as "the log shows nothing at all, not even
  noise".
- `esphome/rf_fan_radiolib_legacy.yaml` keeps the previous RadioLib single-pin
  configuration for gateways already wired that way (with the same code-shape fix).
- Troubleshooting sections for a remote that updates nothing, and for a code that
  is learned correctly but does not actuate the fan (measuring the real timings
  with `rtl_433 -A` instead of assuming rc_switch protocol 1).

> **Upgrading:** changing the code shape a gateway emits invalidates codes learned
> under the old one — matching is exact string equality. After flashing the updated
> YAML, relearn via **⋮ → Reconfigure → Relearn RF codes**.

Thanks to @elmr91, @Relutzzzu and @Ltek, who diagnosed most of this on the forum.

## [1.6.1] - 2026-07-26

Documentation only; no code change.

### Changed

- The entities table said the sleep timer clears "when the fan is turned off". It
  also clears itself when it elapses — as of 1.6.0 the table documented the bug
  rather than the fix.
- The features list described reconfiguration as capability-only, missing the
  relearn-a-single-code path added in 1.6.0.
- The project structure listed no tests, although `tests/frontend/` has its own
  runner and CI job.
- `.github/copilot-instructions.md` claimed Python 3.12+ (3.14 is required since
  the HA 2026.5 target) and knew nothing about the bundled card, the test layout,
  or the rule that RF codes are opaque strings never to be parsed.

### Added

- A **Troubleshooting** section. The fan reports nothing back, so every state
  shown is dead-reckoned; the diagnostics `runtime` dump is the only way to see
  what the integration currently believes, and nothing pointed at it.

## [1.6.0] - 2026-07-26

Audit pass: every fix below comes with a regression test. The suite goes from 34
to 69 Python tests, plus 11 new tests for the bundled card.

### Fixed

- **Echo suppression is now keyed on the transmitted code** instead of muting all
  RF reception for a second. A press on a *different* remote button right after a
  Home Assistant command is no longer swallowed, and a late echo of our own frame
  can no longer flip the toggle actions (`light_toggle`, `sound_toggle`,
  `fan_reverse`, `fan_natural`) straight back. The window is also armed *before*
  the service call, closing a race where the echo could land first.
- **The sleep-timer sensor now clears itself when the switch-off time is reached.**
  Nothing scheduled a refresh at that moment, so the entity kept publishing a
  timestamp that was already in the past.
- **`fan.turn_on` now applies `preset_mode`.** The service schema accepted it and
  the entity silently dropped it.
- **Disabling a capability removes its entities.** Turning `has_sound`,
  `has_timers` or `has_color_temp` off during a reconfiguration left the registry
  rows behind as permanently unavailable ghosts.
- **The colour select no longer moves its assumed position when nothing was
  transmitted** (unmapped `light_kelvin` code), and a timer button no longer
  records a switch-off time when its code is missing.
- **Setting up without the frontend no longer logs an error with a stack trace.**
  `after_dependencies` only orders the setup, it does not guarantee the frontend
  exists; the card file stays served either way.
- **Card: HTML is escaped.** Entity friendly names are user-editable and were
  interpolated into `innerHTML` verbatim.
- **Card: the version banner matches the shipped build again** (was stuck at
  1.4.1 while the integration was 1.5.0 — misleading precisely when diagnosing a
  stale browser cache).

### Added

- **Light toggle on the `tile` layout.** The light is the other thing you reach for
  on a ceiling fan; it no longer requires opening the popup. Shown only when the
  fan actually has a light, and it lights up amber while the light is on.
- **First tests for the bundled card** (`tests/frontend/`), run by `node --test`
  against a minimal DOM stub — no dependency, no build step, and a new CI job.
- **Diagnostics now carry the assumed state** (`runtime` section: colour
  position, light, sleep timer, number of armed anti-echo windows). The fan
  reports nothing back, so this was the one thing a bug report could not show.
- **Relearning a single code no longer means re-declaring the fan.** Reconfigure
  now opens on a menu: "Relearn RF codes" goes straight to the per-action recap,
  "Change the fan declaration" keeps the previous path. Re-capturing one
  mis-learned button went from four screens to two, and no longer rewrites the
  rest of the entry.
- **Renaming a fan during a reconfiguration now renames the entry.** Only the
  data field changed: the Integrations page kept showing the old title and the
  entry kept its old unique id, so the renamed fan still answered to its former
  identity. A name already used by another fan on the same gateway is refused
  (new `name_already_used` error) instead of creating an indistinguishable pair.
- **Tests for the shipped blueprint**, put through Home Assistant's own blueprint
  schema and then validated as a substituted automation.
- **Duplicate captured codes are rejected.** The repeats of a held button kept
  arriving after the learning flow had moved on, so the same frame was easily
  stored for two actions — which makes the received-frame lookup ambiguous and
  silently unreachable from the remote. Both the guided and the manual flow now
  refuse it (new `duplicate_code` error, translated in en/fr).
- `scripts/run-tests.ps1` / `scripts/run-tests.sh` / `scripts/Dockerfile.tests`:
  run the full Home Assistant suite locally on Windows (HA's runner imports the
  POSIX-only `fcntl`, so it needs a Linux container).
- Tests for the previously uncovered areas: echo suppression, sleep timer,
  registry cleanup, entry migration, card registration.

### Changed

- `ECHO_SUPPRESS_SEC` 1.0 → 2.0 s. Now that suppression is per code, a wider
  window costs far less and covers a slow or congested gateway.
- **The card classifies buttons by their registry `translation_key`** instead of
  guessing from the entity_id. Renaming a timer button's entity_id used to make
  it masquerade as the colour-calibrate button — and fire the wrong RF code. The
  id pattern remains as a fallback for registries that do not expose the key.
- The setup step that picks manual vs guided learning is translated (it showed
  the raw `manual` / `learn` keys; `vol.In` labels are never translated).
- The blueprint uses the current automation syntax (`triggers:` / `trigger:` /
  `actions:` / `action:`). The pre-2024.10 spelling still works, but a shipped
  blueprint gets copied as a template, so it should teach the current form.
- Ruff `target-version` py313 → py314, matching CI and the HA 2026.5 target.
- README: documented the `rc_switch` protocol-1 limitation of the reference
  gateway, the anti-echo trade-off, and the Docker test workflow.

### Known limitation (unchanged)

The reference ESPHome gateway publishes the sniffed frame without `x.protocol`
and replays it with `protocol: 1`. Remotes on `rc_switch` protocols 2–8 learn
fine but do not actuate the fan. Fixing this means changing the firmware contract
and re-learning every code, so it is deliberately left out of this release.

## [1.5.0] - 2026-07-18

Visible transmit failures, gateway repair issue, config entry migration.

## [1.4.0] - 2026-07-17

Tile card layout with tap-to-open popup.

## [1.3.0] - 2026-07-14

Blueprint, sleep timer, card polish, badges, more tests.

## [1.2.1] - 2026-07-14

CI green (hassfest / HACS / pytest).

## [1.2.0] - 2026-07-14

CI, diagnostics, robust learning, compact card.

[1.6.1]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.6.1
[1.6.0]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.6.0
[1.5.0]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.5.0
[1.4.0]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.4.0
[1.3.0]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.3.0
[1.2.1]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.2.1
[1.2.0]: https://github.com/dasimon135/ha-rf-fan/releases/tag/v1.2.0
