/**
 * RF Fan Card — a custom Lovelace card shipped with the `esphome_rf_fan` integration.
 *
 * Usage:
 *   type: custom:rf-fan-card
 *   entity: fan.your_fan        # only required field
 *
 * It walks up to the fan's device and auto-discovers the sibling entities
 * (light, colour-temperature select, sound switch, timer buttons, colour
 * calibrate button), showing only the controls that actually exist.
 */

// Keep in step with manifest.json: the integration cache-busts the card with the
// manifest version, so a mismatch here makes the console banner lie about which
// build the browser actually loaded — exactly when you are chasing a stale cache.
const VERSION = "2.3.0";

// Everything interpolated into innerHTML goes through this: entity names are
// user-editable, so an unescaped `<` in a friendly name would break the markup.
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

// "1h", "2 h", "_4h_" — the duration token in a timer button's name or id.
const HOUR_TOKEN = /(\d+)\s*h(?![a-z])/i;

// FanEntityFeature bits (homeassistant/components/fan/const.py).
const FEATURE_DIRECTION = 4;
const FEATURE_PRESET_MODE = 8;

class RfFanCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity || !config.entity.startsWith("fan.")) {
      throw new Error("rf-fan-card: an `entity` pointing to a fan.* is required");
    }
    this._config = config;
    // The root is kept. Home Assistant hands a new config to the SAME element (the
    // dashboard editor's preview does it on every edit), and a second attachShadow
    // is refused by the browser: the card froze on its first config.
    this._sig = null;
  }

  set hass(hass) {
    this._hass = hass;
    const sig = this._signature();
    if (sig !== this._sig) {
      this._sig = sig;
      this._render();
    }
    if (this._dialogCard) this._dialogCard.hass = hass;
  }

  getCardSize() {
    const layout = this._config && this._config.layout;
    return layout === "tile" ? 1 : layout === "compact" ? 3 : 5;
  }

  static getStubConfig(hass) {
    const reg = hass.entities || {};
    const fans = Object.keys(hass.states).filter((e) => e.startsWith("fan."));
    const rf = fans.find((e) => reg[e] && reg[e].platform === "esphome_rf_fan");
    return { entity: rf || fans[0] || "fan.example" };
  }

  static getConfigElement() {
    return document.createElement("rf-fan-card-editor");
  }

  // ---- discovery -------------------------------------------------------

  _discover() {
    const hass = this._hass;
    const fanId = this._config.entity;
    const cfg = this._config;
    const reg = hass.entities || {};
    const fanReg = reg[fanId];
    const deviceId = fanReg && fanReg.device_id;

    // Only look at entities on the SAME device. If the device can't be
    // resolved, do NOT guess across the whole system — just show the fan.
    //
    // Walked once per registry, not once per `hass`. Home Assistant hands over a
    // new `hass` on every state change anywhere in the house, while the registry
    // OBJECT is only replaced when the registry changes — so its identity is the
    // cache key. Without it this filtered every entity of the install on each
    // update, and a second time whenever that update led to a render.
    const cache = this._siblings;
    const siblings =
      cache && cache.reg === reg && cache.fanId === fanId
        ? cache.list
        : deviceId
          ? Object.keys(reg).filter(
              (e) =>
                reg[e] &&
                reg[e].device_id === deviceId &&
                // Only this integration's entities. On another integration's fan
                // nothing carries our translation keys, and the roles below fall back
                // to elimination: a device's restart button became "recalibrate".
                (!reg[e].platform || reg[e].platform === "esphome_rf_fan")
            )
          : [];
    this._siblings = { reg, fanId, list: siblings };

    const firstOf = (domain, override) => {
      if (override) return override;
      return siblings.find((e) => e.startsWith(domain + "."));
    };

    const keyOf = (e) => (reg[e] || {}).translation_key;
    // The registry sends the category as an INDEX over the wire (config is 0) and
    // the frontend expands it back to a string. Both are accepted because the whole
    // point of this check is to survive a registry that hands over less than
    // expected — and 0 is falsy, so it has to be compared, never tested for truth.
    const isConfig = (e) => {
      const category = (reg[e] || {}).entity_category;
      return category === "config" || category === 0;
    };

    // Buttons: prefer the registry's translation_key, which survives a rename of
    // the entity_id. Fall back to the "<n>h" token in the id for registries that
    // do not expose it — that guess breaks on a renamed entity, which would make
    // a timer masquerade as the calibrate button and fire the wrong RF code.
    const buttons = siblings.filter((e) => e.startsWith("button."));
    const keyed = buttons.some(keyOf);
    const hasHourToken = (s) => HOUR_TOKEN.test(s || "");
    const isTimer = (e) => (keyed ? keyOf(e) === "timer" : hasHourToken(e));
    // The brightness resynchronisation button is neither a timer nor the colour
    // calibrate button, and it is NOT harmless to confuse with it: pressing it
    // walks the lamp all the way down. Excluded by key; where no key is exposed
    // the "resync" token in the id is the only thing left to go on.
    const isBrightnessResync = (e) =>
      keyed ? keyOf(e) === "resync_brightness" : /resync|brightness|luminosit/i.test(e);
    const isCalibrate = (e) =>
      keyed
        ? keyOf(e) === "recalibrate_color"
        : !hasHourToken(e) && !isBrightnessResync(e);

    // The hour is not in the translation key (it is a placeholder), so read it
    // from the friendly name first and only then from the id.
    const hoursOf = (e) => {
      const st = hass.states[e];
      const name = st && st.attributes && st.attributes.friendly_name;
      const from = (s) => ((s || "").match(HOUR_TOKEN) || [])[1];
      return from(name) || from(e);
    };

    // Free-form keys (#18). Matched on the key alone, never by elimination: the
    // index lives in the key because the frontend registry never hands a card the
    // unique id, and it is what puts the chips in the order of the keys on the
    // remote instead of alphabetical order of whatever they were named. Where no
    // key is exposed, nothing is drawn -- see the colour row above for what
    // guessing a button's role costs.
    const extras = buttons
      .map((e) => ({ id: e, index: Number((/^extra_(\d+)$/.exec(keyOf(e) || "") || [])[1]) }))
      .filter((x) => Number.isFinite(x.index))
      .sort((a, b) => a.index - b.index);

    const timers = buttons
      .filter(isTimer)
      .map((e) => ({ id: e, h: hoursOf(e) }))
      // A timer whose hours cannot be read sorts last rather than anywhere.
      .sort((a, b) => (Number(a.h) || Infinity) - (Number(b.h) || Infinity));
    const calibrate = cfg.calibrate_entity || buttons.find(isCalibrate);

    // Selects: the entry can own two of them (colour temperature, and the assumed
    // brightness position). Taking whichever comes first drives the colour row
    // straight into the brightness position — a control that emits nothing, so the
    // row looks dead as well as wrong. That is what @elmr91 was actually seeing on
    // #29: nine segments under a thermometer icon, on a fan configured with five
    // colour positions.
    //
    // Two independent signals, because the translation key demonstrably does not
    // always reach the card — his fell through to the fallback. The category needs
    // no key to be exposed and is right by construction: a CONFIG entity declares
    // the integration's belief and emits nothing, so it can never be the colour
    // row. Filtering on it first also makes the last-resort "first select" land on
    // the correct one instead of a coin toss.
    const selects = siblings.filter((e) => e.startsWith("select.") && !isConfig(e));
    const colorSelect =
      cfg.color_entity ||
      selects.find((e) => keyOf(e) === "color_temperature") ||
      (selects.some(keyOf) ? undefined : selects[0]);

    return {
      fan: fanId,
      light: firstOf("light", cfg.light_entity),
      color: colorSelect,
      sound: firstOf("switch", cfg.sound_entity),
      timers,
      extras,
      calibrate,
      timerSensor: siblings.find((e) => e.startsWith("sensor.")),
      // The assumed lamp state: a CONFIG select that emits nothing, which is why
      // the colour row leaves it out. Only its translation key names it; without
      // one there is no long press on the lamp button rather than a guess.
      lightState: siblings.find((e) => e.startsWith("select.") && keyOf(e) === "light_state"),
    };
  }

  _signature() {
    if (!this._config || !this._hass) return null;
    const ent = this._discover();
    const ids = [ent.fan, ent.light, ent.color, ent.sound, ent.calibrate, ent.timerSensor]
      .concat(ent.timers.map((t) => t.id))
      .concat((ent.extras || []).map((x) => x.id))
      .filter(Boolean);
    return ids
      .map((id) => {
        const s = this._hass.states[id];
        if (!s) return id + ":none";
        const a = s.attributes;
        // The name is drawn too, so a rename alone has to redraw the card.
        return `${id}:${s.state}:${a.percentage}:${a.direction}:${a.preset_mode}:${a.brightness}:${a.friendly_name}`;
      })
      .join("|");
  }

  // ---- helpers ---------------------------------------------------------

  _call(domain, service, data) {
    this._hass.callService(domain, service, data);
  }

  _speedInfo(st) {
    const step = st.attributes.percentage_step || 100 / 3;
    const count = Math.max(1, Math.round(100 / step));
    const pct = st.attributes.percentage;
    const index = pct == null ? 0 : Math.round(pct / step);
    return { step, count, index, pct };
  }

  _labels() {
    const lang = (this._hass && (this._hass.language || (this._hass.locale && this._hass.locale.language))) || "en";
    const fr = String(lang).toLowerCase().startsWith("fr");
    const color = { Chaud: fr ? "Chaud" : "Warm", Neutre: fr ? "Neutre" : "Neutral", Froid: fr ? "Froid" : "Cold" };
    return {
      lang: fr ? "fr" : String(lang),
      until: fr ? "jusqu'à" : "until",
      holdHint: fr
        ? "Appui long : corriger l'état de la lampe sans rien envoyer"
        : "Long press: correct the lamp's state without sending anything",
      marked: (option) =>
        fr
          ? `Lampe notée ${option === "on" ? "allumée" : "éteinte"}, rien n'a été envoyé`
          : `Lamp marked ${option === "on" ? "on" : "off"}, nothing was sent`,
      light: fr ? "Lampe" : "Light",
      lightOff: fr ? "Lampe éteinte" : "Light off",
      colour: fr ? "Couleur" : "Colour",
      timer: fr ? "Minuterie" : "Timer",
      settings: fr ? "Réglages" : "Settings",
      direction: fr ? "Sens" : "Direction",
      airflow: fr ? "Souffle" : "Airflow",
      soundOn: fr ? "Actif" : "On",
      soundOff: fr ? "Coupé" : "Off",
      soundIsOn: fr ? "Son actif" : "Sound on",
      soundIsOff: fr ? "Son coupé" : "Sound off",
      brightness: fr ? "Luminosité" : "Brightness",
      sound: fr ? "Son" : "Sound",
      forward: fr ? "Avant" : "Forward",
      reverse: fr ? "Arrière" : "Reverse",
      normal: "Normal",
      natural: fr ? "Naturel" : "Natural",
      speed: fr ? "Vitesse" : "Speed",
      on: fr ? "Marche" : "On",
      off: fr ? "Arrêt" : "Off",
      recalibrate: fr ? "Recaler la couleur" : "Recalibrate colour",
      colorNeedsLamp: fr
        ? "Allumez la lampe pour changer la couleur"
        : "Switch the lamp on to change the colour",
      fan: fr ? "Ventilateur" : "Fan",
      lower: fr ? "Diminuer" : "Lower",
      raise: fr ? "Augmenter" : "Raise",
      close: fr ? "Fermer" : "Close",
      missing: (id) => (fr ? `Entité ${id} introuvable` : `Entity ${id} not found`),
      color: (o) => color[o] || o,
    };
  }

  /** The user's word for an airflow preset. The level number is never translated. */
  _presetLabel(mode) {
    const L = this._labels();
    if (!mode || mode === "normal") return L.normal;
    const level = /^natural (\d+)$/.exec(mode);
    if (level) return `${L.natural} ${level[1]}`;
    return mode === "natural" ? L.natural : mode;
  }

  /** The timer key that was pressed last, or undefined when it cannot be known.
   *
   * The sensor only holds the time the fan stops. How long the timer was comes from
   * when that time was set: the sensor's own last change (which also covers a key
   * pressed on the remote), or the button's last press (which survives a restart of
   * Home Assistant). No match means no key is lit, never a guess.
   */
  _runningTimer(ent) {
    const time = (value) => new Date(value || NaN).getTime();
    const sensor = ent.timerSensor && this._hass.states[ent.timerSensor];
    const end = time(sensor && sensor.state);
    if (Number.isNaN(end)) return undefined;
    return ent.timers.find((timer) => {
      const length = Number(timer.h) * 3600000;
      if (!length) return false;
      const pressed = this._hass.states[timer.id];
      return [sensor.last_changed, pressed && pressed.state].some(
        (start) => Math.abs(end - time(start) - length) < 10000
      );
    });
  }

  // ---- render ----------------------------------------------------------

  // Every render replaces the markup, and with it the element that had the focus: a
  // keyboard user was sent back to the top of the page by each press.
  _render() {
    const active = this.shadowRoot && this.shadowRoot.activeElement;
    const attr = active && [...active.attributes].find((a) => a.name.startsWith("data-"));
    this._draw();
    if (!attr) return;
    const again = [...this._body.querySelectorAll(`[${attr.name}]`)].find(
      (el) => el.tagName === active.tagName && el.getAttribute(attr.name) === attr.value
    );
    if (again) again.focus({ preventScroll: true });
  }

  _draw() {
    if (!this._hass || !this._config) return;
    const ent = this._discover();
    const fan = this._hass.states[ent.fan];
    this._ensureRoot();
    const tile = this._config.layout === "tile";
    this._root.classList.toggle("tilecard", tile);
    if (!fan) {
      this._body.innerHTML = `<div class="warn">${esc(this._labels().missing(ent.fan))}</div>`;
      return;
    }

    const on = fan.state === "on";
    const L = this._labels();
    const compact = this._config.layout === "compact";
    const { count, index, pct } = this._speedInfo(fan);
    const spinDur = on && index > 0 ? (3.4 - (index / count) * 3.0).toFixed(2) : 0;
    // The blades turn the way the fan says it is turning. `direction` is published
    // whenever the remote can express a direction at all, which since 1.8.0 covers
    // every `per_speed` remote — the card's whole point is showing the state at a
    // glance, and one animation for both directions shows the wrong one half the time.
    const spinBack = fan.attributes.direction === "reverse";
    const name = this._config.name || fan.attributes.friendly_name || L.fan;

    const blades = [0, 120, 240]
      .map((a) => `<ellipse cx="50" cy="26" rx="12" ry="23" transform="rotate(${a} 50 50)"/>`)
      .join("");

    // Tile: an ultra-compact row aligned with HA's native tile cards. Tapping
    // the name/state opens the full card in a popup (see _openCardDialog).
    if (tile) {
      const sub = this._tileSub();
      // The light is the other thing you reach for on a ceiling fan, so it gets a
      // control of its own rather than only living in the popup. Omitted entirely
      // on a fan without a light so the row does not gain a dead button.
      const lightSt = ent.light && this._hass.states[ent.light];
      const lit = Boolean(lightSt && lightSt.state === "on");
      const lightBtn = ent.light
        ? `<button class="tbtn tlight${lit ? " active" : ""}" data-act="light" aria-label="${esc(L.light)}"${ent.lightState ? ` title="${esc(L.holdHint)}"` : ""}><ha-icon icon="mdi:lightbulb${lit ? "" : "-outline"}"></ha-icon></button>`
        : "";
      this._body.innerHTML = `
        <div class="tile ${on ? "" : "off"}">
          <button class="tdot" data-act="power" aria-label="${L.on}/${L.off}">
            <svg viewBox="0 0 100 100" class="tfan ${on ? "on" : "off"}${spinBack ? " reverse" : ""}" style="--spin-dur:${spinDur}s">
              <g class="blades">${blades}</g>
              <circle class="hub" cx="50" cy="50" r="9"/>
              <circle class="hub2" cx="50" cy="50" r="3.5"/>
            </svg>
          </button>
          <div class="tinfo" data-act="tileinfo" role="button" tabindex="0" aria-label="${esc(name)}">
            <span class="tname">${esc(name)}</span>
            <span class="tsub">${esc(sub)}</span>
          </div>
          <div class="tctl">
            ${lightBtn}
            <button class="tbtn" data-tspeed="down" aria-label="${esc(L.lower)}">−</button>
            <button class="tbtn" data-tspeed="up" aria-label="${esc(L.raise)}">+</button>
          </div>
        </div>`;
      return;
    }

    const light = ent.light && this._hass.states[ent.light];
    const lit = Boolean(light && light.state === "on");
    const lampIcon = `<ha-icon icon="mdi:lightbulb${lit ? "" : "-outline"}"></ha-icon>`;
    const holdHint = ent.lightState ? ` title="${esc(L.holdHint)}"` : "";
    const sound = ent.sound && this._hass.states[ent.sound];
    const soundOn = Boolean(sound && sound.state === "on");
    const slider = `<div class="speed"><input class="slider" type="range" min="0" max="100" step="1" value="${pct || 0}" data-slider aria-label="${esc(L.speed)}"/></div>`;
    const steps = Array.from({ length: count }, (_, i) => i + 1);
    const fanSvg = `
        <svg viewBox="0 0 100 100" class="fan ${on ? "on" : "off"} ${compact ? "compact" : ""}${spinBack ? " reverse" : ""}" style="--spin-dur:${spinDur}s" data-act="power" ${compact ? `role="button" tabindex="0" aria-label="${esc(L.on)}/${esc(L.off)}"` : 'aria-hidden="true"'}>
          <defs>
            <radialGradient id="rfDisc" cx="50%" cy="42%" r="62%">
              <stop offset="0%" stop-color="var(--rf-fan-accent, var(--primary-color))" stop-opacity="0.22"/>
              <stop offset="100%" stop-color="var(--rf-fan-accent, var(--primary-color))" stop-opacity="0.05"/>
            </radialGradient>
          </defs>
          <circle class="disc" cx="50" cy="50" r="48" fill="url(#rfDisc)"/>
          <g class="blades">${blades}</g>
          <circle class="hub" cx="50" cy="50" r="7.5"/>
          <circle class="hub2" cx="50" cy="50" r="3"/>
        </svg>`;

    if (compact) {
      const segs = steps
        .map((i) => `<button class="seg ${i <= index ? "on" : ""}" data-speed="${i}" title="${L.speed} ${i}"></button>`)
        .join("");
      const chips = [];
      if (ent.light) {
        chips.push(`<button class="chip ${lit ? "active amber" : ""}" data-act="light">${lampIcon}<span>${L.light}</span></button>`);
      }
      if (ent.sound) {
        chips.push(`<button class="chip ${soundOn ? "active" : ""}" data-act="sound"><ha-icon icon="mdi:volume-${soundOn ? "high" : "off"}"></ha-icon><span>${L.sound}</span></button>`);
      }
      this._body.innerHTML = `
      <div class="head">
        <div class="title">${esc(name)}</div>
        <div class="state ${on ? "on" : ""}">${esc(on ? (index > 0 ? `${L.speed} ${index}/${count}` : L.on) : L.off)}</div>
      </div>
      <div class="hero">${fanSvg}
      </div>
      ${count <= 10 ? `<div class="speed">${segs}</div>` : slider}
      ${chips.length ? `<div class="chips">${chips.join("")}</div>` : ""}
    `;
      return;
    }

    // Full layout. What is used every day comes first and stays in sight: power,
    // speed, lamp and its colour, timer. What is set once a season is folded under
    // "Settings", whose line says how it is set.
    //
    // One choice among several. `aria-pressed` carries the selection, which until
    // 2.4.0 only the colour did.
    const opt = (data, label, active, extra = "") =>
      `<button class="opt ${active ? "active" : ""}" ${data} aria-pressed="${active}"${extra}>${esc(label)}</button>`;
    const row = (label, body) =>
      `<div class="row"><span class="rlabel">${esc(label)}</span><div class="opts" role="group" aria-label="${esc(label)}">${body}</div></div>`;

    const speedHtml =
      count <= 10
        ? `<div class="speeds" role="group" aria-label="${esc(L.speed)}">${steps
            .map(
              (i) =>
                `<button class="step ${i === index ? "current" : i < index ? "below" : ""}" data-speed="${i}" aria-label="${esc(L.speed)} ${i}" aria-pressed="${i === index}">${i}</button>`
            )
            .join("")}</div>`
        : slider;

    const lampBtn = ent.light
      ? `<button class="lamp ${lit ? "active" : ""}" data-act="light" aria-pressed="${lit}"${holdHint}>${lampIcon}<span>${esc(light && light.state === "off" ? L.lightOff : L.light)}</span></button>`
      : "";

    // Brightness. Offered only when the light really has +/- keys behind it, which
    // is exactly when the entity declares `ColorMode.BRIGHTNESS`; on a remote with
    // a bare on/off lamp key the entity declares `ColorMode.ONOFF` and there is
    // nothing to drive. A slider that moves nothing is the failure the entity side
    // takes care to avoid, and the card must not reintroduce it.
    let brightRow = "";
    if (((light && light.attributes.supported_color_modes) || []).includes("brightness")) {
      // Off means no brightness attribute at all, so the slider rests at the
      // bottom; moving it from there turns the lamp on at that level, which is
      // what the same slider does in the standard more-info dialog.
      const level = light.attributes.brightness || 1;
      brightRow = `<div class="crow"><ha-icon icon="mdi:brightness-6"></ha-icon><input class="slider" type="range" min="1" max="255" step="1" value="${level}" data-bright aria-label="${esc(L.brightness)}"/></div>`;
    }

    let colours = "";
    let manyColours = false;
    if (ent.color) {
      const c = this._hass.states[ent.color];
      const opts = (c && c.attributes.options) || [];
      const cur = c && c.state;
      manyColours = opts.length > 4;
      // The select declares itself unavailable while the lamp is off, and it is
      // right to: @elmr91 measured his remote doing the same thing — pressing a
      // colour key with the lamp off changes nothing (#29). Beside a button that
      // reads "Light off", the row is simply not there, and comes with the lamp.
      // Unavailable for any other reason, it stays and says why, rather than
      // swallowing every press in silence. The card decides neither for itself; it
      // repeats what the entity declares.
      const inert = !c || cur === "unavailable";
      if (!(inert && light && light.state === "off")) {
        const segs = opts
          .map((o) => `<button class="cseg ${o === cur ? "active" : ""}"${inert ? " disabled" : ""} data-color="${esc(o)}" aria-pressed="${o === cur}">${esc(L.color(o))}</button>`)
          .join("");
        // Past four, the labels are bare numbers and the segments have to give up
        // padding to stay on one line in a half-width dashboard column.
        colours = `<div class="csegs${manyColours ? " many" : ""}${inert ? " inert" : ""}" role="group" aria-label="${esc(L.colour)}"${inert ? ` title="${esc(L.colorNeedsLamp)}" aria-disabled="true"` : ""}>${segs}</div>`;
      }
    }
    // Three positions sit beside the lamp; five or more need the width of the card.
    const lampRow =
      lampBtn || colours
        ? `<div class="lamprow">${lampBtn}${manyColours ? "" : colours}</div>${manyColours ? colours : ""}`
        : "";

    const running = this._runningTimer(ent);
    const timerRow = ent.timers.length
      ? row(
          L.timer,
          ent.timers
            .map((timer) =>
              opt(
                `data-timer="${esc(timer.id)}"`,
                timer.h ? `${timer.h} h` : this._hass.states[timer.id]?.attributes?.friendly_name || timer.id,
                timer === running
              )
            )
            .join("")
        )
      : "";

    const settings = [];
    const summary = [];
    const feat = fan.attributes.supported_features || 0;
    if (feat & FEATURE_DIRECTION) {
      const back = fan.attributes.direction === "reverse";
      settings.push(row(L.direction, opt('data-dir="forward"', L.forward, !back) + opt('data-dir="reverse"', L.reverse, back)));
      summary.push(back ? L.reverse : L.forward);
    }
    if (feat & FEATURE_PRESET_MODE) {
      const preset = fan.attributes.preset_mode;
      // One button per preset the entity declares, rather than the historical pair: a
      // remote whose airflow key comes in levels offers `natural 1 … natural N` (#61).
      const modes = fan.attributes.preset_modes || ["normal", "natural"];
      settings.push(
        row(
          L.airflow,
          modes
            // An unknown preset reads as `normal`, which is what the pair of chips
            // did before there was a menu to read.
            .map((mode) =>
              opt(`data-preset="${esc(mode)}"`, this._presetLabel(mode), preset === mode || (mode === "normal" && !preset))
            )
            .join("")
        )
      );
      summary.push(this._presetLabel(preset));
    }
    if (ent.sound) {
      settings.push(row(L.sound, opt('data-sound="off"', L.soundOff, !soundOn) + opt('data-sound="on"', L.soundOn, soundOn)));
      summary.push(soundOn ? L.soundIsOn : L.soundIsOff);
    }
    // One button per free-form key, labelled with its own name -- which is the
    // user's, so the card gains no string to translate.
    const extras = (ent.extras || []).map((x) => {
      const st = this._hass.states[x.id];
      const label = (st && st.attributes && st.attributes.friendly_name) || x.id;
      return `<button class="plain" data-extra="${esc(x.id)}">${esc(label)}</button>`;
    });
    if (ent.color && ent.calibrate) {
      extras.push(`<button class="plain" data-act="calibrate">${esc(L.recalibrate)}</button>`);
    }
    if (extras.length) settings.push(`<div class="plains">${extras.join("")}</div>`);

    const open = Boolean(this._open);
    const settingsHtml = settings.length
      ? `<div class="settings">
        <button class="fold" data-act="settings" aria-expanded="${open}" aria-controls="rf-settings">
          <span>${esc(L.settings)}</span><span class="summary">${open ? "" : esc(summary.join(" · "))}</span>
          <ha-icon icon="mdi:chevron-${open ? "up" : "down"}"></ha-icon>
        </button>
        <div class="panel" id="rf-settings"${open ? "" : " hidden"}>${settings.join("")}</div>
      </div>`
      : "";

    this._body.innerHTML = `
      <div class="full ${on ? "" : "off"}">
        <div class="top">${fanSvg}
          <div class="who">
            <div class="title">${esc(name)}</div>
            <div class="state">${esc(this._status(false))}</div>
          </div>
          <button class="power ${on ? "active" : ""}" data-act="power" aria-label="${esc(L.on)}/${esc(L.off)}" aria-pressed="${on}"><ha-icon icon="mdi:power"></ha-icon></button>
        </div>
        ${speedHtml}
        ${lampRow}
        ${brightRow}
        ${timerRow}
        ${settingsHtml}
      </div>
    `;
  }

  _ensureRoot() {
    if (this._root) return;
    this.attachShadow({ mode: "open" });
    const card = document.createElement("ha-card");
    const style = document.createElement("style");
    style.textContent = this._css();
    this._body = document.createElement("div");
    this._body.className = "wrap";
    card.appendChild(this._body);
    this.shadowRoot.appendChild(style);
    this.shadowRoot.appendChild(card);
    this._root = card;
    this._body.addEventListener("click", (e) => this._onClick(e));
    this._body.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      // A real button already turns the key into a click; handling it here as well
      // could send the code twice, and a toggle sent twice does nothing.
      if (e.target.closest("button")) return;
      if (e.target.closest("[data-act='tileinfo']")) {
        e.preventDefault();
        this._onTileTap();
      } else if (e.target.closest("[data-act='power']")) {
        // The compact fan picture is a role="button" with a tabindex, so
        // it takes focus; without this the power was out of reach of a keyboard.
        e.preventDefault();
        this._call("fan", "toggle", { entity_id: this._discover().fan });
      }
    });
    this._body.addEventListener("change", (e) => this._onChange(e));
    this._body.addEventListener("pointerdown", (e) => this._onPointerDown(e));
    this._body.addEventListener("pointerup", () => this._clearHold());
    this._body.addEventListener("pointerleave", () => this._clearHold());
    this._body.addEventListener("pointercancel", () => this._clearHold());
    // A long press on a phone also opens the browser's context menu; on the lamp
    // button the long press is ours.
    this._body.addEventListener("contextmenu", (e) => {
      if (e.target.closest("[data-act='light']") && this._discover().lightState) e.preventDefault();
    });
  }

  _onPointerDown(e) {
    // A new gesture. A long press that opened more-info ends on the dialog, so its
    // click never reaches the card to clear the flag; without this the next tap on
    // any control was swallowed.
    this._held = false;
    if (e.target.closest("[data-act='light']")) {
      this._holdLight();
      return;
    }
    if (!e.target.closest("[data-act='power']")) return;
    this._holdTimer = window.setTimeout(() => {
      this._held = true;
      this._clearHold();
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          detail: { entityId: this._discover().fan },
          bubbles: true,
          composed: true,
        })
      );
    }, 500);
  }

  // Long press on the lamp button: tell Home Assistant the lamp is in the other
  // state, through the assumed-state select. Nothing goes on the air; that is the
  // whole point, for a toggle-only lamp that drifted from what was believed.
  _holdLight() {
    const ent = this._discover();
    if (!ent.lightState || !ent.light) return;
    this._holdTimer = window.setTimeout(() => {
      this._held = true;
      this._clearHold();
      const lit = this._hass.states[ent.light]?.state === "on";
      const option = lit ? "off" : "on";
      this._call("select", "select_option", { entity_id: ent.lightState, option });
      const fire = (type, detail) =>
        this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
      fire("haptic", "success");
      fire("hass-notification", { message: this._labels().marked(option) });
    }, 500);
  }

  // The tile's secondary line: speed, then a preset other than normal, then the
  // time a running timer ends. An end time rather than the time left, because the
  // card only re-renders on a state change and an end time needs no clock.
  _tileSub() {
    return this._status(true);
  }

  /** `withPreset`: the full card says the preset on its Settings line instead. */
  _status(withPreset) {
    const L = this._labels();
    const ent = this._discover();
    const fan = this._hass.states[ent.fan];
    if (!fan || fan.state !== "on") return L.off;
    const { count, index } = this._speedInfo(fan);
    const parts = [index > 0 ? `${L.speed} ${index}/${count}` : L.on];
    const preset = fan.attributes.preset_mode;
    if (withPreset && preset && preset !== "normal") parts.push(this._presetLabel(preset));
    const ts = ent.timerSensor && this._hass.states[ent.timerSensor];
    const end = ts && new Date(ts.state);
    if (end && !Number.isNaN(end.getTime())) {
      const loc = this._hass.locale || {};
      const opts = { hour: "2-digit", minute: "2-digit" };
      // Home Assistant can be set to show times in the server's zone.
      if (loc.time_zone === "server" && this._hass.config?.time_zone) opts.timeZone = this._hass.config.time_zone;
      parts.push(`${L.until} ${end.toLocaleTimeString(L.lang, opts)}`);
    }
    return parts.join(" · ");
  }

  _clearHold() {
    if (this._holdTimer) {
      window.clearTimeout(this._holdTimer);
      this._holdTimer = null;
    }
  }

  // Tile tap → full card in a popup (or HA's native more-info when
  // `tile_tap: more-info` is configured).
  _onTileTap() {
    if (this._config.tile_tap === "more-info") {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          detail: { entityId: this._discover().fan },
          bubbles: true,
          composed: true,
        })
      );
      return;
    }
    this._openCardDialog();
  }

  // Self-contained modal overlay (no external dependency). Mounted on
  // document.body so it is never clipped by the tile's grid cell; HA theme
  // custom properties inherit through the shadow boundary.
  _openCardDialog() {
    if (this._dialog) return;
    // Self-heal: clear any orphaned popup a prior instance may have left, so a
    // stale full-screen overlay can never linger and swallow page clicks.
    document.querySelectorAll("[data-rf-fan-popup]").forEach((h) => h.remove());
    const host = document.createElement("div");
    host.setAttribute("data-rf-fan-popup", "");
    const sr = host.attachShadow({ mode: "open" });
    sr.innerHTML = `<style>
      .scrim { position:fixed; inset:0; z-index:1000; display:grid; place-items:center;
        box-sizing:border-box; padding:16px; background:rgba(0,0,0,.5); animation:rff .15s ease; }
      @keyframes rff { from{opacity:0} to{opacity:1} }
      .wrap { position:relative; width:100%; max-width:400px; }
      .x { position:absolute; top:-12px; right:-12px; z-index:1; width:34px; height:34px;
        border-radius:50%; border:none; cursor:pointer; font-size:17px; line-height:1;
        display:grid; place-items:center;
        background:var(--card-background-color,#fff); color:var(--primary-text-color,#222);
        box-shadow:0 2px 10px rgba(0,0,0,.35); }
      .x:focus-visible { outline:2px solid var(--primary-color,#03a9f4); outline-offset:2px; }
      @media (prefers-reduced-motion: reduce) { .scrim { animation:none } }
    </style>
    <div class="scrim"><div class="wrap"><button class="x" aria-label="${esc(this._labels().close)}">✕</button></div></div>`;
    const card = document.createElement("rf-fan-card");
    card.setConfig({ ...this._config, layout: "full" });
    card.hass = this._hass;
    sr.querySelector(".wrap").appendChild(card);
    const close = () => this._closeCardDialog();
    // Tapping anywhere off the card (scrim OR the empty area around it) closes
    // it — far easier to dismiss on a phone than aiming at a thin margin.
    sr.querySelector(".scrim").addEventListener("click", (e) => { if (!e.composedPath().includes(card)) close(); });
    sr.querySelector(".x").addEventListener("click", close);
    this._dialogKey = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", this._dialogKey);
    document.body.appendChild(host);
    this._dialog = host;
    this._dialogCard = card;
  }

  _closeCardDialog() {
    if (this._dialogKey) window.removeEventListener("keydown", this._dialogKey);
    if (this._dialog) this._dialog.remove();
    this._dialog = null;
    this._dialogCard = null;
    this._dialogKey = null;
  }

  disconnectedCallback() { this._closeCardDialog(); }

  _onChange(e) {
    const bright = e.target.closest("[data-bright]");
    const speed = bright ? null : e.target.closest("[data-slider]");
    if (!bright && !speed) return;
    const ent = this._discover();
    if (bright) this._call("light", "turn_on", { entity_id: ent.light, brightness: Number(bright.value) });
    else this._call("fan", "set_percentage", { entity_id: ent.fan, percentage: Number(speed.value) });
  }

  _onClick(e) {
    if (this._held) {
      this._held = false;
      return;
    }
    const t = e.target.closest("[data-act],[data-speed],[data-color],[data-dir],[data-preset],[data-timer],[data-tspeed],[data-extra],[data-sound]");
    if (!t) return;
    if (t.dataset.act === "settings") {
      this._open = !this._open;
      this._render();
      return;
    }
    const ent = this._discover();
    if (t.dataset.extra) this._call("button", "press", { entity_id: t.dataset.extra });
    else if (t.dataset.act === "power") this._call("fan", "toggle", { entity_id: ent.fan });
    else if (t.dataset.act === "tileinfo") this._onTileTap();
    else if (t.dataset.tspeed) {
      const { step, count, index } = this._speedInfo(this._hass.states[ent.fan]);
      const next = Math.max(0, Math.min(count, index + (t.dataset.tspeed === "up" ? 1 : -1)));
      this._call("fan", "set_percentage", { entity_id: ent.fan, percentage: Math.round(next * step) });
    } else if (t.dataset.speed) {
      const { step } = this._speedInfo(this._hass.states[ent.fan]);
      this._call("fan", "set_percentage", { entity_id: ent.fan, percentage: Math.round(Number(t.dataset.speed) * step) });
    } else if (t.dataset.act === "light" && ent.light) this._call("light", "toggle", { entity_id: ent.light });
    else if (t.dataset.sound && ent.sound) this._call("switch", `turn_${t.dataset.sound}`, { entity_id: ent.sound });
    else if (t.dataset.act === "sound" && ent.sound) this._call("switch", "toggle", { entity_id: ent.sound });
    else if (t.dataset.color && ent.color) {
      // `disabled` covers a real browser; this covers everything else that can
      // reach the handler, and states the rule once where it is decided.
      const c = this._hass.states[ent.color];
      if (c && c.state !== "unavailable")
        this._call("select", "select_option", { entity_id: ent.color, option: t.dataset.color });
    }
    else if (t.dataset.act === "calibrate" && ent.calibrate) this._call("button", "press", { entity_id: ent.calibrate });
    else if (t.dataset.dir) this._call("fan", "set_direction", { entity_id: ent.fan, direction: t.dataset.dir });
    else if (t.dataset.preset) this._call("fan", "set_preset_mode", { entity_id: ent.fan, preset_mode: t.dataset.preset });
    else if (t.dataset.timer) this._call("button", "press", { entity_id: t.dataset.timer });
  }

  _css() {
    return `
      ha-card { padding: 16px; }
      /* Tile (ultra-compact) layout — config: layout: tile */
      ha-card.tilecard { padding: 10px 12px; }
      .tile { display:flex; align-items:center; gap:12px; }
      .tdot { flex:0 0 auto; width:36px; height:36px; border-radius:50%; border:none; cursor:pointer;
              display:grid; place-items:center; padding:0; background: var(--divider-color); }
      .tile:not(.off) .tdot { background: color-mix(in srgb, var(--rf-fan-accent, var(--primary-color)) 22%, var(--card-background-color));
              box-shadow: 0 0 0 2px color-mix(in srgb, var(--rf-fan-accent, var(--primary-color)) 55%, transparent),
                          0 0 14px 1px color-mix(in srgb, var(--rf-fan-accent, var(--primary-color)) 45%, transparent); }
      .tfan { width:24px; height:24px; }
      .tfan .blades { transform-origin:50px 50px; animation: rf-spin var(--spin-dur,0s) linear infinite; }
      .tfan.off .blades { animation-play-state: paused; }
      .tfan .blades ellipse { fill: var(--rf-fan-accent, var(--primary-color)); }
      .tile.off .tfan .blades ellipse { fill: var(--disabled-text-color); }
      .tfan .hub { fill: var(--card-background-color); }
      .tfan .hub2 { fill: var(--rf-fan-accent, var(--primary-color)); }
      .tinfo { flex:1 1 auto; min-width:0; display:flex; flex-direction:column; gap:0;
               cursor:pointer; border-radius:8px; outline:none; }
      .tinfo:focus-visible { box-shadow: 0 0 0 2px var(--rf-fan-accent, var(--primary-color)); }
      .tname { font-weight:600; font-size:14px; line-height:20px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .tsub { font-size:12px; line-height:16px; color: var(--secondary-text-color); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .tctl { flex:0 0 auto; display:flex; gap:6px; }
      .tbtn { width:34px; height:34px; border-radius:9px; border:1px solid var(--divider-color);
              background: var(--card-background-color); color: var(--primary-text-color); font-size:1.1rem;
              cursor:pointer; transition: transform .12s, border-color .2s; }
      .tbtn:hover { border-color: var(--rf-fan-accent, var(--primary-color)); }
      .tbtn:active { transform: scale(.9); }
      .tlight { display:grid; place-items:center; color: var(--secondary-text-color);
        -webkit-touch-callout:none; user-select:none; -webkit-user-select:none; }
      .tlight ha-icon { --mdc-icon-size:20px; }
      .tlight.active { background:var(--rf-fan-light, #f5a623); border-color:var(--rf-fan-light, #f5a623); color:var(--text-primary-color, #fff); }
      .head { display:flex; justify-content:space-between; align-items:baseline; margin-bottom:4px; }
      .title { font-size:1.15rem; font-weight:600; }
      .state { font-size:.85rem; color: var(--secondary-text-color); }
      .state.on { color: var(--rf-fan-accent, var(--primary-color)); }
      .hero { display:flex; justify-content:center; margin:6px 0 10px; }
      .fan { width:150px; height:150px; cursor:pointer; filter: drop-shadow(0 3px 8px rgba(0,0,0,.25)); transition: transform .3s ease; }
      .fan.off { transform: scale(.97); }
      .fan.compact { width:96px; height:96px; }
      .fan .blades { transform-origin:50px 50px; animation: rf-spin var(--spin-dur,0s) linear infinite; transition: opacity .4s ease; }
      .fan.off .blades { animation-play-state: paused; }
      .fan .blades ellipse { fill: var(--rf-fan-accent, var(--primary-color)); }
      .fan.off .blades ellipse { fill: var(--disabled-text-color); }
      .fan .hub { fill: var(--card-background-color); }
      .fan .hub2 { fill: var(--rf-fan-accent, var(--primary-color)); }
      /* One keyframe set, played backwards for the winter direction, so the two
         directions can never drift apart in duration or easing. */
      .fan.reverse .blades, .tfan.reverse .blades { animation-direction: reverse; }
      @keyframes rf-spin { from { transform:rotate(0); } to { transform:rotate(360deg); } }
      .speed { display:flex; gap:5px; margin:2px 0 12px; }
      .seg { flex:1; height:12px; border:none; border-radius:6px; background: var(--divider-color); cursor:pointer; padding:0; }
      .seg.on { background: var(--rf-fan-accent, var(--primary-color)); }
      .slider { flex:1; accent-color: var(--rf-fan-accent, var(--primary-color)); }
      /* Full layout. Selected states are a tint under the theme's own text colour:
         white on the accent, or on amber, was hard to read. Only the power button and
         the current speed are solid, darkened a little for the same reason. */
      .full { --rf-accent: var(--rf-fan-accent, var(--primary-color));
              --rf-solid: color-mix(in srgb, var(--rf-accent) 78%, black);
              --rf-tint: color-mix(in srgb, var(--rf-accent) 22%, var(--card-background-color));
              --rf-lamp: color-mix(in srgb, var(--rf-fan-light, #f5a623) 38%, var(--card-background-color));
              display:flex; flex-direction:column; gap:12px; }
      .full button { font-family:inherit; font-size:14px; font-weight:500; border:none; border-radius:10px; padding:0 8px;
              background: var(--divider-color); color: var(--primary-text-color); cursor:pointer;
              transition: filter .15s ease, transform .1s ease, background .2s ease; }
      .full button:hover { filter: brightness(1.06); }
      .full button:active { transform: scale(.97); }
      .full button:focus-visible { outline:2px solid var(--rf-accent); outline-offset:2px; }
      .top { display:flex; align-items:center; gap:14px; }
      .full .fan { flex:none; width:60px; height:60px; filter:none; }
      .full.off .fan .disc { fill: var(--divider-color); }
      .full.off .fan .hub2 { fill: var(--disabled-text-color); }
      .who { flex:1; min-width:0; }
      .who .title { line-height:1.35; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
      .who .state { font-size:14px; line-height:20px; }
      .full .power { flex:none; display:grid; place-items:center; width:48px; height:48px; padding:0; border-radius:50%; }
      .full .power.active, .full .step.current { background: var(--rf-solid); color: var(--text-primary-color, #fff); }
      .speeds { display:flex; gap:6px; }
      .full .step { flex:1 1 0; min-width:0; height:48px; padding:0; font-size:16px; }
      .full .step.below, .full .opt.active { background: var(--rf-tint); }
      .full .speed { margin:0; height:48px; align-items:center; }
      .lamprow { display:flex; gap:6px; }
      .full .lamp { flex:1 1 0; min-width:0; height:48px; display:flex; align-items:center; justify-content:center; gap:8px;
              -webkit-touch-callout:none; user-select:none; -webkit-user-select:none; }
      .full .lamp ha-icon { --mdc-icon-size:22px; }
      .full .lamp.active, .full .cseg.active { background: var(--rf-lamp); color: var(--primary-text-color); }
      /* The row clips its corners, and would clip an outline drawn outside too. */
      .full .cseg:focus-visible { outline-offset:-2px; }
      .full .csegs { flex:2.1 1 0; min-width:0; gap:2px; }
      .full > .csegs { flex:none; }
      .full .cseg { flex:1 1 0; min-width:0; height:48px; padding:0 2px; border-radius:0; border:none; }
      .full .crow { margin:0; min-height:44px; }
      .row { display:flex; align-items:center; gap:6px; }
      .rlabel { flex:none; width:92px; font-size:14px; color: var(--secondary-text-color); }
      .opts { flex:1; min-width:0; display:grid; grid-template-columns:repeat(auto-fit, minmax(40px, 1fr)); gap:6px; }
      .panel .opts { grid-template-columns:repeat(auto-fit, minmax(88px, 1fr)); }
      .full .opt { min-height:44px; padding:0 4px; }
      .settings { margin:0 -16px -16px; padding:0 16px; border-top:1px solid var(--divider-color); }
      .full .fold { width:100%; height:52px; display:flex; align-items:center; gap:10px; padding:0; background:none; }
      .fold ha-icon { flex:none; color: var(--secondary-text-color); --mdc-icon-size:20px; }
      .summary { flex:1; min-width:0; text-align:right; font-weight:400; color: var(--secondary-text-color);
              overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
      .panel { display:flex; flex-direction:column; gap:8px; padding-bottom:16px; }
      .panel[hidden] { display:none; }
      .plains { display:flex; flex-wrap:wrap; gap:8px; }
      .full .plain { flex:1 1 auto; min-height:44px; padding:0 14px; background:none; border:1px solid var(--divider-color); }
      @media (prefers-reduced-motion: reduce) { .fan .blades, .tfan .blades { animation:none; } }
      .chips { display:flex; flex-wrap:wrap; gap:8px; margin:6px 0; }
      .chip { display:inline-flex; align-items:center; gap:6px; border:none; border-radius:18px; padding:7px 12px;
              background: var(--divider-color); color: var(--primary-text-color); cursor:pointer; font-size:.85rem; }
      .chip ha-icon { --mdc-icon-size:20px; }
      .chip.active { background: var(--rf-fan-accent, var(--primary-color)); color: var(--text-primary-color, #fff); }
      .chip.active.amber { background:var(--rf-fan-light, #f5a623); }
      .chip, .seg, .cseg { transition: filter .15s ease, transform .1s ease, background .2s ease; }
      .chip:hover, .seg:hover, .cseg:hover { filter: brightness(1.12); }
      .chip:active, .seg:active, .cseg:active, .fan:active { transform: scale(.95); }
      .crow { display:flex; align-items:center; gap:8px; margin:8px 0; }
      .crow > ha-icon { color: var(--secondary-text-color); --mdc-icon-size:20px; }
      .csegs { display:flex; flex:1; gap:0; border-radius:10px; overflow:hidden; }
      .cseg { flex:1; border:none; padding:8px 4px; background: var(--divider-color); color: var(--primary-text-color);
              cursor:pointer; font-size:.82rem; border-right:1px solid var(--card-background-color); }
      .cseg:last-child { border-right:none; }
      .cseg.active { background: var(--rf-fan-accent, var(--primary-color)); color: var(--text-primary-color,#fff); }
      .csegs.many .cseg { padding:8px 1px; font-size:.75rem; }
      .csegs.inert .cseg { opacity:.45; cursor:not-allowed; }
      .csegs.inert .cseg:hover { filter:none; }
      .csegs.inert .cseg:active { transform:none; }
      .warn { color: var(--error-color); padding:12px; }
    `;
  }
}

