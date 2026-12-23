"""The on-screen panel: a small pill of frosted glass at the top of the screen.

It is an ordinary Windows window drawn above the game, not something inside the game: it needs the
game in Borderless or Windowed mode (an exclusive Fullscreen game covers every other window).

Clicks pass straight through the pill. The one exception is the round sound button at its right
end, which is a second, invisible window lying exactly over the drawn button. Clicking it opens
the volume drawer: the pill grows to the right and the button stretches into a slider.

The pill's left part never changes size or place: every item sits at a fixed spot and the clock's
five characters each have their own cell. It grows out of a dot when it appears and shrinks back
into one when it leaves.
"""
import math
import time

from . import model, win

# ---- the design, in units (one unit = one pixel at 100 % display scaling and scale 1.0)
WIDTH, HEIGHT = 300.0, 46.0
DRAWER = 112.0                  # how far the pill grows to the right for the volume slider
PAD = 22.0                      # room around the pill for its shadow, its glow and the springs' overshoot
CLOCK_LEFT, DIGIT, COLON = 17.0, 13.5, 7.0
DIVIDER_X = 91.0
TEXT_LEFT, TEXT_RIGHT = 101.0, 252.0
BUTTON_X, BUTTON_R = WIDTH - 23.0, 14.0
TRACK_FROM, TRACK_TO = 2 * BUTTON_R + 6.0, 2 * BUTTON_R + DRAWER - 13.0     # inside the slider, from its left end
KNOB_R = 7.5
FONTS = ("Bahnschrift", "Segoe UI")
TITLE = "TIME 'TIL IMPACT"

IN_S, OUT_S = 0.42, 0.26        # how long the pill takes to appear and to leave
OPEN_S, CLOSE_S = 0.36, 0.24    # the volume drawer
CLOSE_AFTER_S = 3.0             # the drawer closes by itself this long after it was last touched
ACCENT = {model.IDLE: 0x9DB4C0, model.OK: 0x6FE3FF, model.CAUTION: 0xFFB938,
          model.WARNING: 0xFF5A47, model.TOO_LATE: 0xFF3B30}
PULSE_HZ = {model.WARNING: 2.5, model.TOO_LATE: 4.0}
GLASS_TOP, GLASS_BOTTOM = 0x2C3540, 0x0A0E13
WHITE = 0xF4F8FA
MUTED_RED = 0xFF6B5E
# The frosted area is built from rectangles (Windows cannot blur behind a rounded shape):
# (how far from the pill's middle line the band reaches, as a share of half its height).
BAND_EDGES = (0.35, 0.57, 0.74, 0.87, 0.96)


def bar_share(view, cfg):
    """How full the margin bar is: empty with time in hand, full at the braking point."""
    if view["level"] == model.TOO_LATE:
        return 1.0
    if view.get("brake_in") is None:
        return 0.0
    return max(0.0, min(1.0, 1.0 - view["brake_in"] / (2.0 * cfg["caution_s"])))


def readouts(view):
    """The two small figures: height above ground and rate of descent."""
    height, descent = view.get("height"), view.get("descent")
    if height is None:
        return "ALT ----- M", "V/S ---- M/S"
    return "ALT %5d M" % min(height, 99999), "V/S %4d M/S" % max(-999, min(descent, 9999))


def pulse(level, now, recovering=False):
    """0..1, rising and falling smoothly; 0 for levels that do not pulse."""
    if level not in PULSE_HZ or recovering:
        return 0.0
    return 0.5 - 0.5 * math.cos(2 * math.pi * PULSE_HZ[level] * now)


def spring(p, opening):
    """0..1 -> 0..1. Opening eases out and runs a little past 1 before settling; closing is plain."""
    p = max(0.0, min(1.0, p))
    if opening:
        t = p - 1.0
        return 1.0 + 2.2 * t * t * t + 1.2 * t * t
    return p * p * (3.0 - 2.0 * p)


class Motion:
    """A value that runs between 0 and 1 at a set pace in each direction."""

    def __init__(self, up_s=IN_S, down_s=OUT_S):
        self.up_s, self.down_s = up_s, down_s
        self.progress = 0.0
        self.entering = False

    def step(self, wanted, seconds):
        self.entering = bool(wanted)
        change = seconds / (self.up_s if wanted else self.down_s)
        self.progress = min(1.0, self.progress + change) if wanted else max(0.0, self.progress - change)
        return self.progress

    @property
    def moving(self):
        return 0.0 < self.progress < 1.0

    @property
    def eased(self):
        return spring(self.progress, self.entering)


