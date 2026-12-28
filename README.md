# RF Fan — Home Assistant integration

[![Release](https://img.shields.io/github/v/release/dasimon135/ha-rf-fan)](https://github.com/dasimon135/ha-rf-fan/releases)
[![Tests](https://github.com/dasimon135/ha-rf-fan/actions/workflows/tests.yml/badge.svg)](https://github.com/dasimon135/ha-rf-fan/actions/workflows/tests.yml)
[![Validate](https://github.com/dasimon135/ha-rf-fan/actions/workflows/validate.yml/badge.svg)](https://github.com/dasimon135/ha-rf-fan/actions/workflows/validate.yml)
[![Marketplace Default](https://img.shields.io/badge/Marketplace-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![License](https://img.shields.io/github/license/dasimon135/ha-rf-fan)](LICENSE)

Put your **RF ceiling or wall fan** into Home Assistant — speed, light,
direction, timers — even though its manufacturer never made an integration for
it. You teach Home Assistant your own remote, one button at a time, and it
replays those buttons for you.

<p align="center">
  <img src="docs/images/card.png" width="460" alt="The bundled RF Fan card: a six-speed fan running at speed 4, with a power button, numbered speeds, the lamp and its colour, 1, 2, 4 and 8 hour timers, and a folded Settings line">
  &nbsp;&nbsp;
  <img src="custom_components/esphome_rf_fan/brand/icon@2x.png" width="120" alt="RF Fan icon">
</p>

## Will this work for me?

**Your fan.** Almost certainly, if it is driven by a 433 MHz remote. This
integration never tries to *understand* your fan's radio protocol — it records
what your remote sends and plays it back unchanged. That is why it is not a
list of supported brands: a Cecotec is the worked example, but Ltek and others
are in use. If your gateway can capture the code, the integration can send it.

**You will have to build a transmitter.** There is no dongle to plug in. You
need an ESP32 board with a CC1101 radio module, flashed with ESPHome — a
handful of parts and an evening. The reference build, wiring included, is in
[Hardware](#hardware-reference-gateway).

**Your fan never answers back.** A remote talks, the fan listens, and nothing
comes back. So Home Assistant shows what it last *told* the fan, not what the
fan is doing. Press the physical remote and the two drift apart until you use
Home Assistant again — unless your gateway can also receive, in which case the
integration follows the physical remote too.

**Teaching it takes about ten minutes** per fan: the setup wizard asks you to
press each button in turn and records what it hears. You only get asked about
the buttons your remote actually has.

## What you get

- **Config flow** — no YAML to write.
- **Two setup methods**: paste already-sniffed codes manually, or **guided learning**
  from remote button presses (via ESPHome events).
- **Declarative capabilities** — you only get asked for the buttons your fan actually
  has:
  - Discrete fan speeds (2–12).
  - Optional light: none / single toggle / separate on & off buttons.
  - Optional dedicated fan "on" button.
  - **Rotation direction**: none / one reverse button / *a separate speed code per
    direction* (for remotes that store winter/summer themselves and emit no
    direction code at all).
  - **Color temperature**: none / one cycling button / *two buttons* (warmer and
    cooler).
  - **Light brightness**: none / *two buttons* (brighter and dimmer).
  - Optional **natural-airflow preset**, in one level or several, and **sound**
    toggle.
  - **Sleep timers**: tick only the durations your remote actually has, out of
    1/2/4/8 h — they are independent, so a remote with off/2/4/8 declares three and
    nothing is missing. A separate **timer-cancel key** can be declared alongside
    them if the remote has one.
  - **Direction-aware off**: on a remote with a speed code per direction, an optional
    `fan_off_reverse` code stops the fan from reverse without leaving the receiver's
    stored direction pointing the wrong way. Leave it blank and `fan_off` is used for
    both, exactly as before.
- **Reconfigure in place** — either relearn a single mis-captured button, or add and
  change capabilities and learn only the new ones, keeping the codes you already
  captured (see below).
- **Assumed state** (`assumed_state`) with dead-reckoning, plus partial state sync when
  the physical remote is used (if the gateway reports received frames).
- **Configurable RF repeat count**.

## Entities

Depending on the declared capabilities, a device exposes:

| Entity | When | Notes |
| --- | --- | --- |
| `fan` | always | discrete speeds; gains `direction` and one or more `natural` presets when enabled |
| `light` | light ≠ none | on/off; gains a dead-reckoned `brightness` when the remote has ± keys |
| `select` "color temperature" | color ≠ none | Warm → Neutral → Cold |
| `button` calibrate | color ≠ none | resyncs the assumed color position — **emits nothing** |
| `select` "assumed brightness position" | brightness = relative | declares where the lamp is — **emits nothing** |
| `button` resync brightness | brightness = relative | walks the lamp down to its lowest step — **does emit** |
| `button` timer | one per declared duration | 1 h / 2 h / 4 h / 8 h, individually optional |
| `button` cancel timer | timer-cancel key declared | **does emit**: calls off the fan's countdown and clears the assumed switch-off time |
| `sensor` sleep timer | at least one timer declared | assumed switch-off time set by the timer buttons (clears itself when it elapses, when the timer is cancelled, or when the fan is turned off) |
| `switch` sound | sound enabled | beep on/off |

### Color temperature (Kelvin)

The integration tracks an **assumed position** (dead-reckoning) whichever shape your
remote has, because the lamp never reports back. To change the color, use the
**"color temperature" dropdown** and pick a value *different* from the one shown —
picking the current value sends nothing. The color only changes visibly when the
light is on.

The two shapes differ in what they can do:

- **One cycling button** — the only direction available is forward, so going from
  Cold back to Warm sends however many presses it takes to come round.
- **Two buttons (warmer / cooler)** — the walk takes whichever way round is shorter,
  and a press on the *physical* remote is followed in both directions.

The **calibrate button never emits RF**: it only tells Home Assistant "the lamp is
now on Warm", to re-align the dropdown if it drifts (set the lamp to Warm physically,
then press it).

### Brightness (remotes with ± keys)

If you declare `light_level: relative`, the light entity gains a real brightness
slider. There is nothing clever behind it: a position is **how many presses up from
the lowest step**, modelled over ten steps, and the integration counts them. Ten is a
starting figure, not a measurement — if the top of your slider never reaches full
brightness, your lamp has more steps than that; if the last presses do nothing, it
has fewer (harmless).

Dead reckoning drifts — someone uses the physical remote out of range of the gateway,
or the lamp was already dimmed before Home Assistant ever saw it. Two ways back, and
they are deliberately different:

| | What it does | Cost |
| --- | --- | --- |
| **"Assumed brightness position"** select | Declares where the lamp is. Emits nothing. | Silent and instant, but only as good as what you tell it. |
| **"Resynchronise brightness"** button | Walks the lamp into its bottom stop (N−1 presses). | Physically true, but audible and slow — and on many remotes stepping below the lowest level switches the lamp off. |

The lamp's own on/off state has a declaration too: the **"Assumed light state"**
select says which state the lamp is in, and sends nothing. On a lamp whose only
light key is a toggle, Home Assistant never presses it towards the state it already
believes: a voice assistant turning off "all the lights" would otherwise light a
lamp that was dark. So when the belief is wrong, either declare the truth with the
select, or press the gateway's own light button to move the lamp itself (the physical
remote will not do: the gateway hears it, so the belief flips along with the lamp).
Remotes with separate on and off keys still send them every time: repeating an
absolute key is harmless and realigns the lamp.

### Direction without a reverse button

Some remotes have no direction code at all: an internal switch selects winter or
summer and the remote then emits a *different set of speed codes* for each. Declare
`direction_control: per_speed` and you will be asked to learn both sets
(`fan_speed_N` and `fan_speed_N_reverse`) — twice the buttons to teach. The natural
airflow key gets the same treatment where the fan has one (`fan_natural` and
`fan_natural_reverse`): the switch is in front of *every* code the remote sends, not
only the speeds.

What you get for it is a direction that is **absolute** rather than guessed. With a
single reverse button, the integration can only flip and hope, because it has no way
to know which way the fan was turning to begin with. Here the code itself carries the
direction: setting it re-sends the current speed from the other set, and one frame
sniffed from the physical remote reports the speed and the direction together.

### Natural airflow that selects instead of toggling

On most remotes the breeze key is a switch: press it to go in, press it again to
come out. On others it behaves like a speed — it **selects** the mode, a second
press changes nothing, and what takes the fan out of it is pressing a speed key.
Same button, same code, opposite meaning for anyone trying to leave.

Declare which one you have with `natural_control`:

| | What a press means | Leaving the preset |
| --- | --- | --- |
| `toggle` | Flips the preset | The same key again |
| `dedicated` | Sets the preset | The current speed, re-sent |

Nothing extra is learned — both shapes use the one `fan_natural` code (plus
`fan_natural_reverse` on a `per_speed` remote). With `dedicated`, choosing a speed
in Home Assistant or on the remote takes the fan out of the preset, because that is
what the hardware does.

One consequence worth knowing: a `dedicated` breeze key is **deaf while the fan is
off** — the mode only exists while it is running. Asking for the preset with the fan
stopped therefore transmits nothing; it is remembered, and pressed for you on the
next start, right after the speed code that gets the fan going.

### Breeze in several levels

Some remotes give the breeze its own scale: *Breeze 1*, *Breeze 2*, *Breeze 3*, each
a key of its own. Set **natural airflow levels** to how many there are and each
becomes a preset mode on the fan entity — `natural 1` … `natural N` beside `normal`
— so the level is something `fan.set_preset_mode` can set, the recorder can graph,
and the card can show as one chip per level.

| | Levels | Codes learned |
| --- | --- | --- |
| One breeze key | `0` | `fan_natural` (+ `fan_natural_reverse`) |
| Breeze 1/2/3 | `3` | `fan_natural_1`…`_3` (+ `fan_natural_1_reverse`…) |

Zero is the default and means the single-key shape, so an existing fan changes
nothing and relearns nothing. Levels need `natural_control: dedicated`: a level is a
value to set, and a key that only flips carries none — the form refuses the pairing
rather than guessing which half you meant.

A speed key still leaves the preset, exactly as it does with one level. On the
remote that prompted this ([#61]) the frames say so on their own: the breeze level
and the speed number are values of the *same* field in the code, so a speed press
overwrites the level rather than sitting beside it.

[#61]: https://github.com/dasimon135/ha-rf-fan/issues/61

### Keys this integration has no concept of

Some remotes carry a button nobody can describe — a memory key, an ioniser, a
"comfort" mode that does something proprietary. There is nothing to model behind
those, and pretending otherwise would be worse than saying so.

Declare how many you have (**Extra buttons**, up to 8) and name them on the step
that follows. Each becomes a Home Assistant button that transmits its code when
pressed, under the name you gave it, and the bundled card shows them as chips at
the bottom.

That is the whole feature. There is no state behind an extra key, assumed or
otherwise: a switch saying "memory on" would display a belief that nothing can
establish and nothing can correct.

**Renaming is free** — the code is stored against a stable index, your label lives
beside it, and nothing is relearned. Reducing the count forgets the *last* key
rather than renumbering the others: a learned code is never reassigned to a
different button.

**A free-form key can still move things this integration tracks.** @elmr91's remote
has a memory key: held for three seconds it *stores* the fan's whole state, pressed
briefly it *recalls* it — speed, light, brightness and colour, all at once. The
integration sends the code and learns nothing back, so after a recall its assumed
state can be wrong in every dimension simultaneously, and nothing about the press
tells it so.

That is not a reason to avoid such a key — two codes, one for store and one for
recall, work perfectly well as two extra buttons. It is a reason to know what
follows: after a recall, either drive the fan once from Home Assistant, or use the
declaration controls ("Assumed light state", "Assumed brightness position", the
colour select) to say where things actually are.

**One thing, or several: that is what decides where a key belongs.** A key that
does exactly one thing — a memory *store*, an ioniser, a beep — changes nothing
this integration tracks, and can be exposed to voice assistants and used in scenes
like any other button. A key that walks the fan through states it never reports
back, a memory *recall* being the clearest case, should stay off both: everything
downstream will act on an assumed state that no longer holds, with nothing in the
press to say so. Leave it unexposed and out of your scenes, and it stays exactly
where it is useful — one button, pressed by a person who can see the fan. The line
is not "extra keys are risky", it is "a key that changes what the integration
tracks leaves it wrong".

Anything Home Assistant *does* have a concept of stays typed — speed, direction,
colour, brightness, the airflow preset. A typed entity works in scenes, in voice
assistants and in every native card; a labelled button works only for a human
reading the label. This layer is for what is left, not a replacement for the rest.

## Requirements

- Home Assistant **2026.5+**.
- An ESPHome node exposing a `transmit_rf_fan` service (see the ESPHome contract below).
- An RF transmitter supported by ESPHome (e.g. a CC1101 module).
- Ideally an RF receiver too, for guided learning and physical-remote state sync.

## Hardware (reference gateway)

The reference gateway is an **ESP32** DevKit with a **CC1101** 433 MHz transceiver,
flashed with ESPHome. Any ESPHome-supported RF transmitter works — this is just the
setup used to build and test the integration.

> ⚠️ The CC1101 is a **3.3 V** module — do not power it from 5 V.

| CC1101 | ESP32 |
| --- | --- |
| VCC | 3V3 |
| GND | GND |
| SCK | GPIO18 |
| MOSI (SI) | GPIO23 |
| MISO (SO) | GPIO19 |
| CSN (CS) | GPIO5 |
| GDO0 | GPIO4 — transmit data |
| GDO2 | GPIO13 — receive data |

The radio is driven by ESPHome's built-in
[`cc1101`](https://esphome.io/components/cc1101.html) component at 433.92 MHz, with
**separate RX and TX pins**. Wiring both onto GDO0 also works, but that single pin has
to be re-moded on every RX/TX switch, and on ESP32 that can leave `remote_receiver`
permanently deaf — no decoded frames, not even background noise. If your gateway hears
nothing at all, this is the first thing to rule out; a config for that older single-pin
scheme is kept in
[esphome/rf_fan_radiolib_legacy.yaml](esphome/rf_fan_radiolib_legacy.yaml). Despite
its name it no longer uses RadioLib, which stopped compiling with current ESPHome: it
runs on the same built-in `cc1101` component, on one pin.
A 433 MHz antenna is required — it connects to the **CC1101 module** (the ESP32 has no
radio): solder a ~17.3 cm wire (quarter-wave for 433.92 MHz) to the **ANT** pad, unless
your module already has a spring antenna or an SMA connector. A full working config is in
[esphome/rf_fan_example.yaml](esphome/rf_fan_example.yaml). RX can be noisy depending on
the local 433 MHz environment; TX is reliable.

## Installation

**From the Marketplace (HACS before Home Assistant 2026.11), recommended.** RF Fan
is listed there by default:

1. In **Settings → Marketplace**, search for **RF Fan** and install the one by `dasimon135`
   (`clevrdavid/rf_fan` is a different integration)
2. Restart Home Assistant
3. Add the **RF Fan** integration and follow the config flow

This button opens the right Marketplace page on your own Home Assistant:

[![Open the RF Fan repository in the Home Assistant Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dasimon135&repository=ha-rf-fan&category=integration)

If the search does not find it (a list not yet refreshed, for example),
add the repository by hand as a fallback:

1. Add this repository as a **custom repository** of type `Integration`.
2. Install **RF Fan**.
3. Restart Home Assistant.
4. Add the **RF Fan** integration and follow the config flow.

### Upgrading from 1.x

In 2.0.0 the integration's domain changed from `rf_fan` to `esphome_rf_fan`:
another integration in the Marketplace already uses `rf_fan`, and the two
would install into the same folder. Your fans come over with their learned codes,
options, devices and entity IDs, so nothing is relearned and automations keep
working. It takes two restarts:

1. Update **RF Fan** in the Marketplace and restart Home Assistant. Your fans keep running
   on the old version for now: the Marketplace installs the new one beside it, in
   `custom_components/esphome_rf_fan/`, and leaves `custom_components/rf_fan/`
   in place.
2. Delete the `custom_components/rf_fan/` folder yourself (with the File editor
   add-on, a Samba share or SSH), then restart Home Assistant. Do not use
   **Remove** in the Marketplace for this: it deletes the new version,
   `custom_components/esphome_rf_fan/`, not the old one. The
   integration never deletes that folder for you: `clevrdavid/rf_fan` installs
   into the same one. Until it is gone, **Add integration → RF Fan** only shows
   this step again, and nothing is brought over.
3. Go to **Settings → Devices & services → Add integration → RF Fan**. It lists
   your fans and offers to bring them over: accept.

If you enabled debug logging, the logger is now `custom_components.esphome_rf_fan`.

## Dashboard card (bundled)

The integration ships an **animated Lovelace card** — no separate install or resource
to register. On a dashboard, add a card and pick **RF Fan Card** from the picker, or
use YAML:

```yaml
type: custom:rf-fan-card
entity: fan.your_fan
```

`entity` (a `fan.*`) is the only required field. The card walks up to that fan's
device and auto-discovers the sibling entities (light, colour-temperature select,
sound switch, timer/calibrate buttons), showing only the controls that exist. The fan
blades spin at a speed-proportional rate, and it follows your Home Assistant theme.

Power, speed, lamp, lamp colour and timers are always in sight. Direction, airflow,
sound, extra keys and the colour recalibration are folded under **Settings**, whose
line says how they are set. The colour buttons appear once the lamp is on.

Optional fields: `name` (override the title), `layout`, and entity overrides
(`light_entity`, `color_entity`, `sound_entity`) if auto-discovery picks the wrong one.
All fields are editable from the card's visual editor. **Long-press the fan** or
the power button to open its more-info dialog. When a sleep timer is running, the card
shows the switch-off time and keeps the matching timer button lit.

`layout` takes one of:

| Value | What you get |
| --- | --- |
| `full` (default) | Everything: power, speed, light, colour, timers, and the rest under **Settings** |
| `compact` | Reduced: fan, speed and light/sound only |
| `tile` | One row aligned with HA's native tiles: power dot, name/state, light toggle, speed − / + |

<p align="center">
  <img src="docs/images/card-tile.png" width="460" alt="The tile layout: one row with the fan's name, Speed 4/6 and Natural, a light button and minus and plus buttons">
</p>

On the `tile` layout the light toggle only appears when the fan actually has a light,
and tapping the name opens the full card in a popup — set `tile_tap: more-info` to get
Home Assistant's native more-info dialog instead.

The tile's second line reads like `Speed 3/6 · Natural · until 22:30`: the airflow
preset appears when it is not `normal`, and the time a running sleep timer switches
the fan off. A stopped fan just reads `Off`.

**Long press the light button** (tile or full layout) when the lamp is not in the state Home
Assistant believes, which happens with a lamp that has only a toggle key: someone
used the remote out of range of the gateway, or the lamp was on before Home
Assistant ever saw it. The long press tells Home Assistant the lamp is in the other
state and sends nothing; a short press still sends the code. It sets the *Assumed
light state* select, which an automation can set too.

**Theming.** The card is a real `ha-card` and follows your theme's card surface, text
and accent. A theme can also set (without the leading dashes): `rf-fan-accent`
(active controls and hover borders — falls back to `primary-color`), `rf-fan-light`
(the light button and the amber chip), `rf-fan-tint-low` and `rf-fan-tint-high`
(the first and last segment of a multi-colour light).

An example automation **blueprint** (control the fan by temperature) is in
[`blueprints/automation/rf_fan/`](blueprints/automation/rf_fan/).

### The card looks like it did not update

The console prints a banner — `RF-FAN-CARD v1.8.1` — as the card registers itself,
and that is the build you are actually looking at, whatever the integration reports.
It is printed *after* the registration, so a banner also means the file finished
loading rather than merely starting to. If it names an
older version after an upgrade, a stale copy is being served, and it is almost
always a **dashboard resource you registered by hand**: the integration loads the
card on its own, so a leftover manual entry is a second copy under a second URL.

Whichever copy loads first wins. A custom element cannot be replaced once defined,
so the old build keeps rendering and the new one can only say so — which it does,
naming both versions in the console.

Remove the resource under **Settings → Dashboards → ⋮ → Resources**, or bump its
`?v=` suffix, then hard-reload (and clear the app cache on the companion app).

### How the card is loaded

The integration registers the card as a **Lovelace resource** — the same mechanism
the Marketplace uses for every custom card it installs. That matters for one reason: Lovelace
loads its own resources and *waits* for them before rendering a card, so the card
is always defined by the time your dashboard draws it.

You do not need to add a resource by hand, and if you already have one pointing at
`/rf_fan_frontend/rf-fan-card.js` it is adopted rather than duplicated: its URL is
moved to the current version on every upgrade. Removing the last RF Fan takes the
resource with it.

Where a resource cannot be created — a Lovelace configuration in YAML mode, whose
resource list is your file and not the integration's to write — the card falls back
to the frontend's module list, which is how it was loaded before.

### Disabling automatic card loading

The card is auto-loaded for the whole frontend when the integration starts. If you
prefer to manage the dashboard resource yourself (or not load the card at all),
enable **Disable automatic dashboard card loading** in the integration options
(**Settings → Devices & services → RF Fan → Configure**) and restart Home
Assistant. The setting is global: enabling it on any RF fan entry disables the
auto-load for all of them.

**If the card does not load at all**, this is the first thing to check, and with
several fans it is easy to miss: the checkbox lives on each fan but silences the
card for every one of them, so a box ticked on a fan you set up months ago is
enough. The integration says so at startup — search the log for `RF Fan: the
bundled card will NOT load` and it names the fans still holding the option. Clear
it on all of them and restart.

The card file remains served at `/rf_fan_frontend/rf-fan-card.js`, so you can
still register it manually under **Settings → Dashboards → ⋮ → Resources** (type
*JavaScript module*). Add a `?v=<version>` query suffix and bump it after updates:
the file itself is served without long-lived cache headers, but a proxy or a
service worker in front of Home Assistant can still hold a copy. If automatic
registration ever fails, the integration logs an error at startup and this manual
route works as a fallback.

## Reconfiguring an existing fan

To add a capability (or fix a captured code) later, open the integration entry and use
**⋮ → Reconfigure** (on the *RF Fan* integration card, not the device page):

You land on a menu with four paths:

**Relearn RF codes** — for a button that was mis-captured. Goes straight to the review
screen: tick the action(s) to re-capture and learn them again. Nothing else is touched.

**Change the fan declaration** — for adding or removing a capability:

1. Re-declare the capabilities (existing values are pre-filled) and enable the new ones.
2. On the review screen you see what will be **learned** (newly required buttons),
   **kept** (existing codes — tick a box to re-learn one), and **removed**.
3. Choose learning or manual entry; only the delta is asked for.

**Export the declaration** and **Replace with a pasted declaration**: see
[A fan's declaration as one file](#a-fans-declaration-as-one-file) below.

Either way the entry reloads in place — your dashboards and automations keep working.
Renaming the fan here also renames the entry itself; a name already used by another fan
on the same gateway is refused.

> A full Home Assistant **restart** is required after updating the integration so the
> new config-flow steps load.

## A fan's declaration as one file

Everything that describes a fan and its remote (speed count, capabilities, the names of
its extra keys, the repeat count and every learned code) can be copied out as one YAML
document, and a fan can be created or replaced from one. It serves three purposes: setting
up a second fan with the same remote, keeping a backup before you relearn something, and
sharing a known-good declaration with other owners of the same remote.

- **Export**: **⋮ → Reconfigure → Export the declaration** shows the document. Copy it;
  submitting closes the window and changes nothing.
- **New fan**: **Add integration → RF Fan → Paste a declaration**. Choose your gateway,
  optionally type a name (the document's name is used otherwise), and paste.
- **Existing fan**: **⋮ → Reconfigure → Replace with a pasted declaration**. Capabilities
  and codes are replaced by the document's; the fan keeps its name and gateway.

```yaml
format: 1
name: Living room fan
speed_count: 3
light_control: toggle
has_fan_on: false
direction_control: toggle
natural_control: none
natural_levels: 0
color_control: none
color_temp_steps: 3
light_level: none
light_level_steps: 10
timer_hours:
- 2
- 4
has_timer_off: false
has_sound: false
extra_count: 0
repeat_count: 3
codes:
  fan_off: '5592371'
  fan_speed_1: '5592380'
  ...
```

The document never contains the gateway: that belongs to one installation, and leaving it
out is what makes the file shareable. A document you write by hand needs only
`format: 1`; any other key left out takes the value the declaration form starts with.

Codes the document lacks are asked for afterwards, through the usual choice between
learning and manual entry, and only for those keys. A shared file from a remote without a
timer key still sets up everything else.

A document is checked against the same rules as the form, and nothing is changed unless
it passes. The error names the offending key: a misspelt key, a value the form does not
offer, a code for a key the declaration does not have, a code used twice, or a code that
is not quoted text. That last rule exists because YAML reads an unquoted `0123` as the
number 83, which would make the remote send the wrong frame. Exported documents always
quote their codes.

## ESPHome contract

The ESPHome node must expose a Home Assistant service named `transmit_rf_fan` with:

- `action` — logical action name (`fan_speed_1`, `light_toggle`, `timer_2h`, …).
- `code` — the RF frame as an opaque string (raw CSV timings such as
  `raw:150,-5839,1144,-370,…`, or a `<protocol>:<bits>` rc_switch code).
- `repeat_count` — number of RF repeats.

For guided learning and physical-remote sync, the node should also fire the
`esphome.rf_fan_received` event with `device` and `code` fields. A complete, working
example is in [esphome/rf_fan_example.yaml](esphome/rf_fan_example.yaml).

### Code shape (rc_switch gateways)

The integration never parses a code — it stores what the gateway reported and hands the
same string back. So the *only* hard requirement is that the two directions agree, and
that whatever the gateway emits is something `transmit_rc_switch_raw` can replay.

That rules out the obvious shortcut. `on_rc_switch` hands the lambda `x.code` as a
64-bit **integer**, so returning it directly yields its decimal representation
(`645080348`); `transmit_rc_switch_raw` reads its input as a *bit string*, one bit per
character, and would send nine bits of nonsense. The example YAML therefore rebuilds the
bit string explicitly and prefixes the protocol number:

```text
1:000100110101000110100011
^ protocol
  ^ bits, most significant first
```

`RCSwitchData` also drops the frame's bit **length**, and it cannot be recovered from the
integer (leading zeros are lost). It has to be declared in the YAML, via the
`rc_code_bits` substitution, and it has to be exact — `transmit_rc_switch_raw` takes the
frame length from the number of characters you give it, so a code padded to 32 bits is
transmitted as a 32-bit frame and the fan ignores it.

Both values are printed by the rc_switch dumper, which the example YAML leaves enabled:

```text
Received RCSwitch Raw: protocol=1 data='000100110101000110100011'
                                ^ rc_protocol   ^ 24 characters = rc_code_bits
```

> Changing the shape a gateway emits **invalidates every code already learned**: matching
> is exact string equality. Relearn them (**⋮ → Reconfigure → Relearn RF codes**) after
> touching `rc_code_bits`, `rc_protocol`, or the `rc_code` lambda.

### Raw-timings gateways (remotes rc_switch cannot decode)

rc_switch only understands fixed-sync PWM protocols. A remote using another
modulation — Manchester/biphase, and several manufacturer schemes — produces no
`on_rc_switch` event at all: the log shows `remote.raw` timing dumps and never a
`Received RCSwitch Raw:` line, so Home Assistant is never told about the frame.

For those, [esphome/rf_fan_raw_gateway.yaml](esphome/rf_fan_raw_gateway.yaml) captures
the frame's raw transitions and replays them verbatim:

```text
raw:150,-5839,1144,-370,1148,-367,…
```

signed microseconds, positive for a mark, negative for a space. The integration is
unaffected — a code is an opaque string either way.

> **Following the physical remote works when the gateway hears it well.** Raw frames
> jitter by a few microseconds between presses, so the integration compares their shape
> (which pulses are long, which are short) with the learned codes instead of the exact
> numbers. A frame must match a learned one from end to end, so a press received too
> damaged is missed rather than mistaken for another key. A missed press leaves a toggle
> (light, sound, direction) out of step: place the gateway where it receives the remote
> reliably. If rc_switch decodes your remote, the standard gateway is still the simpler
> choice.

The raw gateway also rate-limits what it publishes (`rx_min_interval_ms`) and ignores
bursts shorter than `min_transitions`. A remote repeats its frame for as long as the
button is held, and one API call per repeat is enough to fill the ESPHome queue —
`Action request dropped, TCP buffer full` in the log is that, not a crash.

## Project structure

```text
custom_components/esphome_rf_fan/
  __init__.py        actions.py       config_flow.py   const.py
  data.py            diagnostics.py   entity.py        manifest.json
  raw_code.py
  fan.py             light.py         select.py        sensor.py
  button.py          switch.py
  strings.json       translations/{en,fr}.json
  brand/             icon.png  icon@2x.png  logo.png
  frontend/          rf-fan-card.js   (bundled dashboard card)
blueprints/automation/rf_fan/
  fan_temperature_control.yaml
esphome/
  rf_fan_example.yaml          native cc1101:, separate RX/TX pins (recommended)
  rf_fan_radiolib_legacy.yaml  native cc1101:, single shared GDO0 (legacy wiring)
scripts/
  Dockerfile.tests   run-tests.ps1    run-tests.sh
tests/
  test_actions.py    (pure logic, runs anywhere — no Home Assistant needed)
  test_*.py          (entities, config flow, diagnostics, blueprint — need phcc)
  ha_helpers.py      (shared fixtures for the phcc tests)
  frontend/          card tests, run by `node --test` against a DOM stub
```

## Brand icon

The integration ships its own icon/logo in
[`custom_components/esphome_rf_fan/brand/`](custom_components/esphome_rf_fan/brand/). Since Home
Assistant 2026.3, custom integrations serve local brand images directly (they take
priority over the brands CDN), so no submission to `home-assistant/brands` is needed.
Supported files: `icon.png` / `icon@2x.png` / `logo.png` (+ optional
`dark_icon.png` / `dark_logo.png`).

## Known limitations

- No generic rolling-code support.
- No native RF acknowledgement — state is assumed, not confirmed.
- The protocols that actually work depend on what your ESPHome gateway can sniff and
  replay correctly.
- **The reference gateway replays on one fixed rc_switch protocol and bit width.** Both
  are substitutions (`rc_protocol`, `rc_code_bits`) rather than a per-code property, so a
  single gateway cannot serve two remotes of different geometry. Fans whose timings match
  none of the eight built-in rc_switch protocols need an inline `protocol:` block with
  measured `pulse_length` / `sync` / `zero` / `one` values — see
  [Troubleshooting](#troubleshooting). A remote rc_switch cannot decode at all is served
  by the [raw-timings gateway](#raw-timings-gateways-remotes-rc_switch-cannot-decode),
  where following the physical remote depends on good reception.
- **No rolling or incrementing codes.** One action maps to exactly one code, and two
  actions may not share one. A remote whose frame changes on every press (a counter, or
  a rotating suffix) cannot be learned.
- A physical press of the very button Home Assistant just triggered is ignored for
  `ECHO_SUPPRESS_SEC` (see `const.py`) — that window is what discards the gateway's echo
  of our own transmission. Pressing any *other* button is honoured immediately.

## Troubleshooting

The fan never reports anything back, so every state you see is dead-reckoned from the
commands sent. When it drifts, **Settings → Devices & services → RF Fan → ⋮ → Download
diagnostics** dumps what the integration currently believes, under `runtime`:

| Field | Meaning |
| --- | --- |
| `kelvin_position` / `colour` | assumed position in the colour cycle |
| `light_on` | assumed light state (`null` until a command or a sniffed frame settles it) |
| `timer_ends_at` | assumed switch-off time, or `null` |
| `armed_echo_codes` | codes whose echo window is still open — a remote press of one of those is being discarded on purpose |
| `last_unmatched_code` | the last sniffed frame that matched no learned code — see below |

### The physical remote does not update anything

Following the remote compares the sniffed code with the learned ones (exactly, or by
the shape of the frame for `raw:` codes), so it fails silently and completely when the two are shaped differently. Compare
`last_unmatched_code` in the diagnostics against the `codes` listed above it:

- **`null` while pressing the remote** — nothing is reaching Home Assistant. Confirm the
  `esphome.rf_fan_received` event actually fires (Developer Tools → Events), then that
  its `device` field matches the gateway this entry was set up against.
- **A code that looks nothing like the learned ones** (decimal vs `1:0011…`, or a
  different number of bits) — the gateway YAML changed since those codes were learned.
  Relearn them.
- **A code that differs from a learned one by one bit or a leading zero** — `rc_code_bits`
  is wrong. Read the true width off the `dump: rc_switch` log line and relearn.

Enabling debug logging for `custom_components.esphome_rf_fan` prints the same comparison
(unmatched code plus every learned code) on each newly unrecognised frame.

### The fan ignores a code that was learned correctly

The bits are right and the *timings* are wrong. This is the most common failure after a
successful capture, and the reason it is confusing is worth stating plainly:

> **That the gateway decodes your remote does not mean it can replay to your fan.**
> The receiver is configured with `tolerance: 50%`, so it happily reports
> `protocol=6` for a remote whose pulses are 25 % off protocol 6's nominal timings.
> Your fan has no such tolerance. Reception proves the *shape* of the code, never the
> numbers.

So `rc_protocol: "6"` in the YAML means "transmit using protocol 6's **stock** timings",
which may be nothing like what your remote actually emits. Measure, then replace the
protocol number with an inline block.

Capture the original with `rtl_433 -A`, which prints the pulse/gap breakdown, or read the
durations out of a `remote_receiver` raw dump. Then take **the row of the protocol your
log names** — the number after `protocol=` in `Received RCSwitch Raw:` — and change only
`pulse_length`:

| `protocol=` | `sync` | `zero` | `one` | `inverted` | stock `pulse_length` |
|---|---|---|---|---|---|
| 1 | `[1, 31]` | `[1, 3]` | `[3, 1]` | `false` | 350 |
| 2 | `[1, 10]` | `[1, 2]` | `[2, 1]` | `false` | 650 |
| 3 | `[30, 71]` | `[4, 11]` | `[9, 6]` | `false` | 100 |
| 4 | `[1, 6]` | `[1, 3]` | `[3, 1]` | `false` | 380 |
| 5 | `[6, 14]` | `[1, 2]` | `[2, 1]` | `false` | 500 |
| 6 | `[23, 1]` | `[1, 2]` | `[2, 1]` | **`true`** | 450 |
| 7 | `[2, 62]` | `[1, 6]` | `[6, 1]` | `false` | 150 |
| 8 | `[1, 10]` | `[1, 5]` | `[1, 1]` | `false` | 250 |

`sync`, `zero` and `one` are multiples of `pulse_length`. Set `pulse_length` to the short
pulse you measured (rtl_433's `short_width`); protocol 3 is the one exception, where the
short pulse is four units, so divide your measurement by 4. If you measured the sync gap
as well, use your own `sync`; otherwise keep the row's.

For protocol 1, a remote measured at 396 µs gives:

```yaml
protocol:
  pulse_length: 396
  sync: [1, 31]
  zero: [1, 3]
  one: [3, 1]
  inverted: false
```

These happen to be ESPHome's defaults for an inline block, so for protocol 1 alone
`pulse_length:` is enough. **For every other protocol, write all five lines**: an omitted
key silently falls back to protocol 1's value.

**Never copy another protocol's row** — not the one in the example YAML's comment, not the
worked example below. Different ratios, or a different `inverted:`, and the frame goes
out in a shape your fan does not know.

**`inverted:` is the half everybody forgets.** It selects whether a bit is
*pulse-then-gap* (`false`) or *gap-then-pulse* (`true`). Get it wrong and every frame goes
out inside out: bit-perfect, correctly timed, and ignored by the fan. Nothing in the
receive log warns you, because receiving never exercises it. Only protocol 6 is inverted.

The table is ESPHome's own
([`remote_base/rc_switch_protocol.h`](https://github.com/esphome/esphome/blob/dev/esphome/components/remote_base/rc_switch_protocol.h)),
divided by each protocol's unit: protocol 6 is declared
`{10350, 450, 450, 900, 900, 450, true}`, which is `[23, 1]`, `[1, 2]`, `[2, 1]` at 450 µs
with `inverted: true`. Checked against ESPHome 2026.6.2 and the `dev` branch on
2026-09-18.

<details>
<summary>Worked example: a 9-speed Hampton Bay remote (issue #59)</summary>

The gateway logged `protocol=6` and every replay was ignored. Two things were wrong at
once, and each alone was enough to break it:

- the remote's real unit is **335 µs**, not protocol 6's nominal 450 — measured over
  1734 durations, which landed on 335 and 666 (ratio 1.99). Only `tolerance: 50%` on the
  receiver made it decode at all;
- the transmit block said `inverted: false`, while protocol 6 is `inverted: true`.

The fix keeps protocol 6's bit ratios and flag with the measured unit. The sync became
`[31, 1]` instead of the row's `[23, 1]` because it was measured too: 31 × 335 µs is the
same ~10.4 ms gap as protocol 6's stock 10 350 µs.

```yaml
protocol:
  pulse_length: 335
  sync: [31, 1]
  zero: [1, 2]
  one: [2, 1]
  inverted: true
```

Confirmed on the reporter's hardware.
</details>

### The light key changes the fan speed

Pressing the light from Home Assistant also moves the blades — or stops them — while
the same key on the physical remote leaves the fan alone.

On some remotes the light and dim keys are not frames of their own. The frame carries
the **current speed** in a field of its own, and the remote fills that field with
whatever is running, so its light command never disturbs the fan. What you captured is
therefore *light plus the speed that happened to be running at capture time*, and this
integration replays a code exactly as it was learned — that speed included. Capture the
light key with the fan off and it carries speed 0: every light toggle from Home
Assistant now stops the fan.

**The fix is a code you write yourself.** Put a value in the speed field that the fan
has no speed for. A receiver that reads the light bit and ignores an unknown speed then
toggles the light without touching the blades. Nothing else is relearned: the manual
form checks only that a code is present and that no two actions share one
(`actions.py:247-282`), so a hand-built string is as valid as a captured one.

Worked example — the Hampton Bay 9-speed of
[#59](https://github.com/dasimon135/ha-rf-fan/issues/59), 26 bits:

| | prefix (16) | speed (4) | key (6) |
| --- | --- | --- | --- |
| Speed 0, forward | `0101111000000010` | `0000` | `010000` |
| Speed 5, forward | `0101111000000010` | `0101` | `010000` |
| Light, captured with the fan off | `0101111000000010` | `0000` | `100100` |
| **Light, rebuilt** | `0101111000000010` | **`1111`** | `100100` |

The last row is what goes in the light key: `01011110000000101111100100`. Speeds use
0–9 (`0000`–`1001`) and the breeze levels 11–13, so `1111` is a value that remote never
sends. Dim up and dim down are the same edit, each keeping its own key field.

To find the fields on your own remote, line up the codes you captured: the bits that
change from one speed to the next are the speed field, the ones that change between a
speed and the light key are the key field, and what never changes at all is the prefix.

**It is a bet on the firmware, so bench it.** A receiver may equally ignore the frame
outright, or act on the unknown value. Test it against a running fan before keeping it —
and note that a *real* speed 0 in that field is not the neutral choice it looks like, it
is the stop command.

Found and solved on his own hardware by @Ltek, who went on to build
[a card](https://github.com/Ltek/rf-fan-card) that rebuilds those frames as it sends
them.

### The fan obeys Developer Tools but ignores the dashboard

**Raise the repeat count** under **Configure** — the *RF Transmission Options* screen on
the integration entry, which is not the **Reconfigure** menu that relearns codes. This is
the same code, correctly timed, simply not repeated enough — and it is invisible, because
nothing here is ever confirmed by the fan, so a burst that falls on deaf ears produces no
error anywhere.

Some receivers ignore a frame that is bit-perfect but sent fewer times than the original
remote sends it, and the threshold differs **between keys on one remote**: on the first
remote anyone measured, the light obeyed a short burst while the speeds needed three
frames (#59).

The integration sends each frame `repeat_count` times, **default 3**. One subtlety if
you tune it: a *toggle* action (light, sound, reverse, natural, any free-form key) is
rounded **down to the nearest odd number**, so that the fan ends up flipped exactly once
whichever way its receiver counts a burst. A configured `4` therefore sends four frames
for a speed and three for a toggle — and a configured `2` sends a single frame for every
toggle, which is why the default is not 2.

### Every command beeps twice, and the light blinks before it settles

**Lower the repeat count to 1**, on the same *RF Transmission Options* screen. This is the
mirror image of the section above, and it is what a **raw-timings gateway** does to a
remote that repeats itself.

An rc_switch code is one frame, so repeating it is how you match what the remote sends. A
raw code is not: `idle: 12ms` is set long enough to capture a press *whole*, so whatever
the remote repeats within that press is already inside the code. Measured on a Cecotec
ceiling fan, one learned code is 241 timings — four frames, 6 ms apart, one press. Sent
three times it is three presses, and the fan says so: it beeps for each, and a toggled
light goes on, off, on before landing where you asked.

Relearning does not help here, because the code is right. Reported by @sebcaps on
[#78](https://github.com/dasimon135/ha-rf-fan/issues/78).

A drifted colour position is resynced with the **calibrate** button (it emits nothing, it
just resets the assumption to Warm). A button that was mis-captured is fixed with
**⋮ → Reconfigure → Relearn RF codes**.

## Support

Open an issue here for anything about this integration — a bug, a question, or a
feature request. Forum threads are for general discussion and user-to-user help;
nothing raised there is tracked, and it can be lost. An issue cannot.

Before you open one, read [Known limitations](#known-limitations) and
[Troubleshooting](#troubleshooting). This integration replays codes it cannot
verify, so a good share of reported problems are documented behaviour rather
than defects.

To get a useful answer on the first exchange, include:

- your Home Assistant version and the version of this integration;
- the gateway — board and CC1101 module, ESPHome version — and the fan or remote
  model with its frequency;
- the diagnostics download (Settings → Devices & services → RF Fan → **⋮** →
  *Download diagnostics*), which dumps what the integration currently believes;
- a debug log, plus what you did, what you expected, and what happened instead.

### Staying informed

New versions are announced here first. A short note may follow in the forum
thread, but this page is the only complete record. To hear about one:

- **the Marketplace already offers you the update**, release notes included — nothing to do;
- subscribe to `https://github.com/dasimon135/ha-rf-fan/releases.atom` in any RSS
  reader, or inside Home Assistant through the `feedreader` integration;
- or use **Watch → Custom → Releases** on this repository.

### How replies are written

Some triage replies here are drafted by an agent that reads this repository's
README and source, then posts a single comment — an answer, a request for the
missing information, or a diagnosis. Those comments say so on their last line.

Three things that never happen:

- **No reply is posted without me running it.** Nothing is triggered
  automatically by opening an issue. I start each triage myself and read what
  goes out.
- **The agent never changes code.** No commits, no branches, no pull requests.
  A proposed fix appears as a diff inside the comment and nothing more.
- **Nothing is posted anywhere by a tool.** On
  [community.home-assistant.io](https://community.home-assistant.io), on the
  HACF forum and everywhere else, every reply is posted by me, in my own name,
  after I have read it. The agent has no account there and never sends a word.

If a triage reply is wrong or misses the point, say so in the thread. I read
every issue myself and I would rather know.

## Development

The pure logic tests (`tests/test_actions.py`) run anywhere:

```bash
python -m pytest tests/test_actions.py -q
```

Everything else needs a Home Assistant test environment
(`pytest-homeassistant-custom-component`). Those modules skip themselves cleanly when it
is unavailable, so the pure suite never breaks — but they are most of the coverage, so
run the full suite before pushing. Home Assistant's runner imports the POSIX-only
`fcntl`, so on Windows it has to go through Docker:

```powershell
.\scripts\run-tests.ps1            # whole suite, same image as CI
.\scripts\run-tests.ps1 tests/test_echo_suppression.py -q
.\scripts\run-tests.ps1 -Rebuild   # after editing requirements-test.txt
```

```bash
sh scripts/run-tests.sh            # same thing from a POSIX shell
```

On Linux/macOS a plain `pip install -r requirements-test.txt && python -m pytest tests/`
works too.

The bundled card has its own tests. They need no dependency and no build step — the card
is rendered against a minimal DOM stub by node's built-in runner:

```bash
node --test "tests/frontend/*.test.mjs"
```

CI runs all three (ruff, pytest, card) on every push and pull request.

## License

See [LICENSE](LICENSE).