// Guarded: the module can legitimately be loaded twice under two different
// URLs — the integration registers it as a Lovelace resource (and falls back to
// add_extra_js_url where it cannot), and a user may have registered a resource
// of their own at another path. An unguarded define() throws on the second pass
// and takes the card down everywhere.
//
// But whichever copy runs FIRST wins, and a defined custom element cannot be
// replaced. So when the two are different builds the browser silently keeps the
// older one, and a release looks like it changed nothing — which is exactly how
// a stale dashboard resource hid three card fixes from @elmr91 (#29). Nothing
// can be done about it from here except say so, by name and version, instead of
// leaving someone to conclude the fix did not work.
const alreadyRegistered = customElements.get("rf-fan-card");
if (!alreadyRegistered) {
  // Read by a later copy of this module to name the version that beat it. Older
  // builds never set it, hence the fallback below.
  window.__rfFanCardVersion = VERSION;
  customElements.define("rf-fan-card", RfFanCard);
  // The banner is printed HERE, after the definition, and that placement is the
  // point. It used to sit at the top of the file, where it proved only that the
  // module had started: @elmr91's console showed it while his cards still
  // rendered as errors (#44), which left the one question that matters —
  // did `define()` ever run? — unanswerable from a screenshot. Now the banner IS
  // the answer, and a load that reaches the console has reached the registry.
  // eslint-disable-next-line no-console
  console.info(`%c RF-FAN-CARD %c v${VERSION} `, "background:#2e6be6;color:#fff;border-radius:3px 0 0 3px", "background:#2bb0c6;color:#fff;border-radius:0 3px 3px 0");
} else if (window.__rfFanCardVersion !== VERSION) {
  // eslint-disable-next-line no-console
  console.warn(
    `[rf-fan-card] v${VERSION} was loaded, but v${window.__rfFanCardVersion || "1.7.0 or older"} ` +
      "is already registered and a custom element cannot be replaced, so the OLDER one is what " +
      "you are looking at. Something is serving a stale copy — almost always a dashboard resource " +
      "added by hand under Settings > Dashboards > Resources. Remove it: the integration loads the " +
      "card on its own."
  );
}

