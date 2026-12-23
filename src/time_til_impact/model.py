"""The arithmetic, with no window, sound, file or network in it.

Words used here:
  descent rate   metres per second towards the ground (positive = going down)
  time to impact height above the terrain / descent rate, i.e. "if nothing changes"
  brake thrust   the strongest slowing-down the ship is believed to manage, in m/s2, before gravity
  brake in       seconds left until full braking must start to stop above the ground
"""
from collections import deque

G0 = 9.80665
MIN_DESCENT = 1.0        # m/s; below this the ship counts as "not descending"
MIN_NET_BRAKE = 1.0      # m/s2; floor so a weak ship on a heavy world still gets numbers

HIDDEN, IDLE, OK, CAUTION, WARNING, TOO_LATE = "hidden", "idle", "ok", "caution", "warning", "too_late"
ORDER = [HIDDEN, IDLE, OK, CAUTION, WARNING, TOO_LATE]
MAYDAY_LINE = "MAYDAY MAYDAY"
BRAKING_LINE = "BRAKING"


class ShipStats:
    """Brake strength per ship from defaults\\ship_stats.json (retro thrusters, in g).

    For some ships the table's retro figure is far too low to be true (their braking is done by
    thrusters the source files under another heading), so a figure below `floor_g` is not used.
    Looked up by the game's class name, then by its display name; when one name fits several
    entries the weakest is taken.
    """

    def __init__(self, table=None):
        self.by_class, self.by_name = {}, {}
        for class_name, row in (table or {}).items():
            retro = row.get("retro") if isinstance(row, dict) else None
            if not isinstance(retro, (int, float)) or isinstance(retro, bool) or not 0 < retro <= 40:
                continue
            self.by_class[class_name.lower()] = float(retro)
            name = str(row.get("name") or "").lower()
            if name:
                self.by_name[name] = min(float(retro), self.by_name.get(name, 99.0))

    def retro_g(self, ship_class, ship_name, floor_g):
        """g, or None when the ship is unknown or its figure is not believable."""
        value = self.by_class.get((ship_class or "").lower())
        if value is None:
            value = self.by_name.get((ship_name or "").lower())
        return value if value is not None and value >= floor_g else None


