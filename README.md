# Time 'Til Impact

A countdown to the ground for Star Citizen. When you fly a ship at a planet or moon, a small pill
at the top of the screen shows `TIME 'TIL IMPACT  MM:SS`: your height above the terrain divided by how fast
you are descending. As the last moment to brake comes closer it turns amber (`BRAKE IN 5 s`), then
pulses red (`BRAKE NOW`), then `MAYDAY MAYDAY`. Each stage has its own alarm and a spoken
warning, ending in a repeated "Abort!".

It reads the game's official local Telemetry API (Star Citizen 5.0 and later) and nothing else. It
presses no keys, clicks nothing, makes the game do nothing, and sends nothing off your PC.

**Unofficial fan project. Not made, endorsed or supported by Cloud Imperium Games or Roberts Space
Industries.** Star Citizen is their trademark. Support: support@jvckpot.com

Status: **1.0 Beta** (`1.0.0-beta.1`), the first public build. Known limits: `docs/KNOWN_ISSUES.md`.

![The pill in four states: descending, caution, mayday, and with the volume slider open](docs/pill.png)

## What you need
- Windows 10 or 11, Star Citizen 5.0 or later in **Borderless** or **Windowed** mode.
- In the game: Options > Comms, FOIP, VR & Head Tracking > **Game Telemetry = Yes**.
  ("Game Telemetry Actions" can stay off: this mod never triggers anything.)

## Download and start
1. Download `time-til-impact-portable-<version>.zip` from this project's Releases page and unzip it
   anywhere.
2. Double-click `Time Til Impact.cmd`. A console window opens; leave it open, close it to stop.
   `"Time Til Impact.cmd" --demo` shows it without the game.

The portable copy needs nothing installed and writes only into its own `data` folder. It is not
code-signed, so Windows warns about it (see `docs/KNOWN_ISSUES.md`).

## Run from source
```
uv venv .venv --python 3.12
uv pip install --python .venv -r requirements-runtime.txt pytest
tools\run-dev.cmd --demo          a scripted dive, no game needed
tools\run-dev.cmd --demo crash    the same, without braking
tools\run-dev.cmd                 the real thing
```
Close the console window to stop. Add `--mute` for no tones.

## What the panel shows
A pill 300 by 46 pixels (at `scale` 1.0): the clock, a line of text, height above the ground
(`ALT`), rate of descent (`V/S`), a bar that fills as the braking point comes closer (full = brake
now), and a sound button. It grows out of a dot when it appears and shrinks away when it leaves.

| Pill | Meaning |
|---|---|
| not there | on foot, landed, in space away from a planet or moon, or the game is not reachable |
| dim `--:--` | flying at a planet, not descending |
| blue `00:42` | descending; 42 seconds to the ground at this rate |
| amber, `BRAKE IN 5 s` | full braking must start within `caution_s` seconds |
| red, pulsing, `BRAKE NOW` | within `warning_s` seconds |
| `BRAKING`, steady, no sound | you are in the amber or red zone and slowing fast enough that your margin is growing |
| bright red, pulsing fast, `MAYDAY MAYDAY` | by the mod's figures the ship can no longer stop before the ground |

Warnings need a descent of at least `alert_min_descent_ms`, so an ordinary landing shows the timer
without alarms. The pill appears once there has been something to show for a third of a second and
leaves 0.7 s after there is nothing, so a bounce on landing does not make it flicker.

## Sound: volume and mute
Click the round loudspeaker at the right end of the pill (in the game, hold F to get the mouse
pointer). The pill grows to the right and the button becomes a volume slider:

- drag the slider, or click anywhere on it, to set the volume; letting go sounds one beep at the
  new volume. All the way left is mute.
- click the loudspeaker again to mute or un-mute.
- leave it alone for three seconds and it closes.

Clicks anywhere else on the pill go through to the game. The `mute_hotkey` (Ctrl+Alt+M unless you
change it) mutes and un-mutes without the mouse; while the mod runs, that key combination does not
reach the game or any other program.

Muted, the pill keeps working and makes no sound at all. Volume and mute are remembered: the mod
writes them into your `settings.json` and leaves everything else in that file alone.

## The glass
The pill blurs what is behind it, like frosted glass, and lays a tint, a grain and edge light on
top. The blur is done by Windows; `"glass_blur": false` turns it off and gives a darker pill
instead (the mod also falls back to that by itself where Windows cannot do it).

## How the braking point is worked out
The mod needs to know how hard your ship can brake. In this order:
1. **The ship table** (`defaults\ship_stats.json`): each ship's retro-thruster strength, taken from
   the Star Citizen Wiki's extract of the game files. When the mod sees your ship it prints the
   figure it uses, for example `ship: Origin 300i, braking counted at 4.41 g (ship table)`.
