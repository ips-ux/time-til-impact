"""Ties the parts together: telemetry facts in, "what the overlay shows and which sound plays" out.

No window code here, so the whole behaviour is testable without a screen.
"""
import json
import os
import time
from collections import deque

from . import model, paths


def ships_file():
    return os.path.join(paths.state_dir(), "ships.json")


def load_ships():
    """Learned brake thrust per ship class. A missing or damaged file is an empty table."""
    try:
        with open(ships_file(), encoding="utf-8") as handle:
            data = json.load(handle)
        return {k: float(v) for k, v in data.items()
                if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 300}
    except (OSError, ValueError, AttributeError):
        return {}


def save_ships(known):
    tmp = ships_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(known, handle, indent=1, sort_keys=True)
    os.replace(tmp, ships_file())


def take_old_mute_choice():
    """Version 0.4 kept the mute choice in state\\ui.json. -> True or False when that file is there
    (and removes it), else None. The choice now lives in the settings."""
    path = os.path.join(paths.state_dir(), "ui.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            muted = json.load(handle).get("muted") is True
    except (OSError, ValueError, AttributeError):
        muted = False
    try:
        os.remove(path)
    except OSError:
        pass
    return muted


def load_ship_stats():
    """The shipped table (defaults\\ship_stats.json). Missing or damaged: an empty table."""
    try:
        with open(os.path.join(paths.defaults_dir(), "ship_stats.json"), encoding="utf-8") as handle:
            return model.ShipStats(json.load(handle).get("ships"))
    except (OSError, ValueError, AttributeError):
        return model.ShipStats()


class Controller:
    """Call tick() about 20 times a second. `link` only needs a facts() method."""
    HOLD_S = 0.7        # an alarm level is kept this long before it may drop, so it does not flicker
    SAVE_EVERY_S = 10.0
    TREND_S = 0.25      # the margin is compared with its value this long ago
    SHOW_AFTER_S = 0.3  # the panel appears once there has been something to show for this long ...
    HIDE_AFTER_S = 0.7  # ... and leaves once there has been nothing for this long (a bounce on landing is not both)

    def __init__(self, link, cfg, clock=time.monotonic):
        self.link = link
        self.cfg = cfg
        self.clock = clock
        self.sign = model.SignCheck()
        self.learner = model.BrakeLearner(load_ships() if cfg["learn_braking"] else {})
        self.stats = load_ship_stats() if cfg["use_ship_stats"] else model.ShipStats()
        self.brake = (None, cfg["assumed_brake_g"], "assumed")     # (ship name, g, where the figure is from)
        self._last_sequence = None
        self._level = model.HIDDEN
        self._level_since = 0.0
        self._last_save = 0.0
        self._margins = deque()                                    # (time, brake_in)
        self._shown = False
        self._visible_since = None                                 # (visible?, since when)
        self.view = dict(model.assess(None, 1, 0.0, cfg), recovering=False, shown=False)

    def _thrust(self, facts):
        """m/s2 for this ship: the ship table when it has a believable figure, otherwise the assumed
        value raised by anything learned."""
        assumed_g = self.cfg["assumed_brake_g"]
        if not facts or not facts["in_vehicle"]:
            return assumed_g * model.G0
        table_g = self.stats.retro_g(facts["ship_class"], facts["ship_name"], assumed_g)
        if table_g is not None:
            g, source = table_g, "ship table"
        else:
            g = self.learner.thrust_for(facts["ship_class"], assumed_g * model.G0) / model.G0
            source = "learned" if g > assumed_g else "assumed"
        self.brake = (facts["ship_name"] or facts["ship_class"], round(g, 2), source)
        return g * model.G0

    def _recovering(self, now, view):
        """True while a caution or warning is easing off: the margin to the braking point is growing,
        so the pilot is already doing what the text would ask for."""
        if view["brake_in"] is None:
            self._margins.clear()
            return False
        self._margins.append((now, view["brake_in"]))
        while len(self._margins) > 2 and now - self._margins[1][0] >= self.TREND_S:
            self._margins.popleft()
        then, margin = self._margins[0]
        if now - then < self.TREND_S * 0.8:
            return False
        return view["brake_in"] - margin > 0.05

    def tick(self):
        now = self.clock()
        facts, when = self.link.facts()
        if facts is not None and facts["sequence"] != self._last_sequence:
            self._last_sequence = facts["sequence"]
            self.sign.feed(when, facts["altitude"], facts["vertical_speed"])
            if self.cfg["learn_braking"]:
                self.learner.feed(when, facts, self.sign.sign)
        view = model.assess(facts, self.sign.sign, self._thrust(facts), self.cfg)
        easing = self._recovering(now, view)
        # Alarms rise at once and fall only after HOLD_S. Hidden (landed, left the seat) is immediate.
        rank = model.ORDER.index
        if view["level"] == model.HIDDEN or rank(view["level"]) >= rank(self._level):
            if view["level"] != self._level:
                self._level, self._level_since = view["level"], now
        elif now - self._level_since >= self.HOLD_S:
            self._level, self._level_since = view["level"], now
        else:
            view["level"] = self._level          # held: keep what the panel said
            view["line"] = self.view["line"]
            easing = easing or self.view["recovering"]
        view["recovering"] = easing and view["level"] in (model.CAUTION, model.WARNING)
        if view["recovering"]:
            view["line"] = model.BRAKING_LINE
        visible = view["level"] != model.HIDDEN
        if self._visible_since is None or self._visible_since[0] != visible:
            self._visible_since = (visible, now)
        if visible != self._shown and now - self._visible_since[1] >= (self.SHOW_AFTER_S if visible else self.HIDE_AFTER_S):
            self._shown = visible
        view["shown"] = self._shown        # steadied; "level" itself (and with it the alarms) is never delayed
        self.view = view
        if self.learner.changed and now - self._last_save >= self.SAVE_EVERY_S:
            self.flush()
            self._last_save = now
        return view

    def flush(self):
        if self.learner.changed:
            try:
                save_ships(self.learner.known)
                self.learner.changed = False
            except OSError:
                pass
