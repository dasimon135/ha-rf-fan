# Card: the full layout, everyday controls first

Date: 2026-12-25. Agreed with the maintainer on a clickable mockup before any code.

## Why

Every button of the full card had the same weight, so the direction, set once a
season, competed with the lamp. The speeds were 12 px bars without a number. Power
was reachable only by tapping the picture, which nothing said. A stopped fan kept two
buttons lit. A running timer lit none.

## What is in sight

1. A small animated fan, the name, the state and the time a timer ends, a power button.
2. Numbered speeds, 48 px high. The slider stays above ten speeds.
3. The lamp, with its colours beside it once it is on. On the maintainer's instance the
   colour is the only one of the secondary settings that moved in two weeks.
   More than four colours take a line of their own.
4. Brightness, on a lamp that has it.
5. The timers, with the running one lit.

## What is folded

Direction, airflow, sound, extra keys, colour recalibration. The folded line sums up
the first three. It is folded again at each page load: nothing is stored.

## Decisions

- **The colour row leaves when the lamp is off.** Until now it stayed, greyed, with a
  tooltip saying why (#29). The lamp button now reads "Light off" right there. When the
  select is unavailable and the lamp is not known to be off, the greyed row and its
  reason are kept.
- **Which timer runs is deduced**: the switch-off time minus the moment it was set, or
  minus the last press of the button. No match lights nothing.
- **Selected states are a tint under the theme's text colour.** White on amber, and on
  the default accent, was hard to read.
- `compact` and `tile` keep their look. Every configuration key stays valid.