2. For a ship that is not in the table, or whose figure there is too low to be true (below
   `assumed_brake_g`; this is the case for about 40 ships, the Gladius and Avenger among them), it
   assumes `assumed_brake_g`, and raises that after it has watched you brake harder.

From that figure it takes `safety_factor`, subtracts the local gravity, and adds `reaction_s` for you
to react. Retro thrust is the cautious choice: it is what stops a ship diving nose-first. A ship that
pulls up and uses its main engines stops sooner than the mod expects.

## Sounds
Recorded alarms and voice lines, in `defaults\sounds\`. The mod decides when each plays:

| When | Alarm | Voice |
|---|---|---|
| the pill appears (never when it leaves) | | `initiate-TTI`, once |
| amber (`BRAKE IN n s`) | `alarm-level-1` every 1.5 s | `warning-female`, once |
| red (`BRAKE NOW`) | `alarm-level-2`, faster as the braking point comes closer | `danger-female`, once |
| `MAYDAY MAYDAY` | `alarm-level-2` back to back | `abort-female`, again and again with a short pause |
| `BRAKING` | silent | a word already started finishes |

To use your own recording, put a WAV file with the same name (for example `abort-female.wav`) in
`%LOCALAPPDATA%\TimeTilImpact\sounds\`. A file the mod cannot read is reported in the console and
the shipped one is used. Silence at the start and end of a recording is cut off, and `volume` in
the settings applies to all of them.

## Settings
Create `%LOCALAPPDATA%\TimeTilImpact\settings.json` with only the keys you want to change, for
example `{"scale": 1.5, "sound": false}`. A mistake in the file is reported in the console and the
default is used.

| Key | Default | Meaning |
|---|---|---|
| `show_when_not_descending` | true | show the grey `--:--` panel while flying level or climbing |
| `sound` | true | false: no sound at all, and the mute button stays crossed out |
| `volume` | 0.6 | 0 to 1; the slider on the pill writes this |
| `muted` | false | the slider and the hotkey write this |
| `glass_blur` | true | blur the screen behind the pill |
| `scale` | 1.0 | pill size, 0.5 to 4 |
| `opacity` | 0.88 | 0.2 to 1 |
| `top_offset_px` | 40 | distance from the top of the screen |
| `caution_s` | 8 | amber this many seconds before the last moment to brake |
| `warning_s` | 3 | red this many seconds before it |
| `alert_min_descent_ms` | 20 | no warnings below this descent rate, in metres per second |
| `assumed_brake_g` | 2.0 | braking strength assumed for a ship, in g, until the mod has seen better |
| `safety_factor` | 0.8 | share of that strength the mod counts on |
| `reaction_s` | 1.0 | seconds allowed for you to react and the thrusters to respond |
| `use_ship_stats` | true | use the shipped table of each ship's retro thrust (`defaults\ship_stats.json`) |
| `learn_braking` | true | remember the hardest braking seen per ship |
| `max_display_s` | 5999 | the largest time shown (99:59) |
| `mute_hotkey` | ctrl+alt+m | key combination that mutes and un-mutes; needs ctrl, alt or win plus a letter, digit or F-key; `""` for none |

## Where your data lives
Portable copy: the `data` folder beside `Time Til Impact.cmd`. Run from source:
`%LOCALAPPDATA%\TimeTilImpact\`. In it: `settings.json` (yours), `state\ships.json` (braking learned per
ship; delete it to start over), `state\game.json` (where the game was last found),
`logs\` (when the pill appeared and left, for finding faults), `sounds\` (your
own recordings, if any), `cache\` (the recordings converted for playing; safe to delete).

These folders are declared in `mod.json` (`player_data`), which is what a mod loader reads to show
and clean up what this mod has stored.

## Licence
MIT (`LICENSE`). The Star Citizen SDK files in `src\time_til_impact_telemetry\proto` and `sc` are
Cloud Imperium's, under their own terms in that folder.

The ship braking figures in `defaults\ship_stats.json` come from the
[Star Citizen Wiki API](https://api.star-citizen.wiki) (game data, free for non-commercial use, credit
asked). The recordings in `defaults\sounds` were made for this mod and are under the same MIT licence.

## For developers
Layout and rules: the mod standard this project is the reference copy of (`MOD_STANDARD.md`, published with the mods site). Tests: `.venv\Scripts\python -m pytest`. App zip:
`python build\build_app.py`. Portable copy with its own Python:
`python build\build_portable.py --project-url <public page>`. Ship table after a game patch: `python tools\fetch_ship_stats.py` (the
only thing here that goes online, and it is not part of what players get).