def format_clock(seconds, max_s=5999.0):
    """MM:SS, rounded down; None -> --:--."""
    if seconds is None:
        return "--:--"
    whole = int(min(max(seconds, 0.0), max_s))
    return "%02d:%02d" % (whole // 60, whole % 60)


def assess(facts, sign, brake_thrust, cfg):
    """One frame's facts -> what to show.

    facts: time_til_impact_telemetry.client.flight_facts() (or None when there is no frame)
    sign:  +1 when the game's vertical speed is positive going up, -1 when it is the other way
    brake_thrust: m/s2
    Returns {"level", "seconds", "brake_in", "clock", "line", "height", "descent"}.
    """
    out = {"level": HIDDEN, "seconds": None, "brake_in": None, "clock": "--:--", "line": "",
           "height": None, "descent": None}
    if not facts or not facts["in_game"] or not facts["in_vehicle"]:
        return out
    if facts["altitude"] is None or facts["radar_altitude"] is None or facts["vertical_speed"] is None:
        return out                      # not near a planet or moon, or no instruments
    if facts["landed"]:
        return out
    height = max(facts["radar_altitude"], 0.0)
    descent = -sign * facts["vertical_speed"]
    out["height"], out["descent"] = height, descent
    if descent < MIN_DESCENT:
        if cfg["show_when_not_descending"]:
            out["level"] = IDLE
        return out
    seconds = height / descent
    out["seconds"] = seconds
    out["clock"] = format_clock(seconds, cfg["max_display_s"])
    out["level"] = OK
    if descent < cfg["alert_min_descent_ms"]:
        return out                      # a slow, controlled descent: timer only, no alarms
    gravity = G0 * (facts["gravity_g"] if facts["gravity_g"] is not None else 1.0)
    net = max(brake_thrust * cfg["safety_factor"] - gravity, MIN_NET_BRAKE)
    stop_distance = descent * descent / (2.0 * net)
    # reaction_s: the ship keeps falling at full rate while the pilot reacts and the thrusters spool up
    brake_in = (height - stop_distance) / descent - cfg["reaction_s"]
    out["brake_in"] = brake_in
    if brake_in <= 0:
        out["level"], out["line"] = TOO_LATE, MAYDAY_LINE
    elif brake_in <= cfg["warning_s"]:
        out["level"], out["line"] = WARNING, "BRAKE NOW"
    elif brake_in <= cfg["caution_s"]:
        out["level"], out["line"] = CAUTION, "BRAKE IN %d s" % int(brake_in)
    return out


class SignCheck:
    """Works out which way the game's vertical speed points, from the altitude it also sends.

    The SDK says "rate of climb or descent" without giving the sign. Altitude above sea level
    does not depend on the terrain, so: when altitude falls while vertical speed is negative,
    negative means down (sign +1). Starts at +1 (the aviation convention) and only flips on
    clear evidence.
    """

    def __init__(self):
        self.sign = 1
        self._score = 0.0
        self._last = None      # (time, altitude)

    def feed(self, when, altitude, vertical_speed):
        if altitude is None or vertical_speed is None:
            self._last = None
            return self.sign
        if self._last is not None:
            dt = when - self._last[0]
            if 0.01 < dt < 0.5:
                rate = (altitude - self._last[1]) / dt
                if abs(rate) > 2.0 and abs(vertical_speed) > 2.0 and abs(rate) < 3000.0:
                    self._score += 1.0 if (rate > 0) == (vertical_speed > 0) else -1.0
                    self._score = max(-40.0, min(40.0, self._score))
                    if self._score <= -20.0:
                        self.sign = -1
                    elif self._score >= 20.0:
                        self.sign = 1
        self._last = (when, altitude)
        return self.sign


class BrakeLearner:
    """Learns each ship's brake thrust by watching the pilot slow down.

    Only while the ship moves mostly straight down (so a pull-up, which changes direction but not
    speed, teaches nothing) it measures how fast the speed drops over half a second, adds the part
    of gravity the engines were also holding against, and keeps the largest value seen per ship
    class. A ship that has never been braked hard therefore warns early, not late.
    """
    WINDOW_S = 0.5
    MAX_PLAUSIBLE = 300.0     # m/s2, about 30 g: anything above is a glitch (teleport, quantum)

    def __init__(self, known=None):
        self.known = dict(known or {})     # ship class -> m/s2
        self.changed = False
        self._samples = deque()            # (time, speed)
        self._ship = None

    def thrust_for(self, ship_class, assumed):
        """The assumed value is a floor: one gentle braking must not make every descent an alarm."""
        return max(self.known.get(ship_class, 0.0), assumed)

    def feed(self, when, facts, sign):
        ship = facts.get("ship_class") if facts else None
        speed = facts.get("speed") if facts else None
        vertical = facts.get("vertical_speed") if facts else None
        usable = (ship and speed is not None and vertical is not None and facts["altitude"] is not None
                  and not facts["landed"] and speed > 10.0 and -sign * vertical > 0.8 * speed)
        if not usable or ship != self._ship:
            self._samples.clear()
            self._ship = ship
            if not usable:
                return
        self._samples.append((when, speed))
        while len(self._samples) > 2 and when - self._samples[1][0] >= self.WINDOW_S:
            self._samples.popleft()
        first_when, first_speed = self._samples[0]
        dt = when - first_when
        if dt < self.WINDOW_S or dt > 2 * self.WINDOW_S:
            return
        slowing = (first_speed - speed) / dt
        if slowing <= 0:
            return
        gravity = G0 * (facts["gravity_g"] if facts["gravity_g"] is not None else 1.0)
        thrust = slowing + gravity * (-sign * vertical / speed)
        if thrust > self.MAX_PLAUSIBLE:
            return
        if thrust > self.known.get(ship, 0.0) * 1.02:
            self.known[ship] = round(thrust, 2)
            self.changed = True
