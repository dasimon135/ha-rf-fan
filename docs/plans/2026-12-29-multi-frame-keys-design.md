# Keys made of several frames

Date: 2026-12-29. Proposal, not agreed yet. No code written.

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
  non-blocking by default on ESP32. The user's script measures it the same way, so his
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
real remote. One user, who has already edited his gateway, does not justify that.

To reopen if several people need it, or if someone shows a remote that sends such a
sequence itself.

## Checked so far

- The integration's own code accepts the chained string in the form check and gives it
  back unchanged after an export and an import (run on the user's two frames).
- The splitting code, compiled on its own, returns his two 64-bit frames and 1050 ms. It
  also handles one frame, three frames and a missing pause.
- The reference gateway with the script below compiles on ESPHome 2026.12.2 (ESP32,
  ESP-IDF).
- **Nothing has been sent on the air.**

## Before the reference YAML changes

1. On the maintainer's gateway: chain two frames and see both take effect. That gateway
   is a raw one, so the test needs either a spare board or a raw version of the split.
2. CI compiles the reference gateway with the new script.
3. The user tries his medium speed. Until then the README says that it was never run on
   the fan that needs it.

## Open question

Ship it in the reference YAML, or first give the snippet to the one person who needs it
and ship it once it has worked for him?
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