def pose(progress, entering):
    """-> (width share, lift in units, pill opacity, content opacity).

    Appearing, the pill fades in as a dot, springs open slightly past its width and settles, and
    its content fades in last. Leaving runs the other way without the spring."""
    p = max(0.0, min(1.0, progress))
    grow = spring(p, entering)
    return grow, (1.0 - min(1.0, grow)) * 10.0, min(1.0, p / 0.22), max(0.0, min(1.0, (p - 0.55) / 0.45))


def pill_box(progress=1.0, entering=True, drawer=0.0):
    """-> (x, y, width) of the pill on its canvas, in units. `drawer`: 0 closed .. 1 open (may overshoot)."""
    grow, lift, _, _ = pose(progress, entering)
    base = HEIGHT + (WIDTH - HEIGHT) * grow
    return PAD + (WIDTH - base) / 2.0, PAD - lift, base + DRAWER * drawer * min(1.0, grow)


def blur_bands(x, y, width, height):
    """Rectangles that together fill a pill shape from the inside, none overlapping: [(x, y, w, h)].
    The widest band lies across the middle; narrower ones stack above and below it."""
    radius = height / 2.0
    bands, inner = [], 0.0
    for edge in BAND_EDGES:
        inset = radius - math.sqrt(max(0.0, radius * radius - (edge * radius) ** 2))
        if width - 2 * inset <= 0:
            break
        if inner == 0.0:
            bands.append((x + inset, y + radius - edge * radius, width - 2 * inset, 2 * edge * radius))
        else:
            tall = (edge - inner) * radius
            bands.append((x + inset, y + radius - edge * radius, width - 2 * inset, tall))
            bands.append((x + inset, y + radius + inner * radius, width - 2 * inset, tall))
        inner = edge
    return bands


def slider_value(x):
    """A place on the open slider (units from its left end) -> volume 0..1."""
    return max(0.0, min(1.0, (x - TRACK_FROM) / (TRACK_TO - TRACK_FROM)))


class Drawer:
    """The volume drawer: closed it is the round button, open it is a slider. No drawing here.

    pointer() takes what the mouse does on it and returns what the mod should do:
    None, ("mute",) to switch mute, or ("volume", 0..1, final) while and after dragging."""

    def __init__(self, volume=0.6):
        self.motion = Motion(OPEN_S, CLOSE_S)
        self.open = False
        self.dragging = False
        self.volume = volume
        self._touched = 0.0

    def pointer(self, kind, x, now):
        self._touched = now
        if kind == "down":
            if not self.open:
                self.open = True
                return None
            if x is not None and x < 2 * BUTTON_R:
                return ("mute",)
            self.dragging = True
        if self.dragging and x is not None and kind in ("down", "move"):
            self.volume = slider_value(x)
            return ("volume", self.volume, False)
        if kind == "up" and self.dragging:
            self.dragging = False
            if x is not None:
                self.volume = slider_value(x)
            return ("volume", self.volume, True)
        return None

    def step(self, seconds, now, hover=False, panel_there=True):
        """Moves the animation on; closes the drawer when it was left alone or the pill is leaving."""
        if hover or self.dragging:
            self._touched = now
        if self.open and not self.dragging and (not panel_there or now - self._touched >= CLOSE_AFTER_S):
            self.open = False
        return self.motion.step(self.open, seconds)


