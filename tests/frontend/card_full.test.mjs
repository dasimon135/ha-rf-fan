/**
 * The full layout: everyday controls in sight, the rest folded under Settings.
 * See docs/plans/2026-12-25-card-full-layout-design.md.
 *
 * Run with: node --test "tests/frontend/*.test.mjs"
 */

import assert from "node:assert/strict";
import { before, describe, it } from "node:test";

import { loadCard, makeHass, render } from "./dom_stub.mjs";

let RfFanCard;

before(async () => {
  const defined = await loadCard();
  RfFanCard = defined["rf-fan-card"];
});

const FULL = { entity: "fan.x" };
const HOUR = 3600000;
const click = (card, dataset) => card._onClick({ target: { closest: () => ({ dataset }) } });
const folded = (html) => html.slice(html.indexOf('id="rf-settings"'));

/** A device with a sound switch, which `makeHass` does not build. */
function withSound(state, options = {}) {
  const made = makeHass(options);
  made.hass.states["switch.x"] = { state, attributes: { friendly_name: "Sound" } };
  made.hass.entities["switch.x"] = { device_id: "d1", platform: "esphome_rf_fan" };
  return made;
}

describe("everyday controls", () => {
  it("has a power button that says whether the fan runs", () => {
    const { hass, calls } = makeHass();
    const { card, html } = render(RfFanCard, FULL, hass);

    assert.match(html, /<button class="power active" data-act="power"[^>]*aria-pressed="true"/);
    click(card, { act: "power" });
    assert.deepEqual(calls, [{ domain: "fan", service: "toggle", data: { entity_id: "fan.x" } }]);
  });

  it("numbers the speeds and marks only the current one as pressed", () => {
    const { html } = render(RfFanCard, FULL, makeHass().hass);

    assert.match(html, /class="step below" data-speed="1"[^>]*aria-pressed="false">1</);
    assert.match(html, /class="step current" data-speed="2"[^>]*aria-pressed="true">2</);
    assert.match(html, /class="step " data-speed="3"[^>]*aria-pressed="false">3</);
  });

  it("keeps the slider for a fan with more than ten speeds", () => {
    const { hass } = makeHass();
    hass.states["fan.x"].attributes.percentage_step = 100 / 12;
    const { html } = render(RfFanCard, FULL, hass);

    assert.match(html, /data-slider/);
    assert.doesNotMatch(html, /data-speed/);
  });

  it("lights nothing on a stopped fan", () => {
    const { hass } = withSound("off", { fanState: "off", light: "off", direction: "forward", presetMode: "natural" });
    const { html } = render(RfFanCard, FULL, hass);
    const visible = html.slice(0, html.indexOf('id="rf-settings"'));

    assert.doesNotMatch(visible, /class="[^"]*\b(active|current|below)\b/);
  });

  it("gives more than four colours a line of their own", () => {
    const colours = (n) => [
      { id: "select.c", translation_key: "color_temperature", name: "C", state: "1", options: Array.from({ length: n }, (_, i) => `${i + 1}`) },
    ];
    const inline = /class="lamprow">.*<\/button><div class="csegs/;

    assert.match(render(RfFanCard, FULL, makeHass({ light: "on", selects: colours(3) }).hass).html, inline);
    assert.doesNotMatch(render(RfFanCard, FULL, makeHass({ light: "on", selects: colours(8) }).hass).html, inline);
  });
});

