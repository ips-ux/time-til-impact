"""Settings = defaults\\settings.json (ships with the mod) overlaid by data\\settings.json (the player's).

A missing, unreadable or malformed player file, or a value of the wrong type or out of range, never
stops the mod: the default is used and the problem is returned as a line of text.
"""
import json
import os

from . import paths

# key -> (type, lowest, highest); bool keys have no range
RULES = {
    "show_when_not_descending": (bool, None, None),
    "sound": (bool, None, None),
    "learn_braking": (bool, None, None),
    "use_ship_stats": (bool, None, None),
    "glass_blur": (bool, None, None),
    "muted": (bool, None, None),
    "volume": (float, 0.0, 1.0),
    "scale": (float, 0.5, 4.0),
    "opacity": (float, 0.2, 1.0),
    "top_offset_px": (int, 0, 4000),
    "caution_s": (float, 1.0, 120.0),
    "warning_s": (float, 0.5, 60.0),
    "alert_min_descent_ms": (float, 0.0, 500.0),
    "assumed_brake_g": (float, 0.2, 30.0),
    "safety_factor": (float, 0.3, 1.0),
    "reaction_s": (float, 0.0, 5.0),
    "max_display_s": (float, 10.0, 5999.0),
    "mute_hotkey": (str, None, None),
}


def _read(path):
    with open(path, encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def defaults():
    return _read(os.path.join(paths.defaults_dir(), "settings.json"))


def load(player_file=None):
    """Returns (settings, problems)."""
    values, problems = defaults(), []
    path = player_file or paths.settings_file()
    if not os.path.exists(path):
        return values, problems
    try:
        player = _read(path)
    except (OSError, ValueError) as error:
        return values, ["settings.json could not be read (%s); using the defaults" % error]
    for key, value in player.items():
        if key not in RULES:
            problems.append("settings.json: unknown setting '%s' ignored" % key)
            continue
        kind, low, high = RULES[key]
        if kind is bool:
            ok = isinstance(value, bool)
        elif kind is str:
            ok = isinstance(value, str) and len(value) <= 40
        else:
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high
            if ok and kind is int and int(value) != value:
                ok = False
        if not ok:
            wanted = "true or false" if kind is bool else "a short text" if kind is str \
                else "a number from %s to %s" % (low, high)
            problems.append("settings.json: '%s' must be %s; using %r" % (key, wanted, values[key]))
            continue
        values[key] = kind(value)
    if values["warning_s"] >= values["caution_s"]:
        problems.append("settings.json: 'warning_s' must be below 'caution_s'; using the defaults for both")
        base = defaults()
        values["warning_s"], values["caution_s"] = base["warning_s"], base["caution_s"]
    return values, problems


def save(changes):
    """Writes these values into the player's settings.json and leaves everything else in it alone.
    -> None, or a line of text saying why nothing was saved."""
    path = paths.settings_file()
    try:
        current = _read(path) if os.path.exists(path) else {}
    except (OSError, ValueError) as error:
        return "settings.json could not be read (%s), so the change was not saved" % error
    current.update(changes)
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2)
            handle.write("\n")
        os.replace(path + ".tmp", path)
    except OSError as error:
        return "settings.json could not be written (%s)" % error
    return None