def draw(canvas, k, view, cfg, progress=1.0, entering=True, now=0.0, muted=False, hover=False, sound=True,
         drawer=0.0, volume=0.6, frosted=False):
    """Paints the pill for one moment onto a canvas of (WIDTH + DRAWER + 2 PAD) x (HEIGHT + 2 PAD) units.

    drawer: how far the volume drawer is open (0..1, may overshoot slightly).
    frosted: True when the screen behind is being blurred, so the glass can be much clearer."""
    c = canvas
    c.clear()
    grow, lift, shell, content = pose(progress, entering)
    if shell <= 0.0:
        return
    level = view["level"] if view["level"] in ACCENT else model.IDLE
    recovering = bool(view.get("recovering"))
    beat = pulse(level, now, recovering)
    accent = ACCENT[level]
    alarm = level in (model.CAUTION, model.WARNING, model.TOO_LATE)
    x0, y0, width = pill_box(progress, entering, drawer)

    def u(value):
        return value * k

    def tone(rgb, opacity):
        return win.argb(rgb, opacity * shell)

    def ink(rgb, opacity=1.0):
        return win.argb(rgb, opacity * shell * content)

    # ---- under the glass: a soft shadow, and a glow in the alarm colour
    for step in range(8, 0, -1):
        path = c.pill(u(x0 - step * 0.9), u(y0 - step * 0.9 + 3.5), u(width + 1.8 * step), u(HEIGHT + 1.8 * step))
        c.fill(path, tone(0x000000, 0.034))
        c.free_path(path)
    glow = {model.CAUTION: 0.10, model.WARNING: 0.10 + 0.22 * beat, model.TOO_LATE: 0.16 + 0.34 * beat}.get(level, 0.0)
    if glow:
        for step in (7, 5, 3, 1.5):
            path = c.pill(u(x0 - step), u(y0 - step), u(width + 2 * step), u(HEIGHT + 2 * step))
            c.fill(path, tone(accent, glow * 0.36))
            c.free_path(path)

    # ---- the glass body: a dark tint (clearer when the background is really blurred), then light on it
    tint = {model.CAUTION: 0.14, model.WARNING: 0.18 + 0.20 * beat, model.TOO_LATE: 0.44 + 0.36 * beat}.get(level, 0.04)
    clear_top, clear_bottom = (0.40, 0.60) if frosted else (0.76, 0.88)
    if level == model.TOO_LATE:
        clear_top, clear_bottom = clear_top + 0.22, clear_bottom + 0.14       # the last stage must read at a glance
    body = c.pill(u(x0), u(y0), u(width), u(HEIGHT))
    c.fill(body, tone(win.mix(GLASS_TOP, accent, tint), clear_top), tone(win.mix(GLASS_BOTTOM, accent, tint), clear_bottom),
           u(y0), u(y0 + HEIGHT))
    c.clip(body)
    c.draw_grain(u(PAD - 2), u(y0))                                            # fine speckle, as frosted glass has
    sheen = c.pill(u(x0 + 1.5), u(y0 + 1.0), u(width - 3), u(HEIGHT * 0.52))
    c.fill(sheen, tone(0xFFFFFF, 0.17), tone(0xFFFFFF, 0.0), u(y0), u(y0 + HEIGHT * 0.54))
    c.free_path(sheen)
    base = pill_box(progress, entering, 0.0)[2]        # the light is fixed to the pill, not to the drawer
    spot = c.ellipse(u(x0 + base * 0.04), u(y0 - HEIGHT * 0.55), u(base * 0.46), u(HEIGHT * 1.05))       # light from above left
    c.fill_glow(spot, tone(0xFFFFFF, 0.20), win.argb(0xFFFFFF, 0.0))
    c.free_path(spot)
    under = c.ellipse(u(x0 + base * 0.12), u(y0 + HEIGHT * 0.58), u(base * 0.76), u(HEIGHT * 0.95))      # colour welling up from below
    c.fill_glow(under, tone(accent, (0.30 + 0.25 * beat) if alarm else 0.16), win.argb(accent, 0.0))
    c.free_path(under)
    shade = c.pill(u(x0), u(y0 + HEIGHT * 0.5), u(width), u(HEIGHT * 0.5))
    c.fill(shade, tone(0x000000, 0.0), tone(0x000000, 0.16), u(y0 + HEIGHT * 0.5), u(y0 + HEIGHT))
    c.free_path(shade)

    if content > 0.0:
        bright = level in (model.WARNING, model.TOO_LATE)
        clock_colour = WHITE if level != model.CAUTION else accent
        left = PAD + CLOCK_LEFT
        for index, character in enumerate(view["clock"][:5].ljust(5, "-")):
            cell = COLON if index == 2 else DIGIT
            for dy, colour in ((1.2, ink(0x000000, 0.35)), (0.0, ink(clock_colour, 0.55 if level == model.IDLE else 1.0))):
                c.text(character, u(left), u(PAD - lift + 1.0 + dy), u(cell), u(HEIGHT), u(27), colour, align=win.CENTRE)
            left += cell
        c.line(u(PAD + DIVIDER_X), u(y0 + 11), u(PAD + DIVIDER_X), u(y0 + HEIGHT - 11), ink(0xFFFFFF, 0.18), u(1))
        tx, tw = PAD + TEXT_LEFT, TEXT_RIGHT - TEXT_LEFT
        for dy, colour in ((1.0, ink(0x000000, 0.35)), (0.0, ink(WHITE if bright else accent, 0.78 if level == model.IDLE else 1.0))):
            c.text(view["line"] or TITLE, u(tx), u(y0 + 5.5 + dy), u(tw), u(14), u(12.5), colour, align=win.NEAR)
        alt, vs = readouts(view)
        small = ink(WHITE, 0.72 if level != model.IDLE else 0.48)
        c.text(alt, u(tx), u(y0 + 19.5), u(tw), u(12), u(10.5), small, bold=False, align=win.NEAR)
        c.text(vs, u(tx), u(y0 + 19.5), u(tw), u(12), u(10.5), small, bold=False, align=win.FAR)
        track = c.pill(u(tx), u(y0 + 35.0), u(tw), u(3.0))
        c.fill(track, ink(0xFFFFFF, 0.16))
        c.free_path(track)
        share = bar_share(view, cfg)
        if share > 0.0:
            lit = c.pill(u(tx), u(y0 + 35.0), u(max(3.0, tw * share)), u(3.0))
            c.fill(lit, ink(WHITE if level == model.TOO_LATE else accent))
            c.free_path(lit)
        _sound_control(c, u, ink, PAD + BUTTON_X - BUTTON_R, y0 + HEIGHT / 2.0, max(0.0, drawer),
                       muted or not sound, hover and sound, volume)
    c.clip()

    # ---- the rim: glass catches light along its top edge and a little along the bottom
    edge = win.mix(0xFFFFFF, accent, 0.25 if not alarm else 0.6)
    lift_rim = 0.25 * beat if glow else 0.0
    outer = c.pill(u(x0 - 0.5), u(y0 - 0.5), u(width + 1), u(HEIGHT + 1))
    c.stroke(outer, tone(0x000000, 0.34), u(1.0))
    c.free_path(outer)
    rim = c.pill(u(x0 + 0.6), u(y0 + 0.6), u(width - 1.2), u(HEIGHT - 1.2))
    c.stroke_blend(rim, [(0.0, tone(edge, 0.92)), (0.22, tone(edge, 0.34 + lift_rim)), (0.62, tone(edge, 0.10 + lift_rim)),
                         (1.0, tone(edge, 0.50 + lift_rim))], u(y0), u(y0 + HEIGHT), u(1.3))
    c.free_path(rim)
    inner = c.pill(u(x0 + 2.0), u(y0 + 2.0), u(width - 4.0), u(HEIGHT - 4.0))
    c.stroke_blend(inner, [(0.0, tone(0xFFFFFF, 0.10)), (0.5, tone(0xFFFFFF, 0.0)), (1.0, tone(0x000000, 0.22))],
                   u(y0), u(y0 + HEIGHT), u(1.0))
    c.free_path(inner)
    c.free_path(body)


