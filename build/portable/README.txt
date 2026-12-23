TIME 'TIL IMPACT  {version}
=========================

A countdown to the ground for Star Citizen. When you fly a ship at a planet or moon, a small
glass pill at the top of the screen shows the time until you hit the ground at your current rate
of descent, and warns you (colour, alarm, voice) when you are running out of room to brake.

Unofficial fan project. Not made, endorsed or supported by Cloud Imperium Games or Roberts Space
Industries. Star Citizen is their trademark. Free, and it stays free.


START
  1. In Star Citizen: Options > Comms > Game Telemetry = Yes. (Star Citizen 5.0 or later.)
  2. Run the game in Borderless or Windowed mode (not exclusive Fullscreen).
  3. Double-click "Time Til Impact.cmd". A console window opens; leave it open. Close it to stop.

  Windows may warn about a file from the internet, because this program is not code-signed.
  The source is public: {project_url}

  To see it without the game:  open a command prompt in this folder and run
      "Time Til Impact.cmd" --demo


WHAT IT DOES AND DOES NOT DO
  - It reads the game's official local Telemetry API on your own PC (127.0.0.1:2942). To do that
    it reads the Game Telemetry passphrase from the game's settings files. It never shows, logs
    or sends that passphrase anywhere.
  - It presses no keys, clicks nothing and makes the game do nothing.
  - It sends nothing off your PC and collects nothing. It never goes online.
  - It works at planets and moons only (it needs the height above ground the game reports),
    and only for the seat with the ship's controls.
  - It is an aid, not a guarantee. It sees the ground straight below, not a mountain ahead,
    and it does not know your cargo or damage.


SOUND
  Click the loudspeaker on the pill (hold F in the game to get the mouse pointer): it opens into
  a volume slider. All the way left is mute. Ctrl+Alt+M mutes and un-mutes without the mouse.


YOUR FILES
  Everything this copy writes is in the "data" folder next to this file: your settings, what
  it has learned about your ships' braking, a small log. Nothing is written anywhere else.
  To remove Time 'Til Impact, close it and delete this folder.
  To move to a newer version, unzip it and copy your "data" folder across.

  Settings and everything else: README.md in the "app" folder.


SUPPORT AND PRIVACY CONTACT
  {support}


CREDITS AND LICENCES
  Time 'Til Impact: MIT licence (app\LICENSE).
  Ship braking figures: Star Citizen Wiki API, https://api.star-citizen.wiki
  Star Citizen game API definitions: Cloud Imperium, under their own terms (in app\).
  Python and the two packages it uses: see THIRD-PARTY.txt.
