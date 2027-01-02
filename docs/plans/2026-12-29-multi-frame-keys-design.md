# Keys made of several frames

Date: 2026-12-29. Proposal: the reference YAML has not changed. To test it on your own
fan, go to [Trying it on a real fan](#trying-it-on-a-real-fan).

## The need

One user, stiney31, on six Hunter fans driven until now by a Bond Bridge
([post 55](https://community.home-assistant.io/t/1017083/55)). Medium speed takes two
different 64-bit frames, 1050 ms apart. RF Fan sends one frame per key, so medium runs
from a separate script and the fan entity never knows about it.

The script proves the two frames and the pause work. It does not say whether the
original remote sends them the same way: the codes come from the Bond.

## Proposal: the gateway does the chaining

The integration stores a code and hands it back without reading it. So a code can
already be written as

    1:<bits>>1050>1:<bits>

meaning frame, pause in milliseconds, frame, and so on. The gateway splits it. The
integration does not change.

What this gives without any work on our side:

- medium is a real speed of the fan entity, on the card, in automations and in Assist;
- the declaration file exports and imports it as it is, format 1;
- a code stays opaque to Home Assistant, and the entry needs no migration.

What is written: the send part of `esphome/rf_fan_example.yaml`, and a README section.

### In the gateway

The `transmit_rf_fan` action hands `code` and `repeat_count` to a script that loops
over the frames.

- The script is `mode: queued`. Another command given during the pause waits for its
  turn, then goes out. The last command always wins, and no frame lands in the middle
  of a sequence. The cost: "off" pressed during the pause leaves about a second late.
- `repeat_count` applies to each frame, as in the user's script.
- The pause runs from the start of a frame, not from its end: ESPHome's transmitter is
  non-blocking by default on ESP32. The user's script measures it the same way, so that
  1050 carries over.
- A code without `>` is one frame and is sent as today.

### Limits, to be stated in the README

- **Reflash first.** An older gateway reads every character as a bit and would send
  nonsense for a chained code.
- **Typed by hand.** Guided learning keeps one frame per key.
- **Not followed from the real remote.** The gateway reports two separate frames, and
  neither equals the chained code. If one of them is also another key's code, a press on
  the remote sets that other key's state. Commands from Home Assistant are not affected:
  the radio does not hear itself send.
- **Not for a toggle or a step key.** Nothing forbids it, but the odd-repeat rule and the
  step count were not designed for two different frames.
- **rc_switch gateway only** at first. The raw and RadioLib gateways would need the same
  change, and nobody has asked.

## Rejected: chaining inside the integration

It would need its own syntax or a list of frames in the entry, a form to type it, a
second declaration format that older versions refuse, a lock so that another command
cannot cut a sequence, and echo and duplicate checks on each frame. Its two real
advantages are working on every gateway without a reflash, and being able to follow the
real remote. One user, who has already edited their gateway, does not justify that.

To reopen if several people need it, or if someone shows a remote that sends such a
sequence itself.

## Checked so far

- The integration's own code accepts the chained string in the form check and gives it
  back unchanged after an export and an import (run on the user's two frames).
- The splitting code, compiled on its own, returns the user's two 64-bit frames and 1050 ms. It
  also handles one frame, three frames and a missing pause.
- The reference gateway with the script below compiles on ESPHome 2026.12.2 (ESP32,
  ESP-IDF).
- **Nothing has been sent on the air.**

## Before the reference YAML changes

1. On the maintainer's gateway: chain two frames and see both take effect. That gateway
   is a raw one, so the test needs either a spare board or a raw version of the split.
2. CI compiles the reference gateway with the new script.
3. The user tries the medium speed. Until then the README says that it was never run on
   the fan that needs it.

## Open question

Ship it in the reference YAML, or first give the snippet to the one person who needs it
and ship it once it has worked for them?
Recommended: the snippet first. It costs one forum reply, and it is the only test that
involves the real fan.

## The YAML that was compiled

Under the `transmit_rf_fan` service:

```yaml
      then:
        - script.execute:
            id: send_code
            payload: !lambda "return code;"
            repeats: !lambda "return repeat_count;"
```

and at the top level:

```yaml
script:
  # One key at a time: a press made during a pause waits for its turn.
  - id: send_code
    mode: queued
    max_runs: 10
    parameters:
      payload: string
      repeats: int
    then:
      - repeat:
          # "<code>" or "<code>><pause in ms>><code>...": frames sit at even places.
          count: !lambda "return (std::count(payload.begin(), payload.end(), '>') / 2) + 1;"
          then:
            - remote_transmitter.transmit_rc_switch_raw:
                transmitter_id: rf_transmitter
                code: !lambda |-
                  size_t from = 0;
                  for (uint32_t skip = iteration * 2; skip > 0; skip--)
                    from = payload.find('>', from) + 1;
                  const std::string raw = payload.substr(from, payload.find('>', from) - from);
                  const size_t sep = raw.find(':');
                  return sep == std::string::npos ? raw : raw.substr(sep + 1);
                protocol: ${rc_protocol}
                repeat:
                  times: !lambda "return repeats;"
                  wait_time: 10ms
            - delay: !lambda |-
                size_t from = 0;
                for (uint32_t skip = iteration * 2 + 1; skip > 0; skip--) {
                  from = payload.find('>', from);
                  if (from == std::string::npos) return 0;
                  from++;
                }
                return atoi(payload.c_str() + from);
```

## Trying it on a real fan

For a gateway built from [`esphome/rf_fan_example.yaml`](../../esphome/rf_fan_example.yaml).
RF Fan itself needs no update. The example code is the medium speed from post 55; use your
own two frames for another remote.

**This compiles, but it has never driven a fan.** Keep a copy of your current gateway YAML
so that you can go back.

### 1. Change the gateway YAML

Take the two blocks from [The YAML that was compiled](#the-yaml-that-was-compiled):

- the first replaces everything under `then:` in the `transmit_rf_fan` service;
- the second goes at the top level. If you already have a `script:` block, add
  `- id: send_code` and what follows to it, since a second `script:` key is an error.

Then compare two things with your old YAML:

- **`protocol:`** If you replaced `${rc_protocol}` with your own timings, copy those lines
  over unchanged. With other timings the fan may stop responding.
- **`transmitter_id:`** It must be the `id` of your own `remote_transmitter`.

### 2. Flash it, then try a speed that already works

A code made of one frame should behave exactly as before. If it does not, stop here, go
back to your old YAML and report what the ESPHome log shows.

### 3. Send medium once, by hand

In **Settings → Tools → Actions** (**Developer tools** before Home Assistant 2026.8), in
YAML mode:

```yaml
action: esphome.rf_fan_gateway_transmit_rf_fan
data:
  action: medium
  code: "1:1000001101010111110100010001110101110100100000100001011111011110>1050>1:1000001101010111110100010001110101110100100100000001011011111110"
  repeat_count: 6
```

The code is the first frame, the pause in milliseconds and the second frame, separated by
`>`. `rf_fan_gateway` is the example's device name with underscores; use yours.

### 4. If the fan goes to medium, store the code in RF Fan

1. On the fan's entry, open **Reconfigure → Relearn RF codes**.
2. Tick the speed that is your medium and choose **Paste the codes manually**.
3. Paste the code from step 3, without the quotes.
4. Under **Configure**, set **RF repeat count** to the value that worked in step 3. The
   default is 3, and the setting applies to every key of that fan.

Medium then works from the fan entity, the card and automations. A press on the original
remote is still not recognised as medium (see [Limits](#limits-to-be-stated-in-the-readme)).

### What to report

- Did the single-frame speeds still work after step 2?
- Did the fan go to medium in step 3, every time or only sometimes?
- Your ESPHome version and, if something failed, the log lines around the press.