def _sound_control(c, u, ink, left, cy, drawer, muted, hover, volume):
    """The sound button, a well pressed into the glass; with the drawer open it is a volume slider."""
    width = 2 * BUTTON_R + DRAWER * drawer
    top = cy - BUTTON_R
    well = c.pill(u(left), u(top), u(width), u(2 * BUTTON_R))
    c.fill(well, ink(0x000000, 0.36), ink(0x000000, 0.20), u(top), u(top + 2 * BUTTON_R))
    if hover:
        c.fill(well, ink(0xFFFFFF, 0.10))
    c.stroke_blend(well, [(0.0, ink(0x000000, 0.55)), (0.45, ink(0x000000, 0.10)), (1.0, ink(0xFFFFFF, 0.42))],
                   u(top), u(top + 2 * BUTTON_R), u(1.1))
    c.free_path(well)
    quiet = muted or volume <= 0.005
    colour = ink(MUTED_RED if quiet else WHITE, 0.95)
    sx, radius = left + BUTTON_R - 1.5, BUTTON_R
    speaker = c.polygon([(u(sx + px), u(cy + py)) for px, py in
                         ((-6.5, -2.4), (-3.6, -2.4), (-0.2, -5.6), (-0.2, 5.6), (-3.6, 2.4), (-6.5, 2.4))])
    c.fill(speaker, colour)
    c.free_path(speaker)
    if quiet:
        c.line(u(sx + 2.6), u(cy - 2.8), u(sx + 8.0), u(cy + 2.8), colour, u(1.5))
        c.line(u(sx + 2.6), u(cy + 2.8), u(sx + 8.0), u(cy - 2.8), colour, u(1.5))
    else:
        c.arc(u(sx), u(cy), u(3.4), -42, 84, colour, u(1.4))
        if volume > 0.5 or drawer < 0.5:
            c.arc(u(sx), u(cy), u(6.6), -42, 84, colour, u(1.4))
    seen = max(0.0, min(1.0, (drawer - 0.35) / 0.5))         # the slider's parts fade in as the drawer opens
    if seen <= 0.0:
        return
    span = max(1.0, width - 2 * radius - 19.0)               # the groove follows the drawer as it opens
    start = left + TRACK_FROM
    groove = c.pill(u(start), u(cy - 3.0), u(span), u(6.0))
    c.fill(groove, ink(0x000000, 0.45 * seen), ink(0xFFFFFF, 0.16 * seen), u(cy - 3.0), u(cy + 3.0))
    c.free_path(groove)
    level = 0.0 if muted else volume
    if level > 0.0:
        filled = c.pill(u(start), u(cy - 3.0), u(max(6.0, span * level)), u(6.0))
        c.fill(filled, ink(0xFFFFFF, 0.95 * seen), ink(0xC9D6E0, 0.95 * seen), u(cy - 3.0), u(cy + 3.0))
        c.free_path(filled)
    kx = start + span * volume
    for grow, opacity in ((2.4, 0.10), (1.2, 0.16)):                      # the knob's shadow
        shadow = c.ellipse(u(kx - KNOB_R - grow), u(cy - KNOB_R - grow + 1.5), u(2 * (KNOB_R + grow)), u(2 * (KNOB_R + grow)))
        c.fill(shadow, ink(0x000000, opacity * seen))
        c.free_path(shadow)
    knob = c.ellipse(u(kx - KNOB_R), u(cy - KNOB_R), u(2 * KNOB_R), u(2 * KNOB_R))
    c.fill(knob, ink(0xFFFFFF, (0.55 if muted else 1.0) * seen), ink(0xCFD8E0, (0.55 if muted else 1.0) * seen),
           u(cy - KNOB_R), u(cy + KNOB_R))
    c.stroke(knob, ink(0xFFFFFF, 0.9 * seen), u(0.8))
    c.free_path(knob)