describe("Settings", () => {
  it("is folded at first, and says how things are set", () => {
    const { hass } = withSound("off", { direction: "reverse", presetMode: "natural" });
    const { html } = render(RfFanCard, FULL, hass);

    assert.match(html, /aria-expanded="false"/);
    assert.match(html, /class="summary">Reverse · Natural · Sound off</);
    assert.match(html, /id="rf-settings" hidden>/);
    assert.match(folded(html), /data-dir="reverse" aria-pressed="true"/);
  });

  it("opens and closes without calling anything", () => {
    const { hass, calls } = makeHass();
    const { card } = render(RfFanCard, FULL, hass);

    click(card, { act: "settings" });
    assert.match(card._body.innerHTML, /aria-expanded="true"/);
    assert.doesNotMatch(card._body.innerHTML, /id="rf-settings" hidden/);
    click(card, { act: "settings" });
    assert.match(card._body.innerHTML, /id="rf-settings" hidden/);
    assert.deepEqual(calls, []);
  });

  it("stays open when a state changes", () => {
    const { hass } = makeHass({ direction: "forward" });
    const { card } = render(RfFanCard, FULL, hass);
    click(card, { act: "settings" });

    hass.states["fan.x"].attributes.direction = "reverse";
    card.hass = hass;

    assert.match(card._body.innerHTML, /aria-expanded="true"/);
  });

  it("sets the sound to what was asked, rather than flipping it", () => {
    const { hass, calls } = withSound("off");
    const { card } = render(RfFanCard, FULL, hass);
    click(card, { sound: "on" });

    assert.deepEqual(calls, [{ domain: "switch", service: "turn_on", data: { entity_id: "switch.x" } }]);
  });

  it("holds the extra keys and the colour recalibration", () => {
    const { hass, calls } = makeHass({
      light: "on",
      selects: [{ id: "select.c", translation_key: "color_temperature", name: "C", options: ["1", "2"], state: "1" }],
      buttons: [
        { id: "button.mem", translation_key: "extra_1", name: "Memory" },
        { id: "button.cal", translation_key: "recalibrate_color", name: "Recalibrate" },
      ],
    });
    const { card, html } = render(RfFanCard, FULL, hass);

    assert.match(folded(html), /data-extra="button\.mem"/);
    assert.match(folded(html), /data-act="calibrate"/);
    click(card, { act: "calibrate" });
    assert.equal(calls[0].data.entity_id, "button.cal");
  });

  it("is absent when there is nothing to fold", () => {
    const { html } = render(RfFanCard, FULL, makeHass({ supportedFeatures: 1 }).hass);

    assert.doesNotMatch(html, /data-act="settings"/);
  });
});

describe("running timer", () => {
  const TIMERS = [1, 2].map((h) => ({ id: `button.t${h}`, translation_key: "timer", name: `Timer ${h}h` }));
  const end = Date.parse("2026-12-25T23:30:00Z");
  const lit = (sensorChanged, pressed) => {
    const { hass } = makeHass({ buttons: TIMERS, timerEnd: new Date(end).toISOString() });
    hass.states["sensor.x"].last_changed = new Date(sensorChanged).toISOString();
    if (pressed) hass.states["button.t2"].state = new Date(pressed).toISOString();
    return (render(RfFanCard, FULL, hass).html.match(/class="opt active" data-timer="([^"]+)"/) || [])[1];
  };

  it("lights the key from when the switch-off time was set", () => {
    assert.equal(lit(end - 2 * HOUR), "button.t2");
    assert.equal(lit(end - HOUR + 800), "button.t1");
  });

  it("finds it again after a restart, from the last press", () => {
    assert.equal(lit(end - 0.4 * HOUR, end - 2 * HOUR), "button.t2");
  });

  it("lights none rather than guess", () => {
    assert.equal(lit(end - 0.4 * HOUR), undefined);
  });

  it("lights none when no timer runs", () => {
    const { html } = render(RfFanCard, FULL, makeHass({ buttons: TIMERS, timerEnd: "unknown" }).hass);
    assert.doesNotMatch(html, /class="opt active" data-timer/);
  });
});

describe("keyboard", () => {
  it("leaves a real button to the browser, which turns the key into one click", () => {
    const { hass, calls } = makeHass();
    const { card } = render(RfFanCard, FULL, hass);
    const button = { dataset: { act: "power" } };
    card._body.fire("keydown", { key: " ", preventDefault() {}, target: { closest: () => button } });

    assert.deepEqual(calls, []);
  });
});

describe("compact layout", () => {
  it("keeps the look it had", () => {
    const { hass } = withSound("on", { light: "on" });
    const { html } = render(RfFanCard, { ...FULL, layout: "compact" }, hass);

    assert.match(html, /class="chip active amber" data-act="light"/);
    assert.match(html, /class="chip active" data-act="sound"/);
    assert.match(html, /class="seg on" data-speed="1"/);
    assert.doesNotMatch(html, /class="power|data-act="settings"/);
  });
});

describe("chosen lamp colour", () => {
  it("keeps the theme's text colour on the pale tint", () => {
    // The compact layout paints a chosen colour white on the accent. That rule is the
    // more specific one, so the full layout has to state its own text colour.
    const css = render(RfFanCard, FULL, makeHass().hass).card._css();

    assert.match(css, /\.full \.cseg\.active \{ background: var\(--rf-lamp\); color: var\(--primary-text-color\); \}/);
  });
});
