# Known issues and limits (1.0 Beta)

Time 'Til Impact is new. It has been flown on one PC (Windows 11, Star Citizen 5.0, a 3440x1440
screen at 100 % scaling). It has not yet been run on anyone else's.

## It is an aid, not a guarantee
- Time to impact is your height above the ground straight below, divided by your rate of descent.
  It does not see a mountain ahead of a ship flying level, and it assumes the rate stays as it
  is: a ship still speeding up will hit sooner than shown.
- The braking point counts retro thrust only (a nose-first dive). The game's API does not say
  which way the ship points, so a belly-first descent, which brakes with other thrusters, is not
  told apart.
- It works at planets and moons only. The API gives no distance to stations, asteroids or ships.
- The game sends this data only to a seat with the ship's controls. Passengers get nothing.

## The ship table
- Braking figures are for game build 4.10.3 (the newest extract the Star Citizen Wiki had when
  the table was made). Ships changed or added since are wrong or missing; a missing ship is
  counted at the assumed 2 g until the mod has watched you brake harder.
- Figures are for a ship without cargo. A loaded or damaged ship brakes worse than the mod
  expects, so its warnings come late.
- For about 40 ships (Gladius, Avenger, Sabre, C2 and others) the source's retro figure is too
  low to be true. They are counted at `assumed_brake_g` (2 g) and get early warnings until the
  mod has learned better from your own braking.
- Ships are matched by the game's class name, then its display name. This has been seen working
  for the Origin 300i. If the game names a ship differently from the Wiki it falls back to the
  assumed figure. The console line `ship: ..., braking counted at ... (ship table | learned |
  assumed)` shows which happened; a report with that line helps.

## The pill
- It is a normal window above the game. In exclusive Fullscreen the game covers it; use
  Borderless or Windowed.
- It is centred on the main screen. Choosing another screen is not built.
- The blur behind it uses a Windows feature that Microsoft does not document
  (`SetWindowCompositionAttribute`). Seen working on Windows 11 only. Where Windows cannot do it,
  the pill is dark glass without blur. `"glass_blur": false` turns it off.
- Windows blurs behind rectangles only, so along the curved ends a band one to three pixels wide
  inside the rim is tinted but not blurred.
- The typeface is Bahnschrift (part of Windows 10 and 11); without it, Segoe UI.

## Sound
- The sound control is clicked with the Windows mouse pointer. If a click on it does not arrive
  while you hold F in the game, use the hotkey (Ctrl+Alt+M) and tell us.
- While the mod runs, the mute hotkey belongs to it: the combination reaches neither the game nor
  other programs. If another program already has it, the console says so and there is no hotkey.
- A new volume takes about a third of a second to come into use; the beep that confirms it comes
  after that.
- The voice says "Abort" while the pill says `MAYDAY MAYDAY`.
- The alarm intervals are fixed; they are not settings yet.

## The download
- It is not code-signed. Windows shows a warning for files from the internet, and Windows 11
  PCs with Smart App Control switched on will refuse to run it.
- There is no installer, tray icon or updater yet. The portable copy carries its own Python
  (about 50 MB unpacked). A newer version is a new download; copy your `data` folder across.
- A console window stays open while it runs. Closing it stops the mod.

## If something looks wrong
`data\logs\time-til-impact.log` records every time the pill appears and leaves, with what the game
reported at that moment. Send it with your report: support@jvckpot.com