class Overlay:
    """show(view) hands over what to display; run(tick) keeps it on screen and animated.

    muted, volume, sound_available: what the sound control shows.
    on_mute(): called to switch mute.
    on_volume(value, final): called while the slider is dragged and once when it is let go.
    Both return (volume, muted) as the control should now show them."""

    def __init__(self, cfg, x=None, on_mute=None, on_volume=None, muted=False, sound_available=True, y=None):
        self.cfg = cfg
        self.k = k = cfg["scale"] * win.dpi_scale()
        self.muted, self.sound_available = muted, sound_available
        self.on_mute, self.on_volume = on_mute, on_volume
        self.canvas = win.Canvas(round((WIDTH + DRAWER + 2 * PAD) * k), round((HEIGHT + 2 * PAD) * k), FONTS)
        self.canvas.grain(round((WIDTH + DRAWER + 4) * k), round(HEIGHT * k))
        self.left = x if x is not None else (win.screen_width() - round((WIDTH + 2 * PAD) * k)) // 2
        self.top = (y if y is not None else cfg["top_offset_px"]) - round(PAD * k)
        self.pill = win.Layer("Time 'Til Impact", touchable=False)
        self.backdrop = win.Backdrop("Time 'Til Impact glass", 2 * len(BAND_EDGES) - 1) if cfg["glass_blur"] else None
        self.frosted = bool(self.backdrop and self.backdrop.working)
        # The sound control's touchable twins: nearly invisible pixels are enough for Windows to send clicks.
        self.touch = win.Layer("Time 'Til Impact sound", touchable=True)
        self._touch_shapes = {}
        for name, units in (("button", 2 * BUTTON_R), ("slider", 2 * BUTTON_R + DRAWER)):
            shape = win.Canvas(round(units * k), round(2 * BUTTON_R * k), FONTS)
            area = shape.pill(0, 0, shape.width, shape.height)
            shape.fill(area, win.argb(0x000000, 2 / 255.0))
            shape.free_path(area)
            self._touch_shapes[name] = shape
        self._touch_shown = None
        self.touch_at = (self.left + round((PAD + BUTTON_X - BUTTON_R) * k),
                         self.top + round((PAD + HEIGHT / 2.0 - BUTTON_R) * k))
        self.hotkey = win.register_hotkey(cfg.get("mute_hotkey"))
        self.motion = Motion()
        self.drawer = Drawer(cfg["volume"])
        self._view = {"level": model.HIDDEN, "clock": "--:--", "line": ""}
        self._wanted = False
        self._drawn = None
        self._last = None
        self._closed = False

    def show(self, view, now=None):
        """Takes one view from app.Controller.tick(). While the pill leaves it keeps its last content."""
        self._wanted = bool(view.get("shown", view["level"] != model.HIDDEN))
        if view["level"] != model.HIDDEN:
            self._view = view

    def _hover(self):
        if not self.touch.visible or self._touch_shown is None:
            return False
        x, y = win.cursor_position()
        shape = self._touch_shapes[self._touch_shown]
        return 0 <= x - self.touch_at[0] < shape.width and 0 <= y - self.touch_at[1] < shape.height

    def pointer(self, kind, x_pixels, now):
        """What the mouse did on the sound control."""
        if not self.sound_available:
            return
        action = self.drawer.pointer(kind, None if x_pixels is None else x_pixels / self.k, now)
        if action and action[0] == "mute":
            self.toggle_mute()
        elif action and action[0] == "volume" and self.on_volume:
            volume, self.muted = self.on_volume(action[1], action[2])
            if action[2]:
                self.drawer.volume = volume

    def toggle_mute(self):
        if self.on_mute and self.sound_available:
            self.drawer.volume, self.muted = self.on_mute()

    def frame(self, now):
        """Moves the animations on and repaints when something changed. -> True while anything is moving."""
        seconds = 0.0 if self._last is None else min(0.1, max(0.0, now - self._last))
        self._last = now
        progress = self.motion.step(self._wanted, seconds)
        hover = self._hover()
        self.drawer.step(seconds, now, hover, panel_there=self._wanted)
        opened = self.drawer.motion.eased
        level = self._view["level"]
        beat = pulse(level, now, self._view.get("recovering"))
        drawn = (round(progress, 3), self.motion.entering, round(opened, 3), round(self.drawer.volume, 3), round(beat, 2),
                 hover, self.muted, self.sound_available, level, self._view["clock"], self._view["line"],
                 readouts(self._view), round(bar_share(self._view, self.cfg), 2) if level in ACCENT else 0,
                 bool(self._view.get("recovering")))
        if drawn != self._drawn:
            self._drawn = drawn
            if progress <= 0.0:
                self.pill.show(False)
                if self.backdrop:
                    self.backdrop.hide()
            else:
                draw(self.canvas, self.k, self._view, self.cfg, progress, self.motion.entering, now, self.muted, hover,
                     self.sound_available, opened, self.drawer.volume, self.frosted)
                self.pill.present(self.canvas, self.left, self.top, self.cfg["opacity"])
                self.pill.show(True)
                if self.frosted:
                    x0, y0, width = pill_box(progress, self.motion.entering, opened)
                    shell = pose(progress, self.motion.entering)[2]
                    k = self.k
                    rects = [(self.left + round(x * k), self.top + round(y * k), round((x + w) * k) - round(x * k),
                              round((y + h) * k) - round(y * k)) for x, y, w, h in blur_bands(x0, y0, width, HEIGHT)]
                    self.backdrop.place(rects, shell * self.cfg["opacity"], self.pill.hwnd)
            wanted = None if progress < 1.0 else "slider" if self.drawer.open else "button"
            if wanted != self._touch_shown:                # the control can be used once the pill has settled
                self._touch_shown = wanted
                if wanted:
                    self.touch.present(self._touch_shapes[wanted], self.touch_at[0], self.touch_at[1])
                self.touch.show(bool(wanted))
        return (self.motion.moving or self.drawer.motion.moving or self.drawer.dragging
                or (progress > 0.0 and level in PULSE_HZ and not self._view.get("recovering")))

    def run(self, tick, interval_s=0.05):
        """Calls tick() every interval_s and keeps the window alive until close()."""
        next_tick = 0.0
        while not self._closed:
            events, hotkey, quit_asked = win.pump()
            if quit_asked:
                break
            now = time.monotonic()
            for hwnd, kind, x, _ in events:
                if hwnd == self.touch.hwnd:
                    self.pointer(kind, x, now)
            if hotkey:
                self.toggle_mute()
            if now >= next_tick:
                next_tick = now + interval_s
                tick()
                if self._closed:
                    break
            busy = self.frame(time.monotonic())
            time.sleep(0.008 if busy else 0.02)

    def close(self):
        if not self._closed:
            self._closed = True
            if self.hotkey:
                win.unregister_hotkey()
            for part in [self.pill, self.touch, self.backdrop, self.canvas] + list(self._touch_shapes.values()):
                if part:
                    part.close()