/** Visual editor: a native ha-form with a fan entity picker + optional name. */
class RfFanCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) =>
        ({
          entity: "Fan entity (required)",
          name: "Name (optional)",
          layout: "Layout",
          light_entity: "Light entity (override)",
          color_entity: "Colour select (override)",
          sound_entity: "Sound switch (override)",
          calibrate_entity: "Colour calibrate button (override)",
          tile_tap: "Tile tap opens",
        }[s.name] || s.name);
      this._form.addEventListener("value-changed", (e) => {
        this.dispatchEvent(
          new CustomEvent("config-changed", {
            detail: { config: e.detail.value },
            bubbles: true,
            composed: true,
          })
        );
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = [
      { name: "entity", required: true, selector: { entity: { domain: "fan" } } },
      { name: "name", selector: { text: {} } },
      {
        name: "layout",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "full", label: "Full" },
              { value: "compact", label: "Compact" },
              { value: "tile", label: "Tile" },
            ],
          },
        },
      },
      { name: "light_entity", selector: { entity: { domain: "light" } } },
      { name: "color_entity", selector: { entity: { domain: "select" } } },
      { name: "sound_entity", selector: { entity: { domain: "switch" } } },
      { name: "calibrate_entity", selector: { entity: { domain: "button" } } },
      {
        name: "tile_tap",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "card", label: "The full card" },
              { value: "more-info", label: "The more-info dialog" },
            ],
          },
        },
      },
    ];
    this._form.data = this._config;
  }
}

if (!customElements.get("rf-fan-card-editor")) {
  customElements.define("rf-fan-card-editor", RfFanCardEditor);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "rf-fan-card")) {
  window.customCards.push({
    type: "rf-fan-card",
    name: "RF Fan Card",
    description: "Animated card for RF Fan devices (speed, light, colour, timers, sound, direction).",
    preview: true,
    documentationURL: "https://github.com/dasimon135/ha-rf-fan",
  });
}
