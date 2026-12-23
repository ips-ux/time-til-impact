"""The Windows plumbing under the panel: a drawing surface with see-through pixels, windows that
show such a surface above everything else, and one optional global hotkey.

Nothing here knows what the panel looks like. Drawing is done with GDI+ (part of Windows), so the
mod needs no graphics package.

All of it must be used from one thread.
"""
import ctypes
from ctypes import byref, c_float, c_int, c_uint, c_void_p, c_wchar_p, wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
gdiplus = ctypes.windll.gdiplus

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80000, 0x20, 0x80, 0x8000000, 0x8
SEEN_NOT_TOUCHED = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
TOUCHABLE = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
GWL_EXSTYLE = -20
WM_MOUSEACTIVATE, WM_LBUTTONDOWN, WM_LBUTTONDBLCLK, WM_HOTKEY, WM_QUIT = 0x21, 0x201, 0x203, 0x312, 0x12
WM_MOUSEMOVE, WM_LBUTTONUP, WM_CAPTURECHANGED = 0x200, 0x202, 0x215
MA_NOACTIVATE = 3
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
PARGB32 = 0xE200B          # 32 bits per pixel, colour already multiplied by its opacity
NEAR, CENTRE, FAR = 0, 1, 2

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, c_void_p, c_uint, ctypes.c_size_t, ctypes.c_ssize_t)


class WNDCLASSEX(ctypes.Structure):
    _fields_ = [("cbSize", c_uint), ("style", c_uint), ("lpfnWndProc", WNDPROC), ("cbClsExtra", c_int),
                ("cbWndExtra", c_int), ("hInstance", c_void_p), ("hIcon", c_void_p), ("hCursor", c_void_p),
                ("hbrBackground", c_void_p), ("lpszMenuName", c_wchar_p), ("lpszClassName", c_wchar_p),
                ("hIconSm", c_void_p)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", c_uint), ("biWidth", c_int), ("biHeight", c_int), ("biPlanes", ctypes.c_ushort),
                ("biBitCount", ctypes.c_ushort), ("biCompression", c_uint), ("biSizeImage", c_uint),
                ("biXPelsPerMeter", c_int), ("biYPelsPerMeter", c_int), ("biClrUsed", c_uint),
                ("biClrImportant", c_uint)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class StartupInput(ctypes.Structure):
    _fields_ = [("version", c_uint), ("callback", c_void_p), ("no_thread", c_int), ("no_codecs", c_int)]


class AccentPolicy(ctypes.Structure):
    _fields_ = [("state", c_int), ("flags", c_int), ("colour", c_uint), ("animation", c_int)]


class CompositionData(ctypes.Structure):
    _fields_ = [("attribute", c_int), ("data", c_void_p), ("size", ctypes.c_size_t)]


class RectF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float), ("w", c_float), ("h", c_float)]


class PointF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float)]


def _declare():
    user32.CreateWindowExW.restype = c_void_p
    user32.CreateWindowExW.argtypes = [c_uint, c_wchar_p, c_wchar_p, c_uint, c_int, c_int, c_int, c_int,
                                       c_void_p, c_void_p, c_void_p, c_void_p]
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [c_void_p, c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEX)]
    user32.RegisterClassExW.restype = ctypes.c_ushort
    user32.ShowWindow.argtypes = [c_void_p, c_int]
    user32.DestroyWindow.argtypes = [c_void_p]
    user32.SetWindowPos.argtypes = [c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint]
    user32.GetWindowLongW.argtypes = [c_void_p, c_int]
    user32.UpdateLayeredWindow.argtypes = [c_void_p, c_void_p, ctypes.POINTER(wintypes.POINT),
                                           ctypes.POINTER(wintypes.SIZE), c_void_p, ctypes.POINTER(wintypes.POINT),
                                           c_uint, ctypes.POINTER(BLENDFUNCTION), c_uint]
    user32.UpdateLayeredWindow.restype = c_int
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), c_void_p, c_uint, c_uint, c_uint]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.LoadCursorW.restype = c_void_p
    user32.LoadCursorW.argtypes = [c_void_p, c_void_p]
    user32.RegisterHotKey.argtypes = [c_void_p, c_int, c_uint, c_uint]
    user32.UnregisterHotKey.argtypes = [c_void_p, c_int]
    user32.GetForegroundWindow.restype = c_void_p
    user32.WindowFromPoint.restype = c_void_p
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.SetLayeredWindowAttributes.argtypes = [c_void_p, c_uint, ctypes.c_ubyte, c_uint]
    user32.BeginDeferWindowPos.restype = c_void_p
    user32.DeferWindowPos.restype = c_void_p
    user32.DeferWindowPos.argtypes = [c_void_p, c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint]
    user32.EndDeferWindowPos.argtypes = [c_void_p]
    user32.SetCapture.argtypes = [c_void_p]
    user32.SetCapture.restype = c_void_p
    kernel32.GetModuleHandleW.restype = c_void_p
    kernel32.GetModuleHandleW.argtypes = [c_wchar_p]
    gdi32.CreateCompatibleDC.restype = c_void_p
    gdi32.CreateCompatibleDC.argtypes = [c_void_p]
    gdi32.CreateDIBSection.restype = c_void_p
    gdi32.CreateDIBSection.argtypes = [c_void_p, ctypes.POINTER(BITMAPINFOHEADER), c_uint,
                                       ctypes.POINTER(c_void_p), c_void_p, c_uint]
    gdi32.SelectObject.restype = c_void_p
    gdi32.SelectObject.argtypes = [c_void_p, c_void_p]
    gdi32.DeleteObject.argtypes = [c_void_p]
    gdi32.DeleteDC.argtypes = [c_void_p]


_declare()
_started = []


def _gp(name, *args):
    """Calls one GDI+ function; anything but success is an error."""
    status = getattr(gdiplus, name)(*args)
    if status != 0:
        raise OSError("GDI+ %s failed with status %d" % (name, status))


def start_drawing():
    if not _started:
        token = c_void_p()
        _gp("GdiplusStartup", byref(token), byref(StartupInput(1, None, 0, 0)), None)
        _started.append(token)


def dpi_scale():
    """Pixels per design unit on the main screen (1.0 at 100 % display scaling)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:
        return user32.GetDpiForSystem() / 96.0
    except AttributeError:
        return 1.0


def screen_width():
    return user32.GetSystemMetrics(0)


def argb(rgb, opacity=1.0):
    """0xRRGGBB and 0..1 -> the colour value GDI+ takes."""
    return c_uint((int(round(255 * max(0.0, min(1.0, opacity)))) << 24) | (rgb & 0xFFFFFF))


def mix(rgb_a, rgb_b, share):
    """A colour `share` of the way from a to b."""
    share = max(0.0, min(1.0, share))
    parts = [round(((rgb_a >> shift) & 255) * (1 - share) + ((rgb_b >> shift) & 255) * share) for shift in (16, 8, 0)]
    return (parts[0] << 16) | (parts[1] << 8) | parts[2]


class Canvas:
    """A picture in memory whose pixels can be partly or fully see-through."""

    def __init__(self, width, height, fonts=("Segoe UI",)):
        start_drawing()
        self.width, self.height = int(width), int(height)
        self.dc = gdi32.CreateCompatibleDC(None)
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), self.width, -self.height, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = c_void_p()
        self.bitmap = gdi32.CreateDIBSection(self.dc, byref(header), 0, byref(self.bits), None, 0)
        if not self.bitmap or not self.bits:
            raise OSError("could not make the drawing surface")
        self._before = gdi32.SelectObject(self.dc, self.bitmap)
        self.image, self.g = c_void_p(), c_void_p()
        _gp("GdipCreateBitmapFromScan0", self.width, self.height, self.width * 4, PARGB32, self.bits, byref(self.image))
        _gp("GdipGetImageGraphicsContext", self.image, byref(self.g))
        _gp("GdipSetSmoothingMode", self.g, 4)            # smooth edges
        _gp("GdipSetPixelOffsetMode", self.g, 4)
        _gp("GdipSetTextRenderingHint", self.g, 4)        # smooth text that works on see-through pixels
        self.family = None
        for name in fonts:
            family = c_void_p()
            if gdiplus.GdipCreateFontFamilyFromName(c_wchar_p(name), None, byref(family)) == 0:
                self.family, self.font_name = family, name
                break
        if self.family is None:
            raise OSError("no usable typeface")
        self._fonts = {}
        self._format = {}
        for align in (NEAR, CENTRE, FAR):
            generic, made = c_void_p(), c_void_p()
            _gp("GdipStringFormatGetGenericTypographic", byref(generic))
            _gp("GdipCloneStringFormat", generic, byref(made))
            _gp("GdipSetStringFormatAlign", made, align)
            _gp("GdipSetStringFormatLineAlign", made, CENTRE)
            _gp("GdipSetStringFormatFlags", made, 0x1000 | 0x4000 | 0x800)     # one line, no clipping, measure spaces
            self._format[align] = made

    # ---- whole picture
    def clear(self):
        _gp("GdipGraphicsClear", self.g, c_uint(0))

    def pixel(self, x, y):
        """-> (red, green, blue, opacity 0..255). Colours are stored multiplied by the opacity."""
        blue, green, red, alpha = ctypes.string_at(self.bits.value + (int(y) * self.width + int(x)) * 4, 4)
        return red, green, blue, alpha

    def draw_onto(self, other, x, y):
        _gp("GdipDrawImageRectI", other.g, self.image, int(x), int(y), self.width, self.height)

    def save_png(self, path):
        clsid = (ctypes.c_ubyte * 16)(0x06, 0xF4, 0x7C, 0x55, 0x04, 0x1A, 0xD3, 0x11,
                                      0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E)       # the PNG writer
        _gp("GdipSaveImageToFile", self.image, c_wchar_p(path), byref(clsid), None)

    # ---- shapes
    def pill(self, x, y, w, h):
        """A path: a rectangle whose short ends are half circles. Free it with free_path()."""
        path = c_void_p()
        _gp("GdipCreatePath", 0, byref(path))
        d = min(h, w)
        _gp("GdipAddPathArc", path, c_float(x), c_float(y), c_float(d), c_float(d), c_float(90), c_float(180))
        _gp("GdipAddPathArc", path, c_float(x + w - d), c_float(y), c_float(d), c_float(d), c_float(270), c_float(180))
        _gp("GdipClosePathFigure", path)
        return path

    def polygon(self, points):
        path = c_void_p()
        _gp("GdipCreatePath", 0, byref(path))
        array = (PointF * len(points))(*[PointF(px, py) for px, py in points])
        _gp("GdipAddPathPolygon", path, array, len(points))
        return path

    def free_path(self, path):
        _gp("GdipDeletePath", path)

    def fill(self, path, colour, colour_below=None, top=0.0, bottom=1.0):
        """Fills a path with one colour, or with a top-to-bottom blend between `top` and `bottom` (y)."""
        brush = c_void_p()
        if colour_below is None:
            _gp("GdipCreateSolidFill", colour, byref(brush))
        else:
            _gp("GdipCreateLineBrush", byref(PointF(0, top)), byref(PointF(0, bottom)), colour, colour_below, 3, byref(brush))
        try:
            _gp("GdipFillPath", self.g, brush, path)
        finally:
            _gp("GdipDeleteBrush", brush)

    def fill_glow(self, path, colour_centre, colour_edge):
        """Fills a path with a colour that fades from its middle to its edge."""
        brush, count = c_void_p(), c_int(1)
        _gp("GdipCreatePathGradientFromPath", path, byref(brush))
        try:
            _gp("GdipSetPathGradientCenterColor", brush, colour_centre)
            _gp("GdipSetPathGradientSurroundColorsWithCount", brush, byref(colour_edge), byref(count))
            _gp("GdipFillPath", self.g, brush, path)
        finally:
            _gp("GdipDeleteBrush", brush)

    def stroke_blend(self, path, stops, top, bottom, width):
        """Outlines a path with colours that change from `top` to `bottom` (y). stops: [(0..1, colour), ...]"""
        brush, pen = c_void_p(), c_void_p()
        _gp("GdipCreateLineBrush", byref(PointF(0, top)), byref(PointF(0, bottom)), stops[0][1], stops[-1][1], 3, byref(brush))
        try:
            colours = (c_uint * len(stops))(*[colour.value for _, colour in stops])
            places = (c_float * len(stops))(*[place for place, _ in stops])
            _gp("GdipSetLinePresetBlend", brush, colours, places, len(stops))
            _gp("GdipCreatePen2", brush, c_float(width), 2, byref(pen))
            try:
                _gp("GdipDrawPath", self.g, pen, path)
            finally:
                _gp("GdipDeletePen", pen)
        finally:
            _gp("GdipDeleteBrush", brush)

    def ellipse(self, x, y, w, h):
        path = c_void_p()
        _gp("GdipCreatePath", 0, byref(path))
        _gp("GdipAddPathEllipse", path, c_float(x), c_float(y), c_float(w), c_float(h))
        return path

    def grain(self, width, height, strength=10, seed=7):
        """A fine speckle of faint white dots, as a picture to lay over a surface with draw_grain()."""
        import random
        width, height = int(width), int(height)
        level = bytes(random.Random(seed).randrange(strength + 1) for _ in range(width * height))
        raw = bytearray(width * height * 4)
        for channel in range(4):                   # white at this opacity, colour already multiplied by it
            raw[channel::4] = level
        store = (ctypes.c_ubyte * len(raw)).from_buffer(raw)
        image = c_void_p()
        _gp("GdipCreateBitmapFromScan0", width, height, width * 4, PARGB32, store, byref(image))
        self._grain = (image, store, raw, width, height)

    def draw_grain(self, x, y):
        if getattr(self, "_grain", None) is None:
            return
        image, _, _, width, height = self._grain
        _gp("GdipDrawImageRectI", self.g, image, int(x), int(y), width, height)

    def _pen(self, colour, width):
        pen = c_void_p()
        _gp("GdipCreatePen1", colour, c_float(width), 2, byref(pen))
        _gp("GdipSetPenStartCap", pen, 2)
        _gp("GdipSetPenEndCap", pen, 2)
        _gp("GdipSetPenLineJoin", pen, 2)
        return pen

    def stroke(self, path, colour, width):
        pen = self._pen(colour, width)
        try:
            _gp("GdipDrawPath", self.g, pen, path)
        finally:
            _gp("GdipDeletePen", pen)

    def line(self, x1, y1, x2, y2, colour, width):
        pen = self._pen(colour, width)
        try:
            _gp("GdipDrawLine", self.g, pen, c_float(x1), c_float(y1), c_float(x2), c_float(y2))
        finally:
            _gp("GdipDeletePen", pen)

    def arc(self, cx, cy, radius, start, sweep, colour, width):
        pen = self._pen(colour, width)
        try:
            _gp("GdipDrawArc", self.g, pen, c_float(cx - radius), c_float(cy - radius), c_float(2 * radius),
                c_float(2 * radius), c_float(start), c_float(sweep))
        finally:
            _gp("GdipDeletePen", pen)

    def clip(self, path=None):
        """Limits drawing to a path; no argument lifts the limit."""
        if path is None:
            _gp("GdipResetClip", self.g)
        else:
            _gp("GdipSetClipPath", self.g, path, 0)

    def clip_rect(self, x, y, w, h):
        """Narrows the current limit to a rectangle as well."""
        _gp("GdipSetClipRect", self.g, c_float(x), c_float(y), c_float(w), c_float(h), 1)

    def text(self, value, x, y, w, h, size, colour, bold=True, align=CENTRE):
        """One line of text inside a box, centred top to bottom."""
        key = (round(size * 4), bold)
        if key not in self._fonts:
            font = c_void_p()
            _gp("GdipCreateFont", self.family, c_float(size), 1 if bold else 0, 2, byref(font))
            self._fonts[key] = font
        brush = c_void_p()
        _gp("GdipCreateSolidFill", colour, byref(brush))
        try:
            _gp("GdipDrawString", self.g, c_wchar_p(value), len(value), self._fonts[key],
                byref(RectF(x, y, w, h)), self._format[align], brush)
        finally:
            _gp("GdipDeleteBrush", brush)

    def close(self):
        if self.g:
            gdiplus.GdipDeleteGraphics(self.g)
            gdiplus.GdipDisposeImage(self.image)
            gdi32.SelectObject(self.dc, self._before)
            gdi32.DeleteObject(self.bitmap)
            gdi32.DeleteDC(self.dc)
            self.g = None


_pointer = []            # (window handle, "down" | "move" | "up", x, y) since the last pump(); x, y inside the window
_class = []
_KINDS = {WM_LBUTTONDOWN: "down", WM_LBUTTONDBLCLK: "down", WM_MOUSEMOVE: "move", WM_LBUTTONUP: "up",
          WM_CAPTURECHANGED: "up"}


@WNDPROC
def _window_proc(hwnd, message, wparam, lparam):
    if message == WM_MOUSEACTIVATE:
        return MA_NOACTIVATE                       # a click never makes the window the active one
    kind = _KINDS.get(message)
    if kind:
        if message == WM_CAPTURECHANGED:
            _pointer.append((hwnd, "up", None, None))
            return 0
        x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value
        if kind == "down":
            user32.SetCapture(hwnd)                # a drag keeps reporting to us when the pointer leaves the window
        elif kind == "up":
            user32.ReleaseCapture()
        _pointer.append((hwnd, kind, x, y))
        return 0
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)


def _window_class():
    """Registers the one window class on first use. -> this program's instance handle."""
    instance = kernel32.GetModuleHandleW(None)
    if not _class:
        name = "TimeTilImpactLayer"
        wc = WNDCLASSEX(ctypes.sizeof(WNDCLASSEX), 0x8, _window_proc, 0, 0, instance, None,
                        user32.LoadCursorW(None, c_void_p(32512)), None, None, name, None)     # 0x8: double clicks
        if not user32.RegisterClassExW(byref(wc)):
            raise OSError("could not register the window class")
        _class.append(name)
    return instance


class Layer:
    """A borderless window above all others that shows a Canvas. It never becomes the active window.
    touchable=False: clicks pass through it to whatever is underneath."""

    def __init__(self, title, touchable=False):
        instance = _window_class()
        self.hwnd = user32.CreateWindowExW(TOUCHABLE if touchable else SEEN_NOT_TOUCHED, _class[0], title, WS_POPUP,
                                           0, 0, 1, 1, None, None, instance, None)
        if not self.hwnd:
            raise OSError("could not make the window")
        self.visible = False

    def ex_style(self):
        return user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE) & 0xFFFFFFFF

    def present(self, canvas, x, y, opacity=1.0):
        """Puts the canvas on screen at x, y."""
        blend = BLENDFUNCTION(0, 0, int(round(255 * max(0.0, min(1.0, opacity)))), 1)
        ok = user32.UpdateLayeredWindow(self.hwnd, None, byref(wintypes.POINT(int(x), int(y))),
                                        byref(wintypes.SIZE(canvas.width, canvas.height)), canvas.dc,
                                        byref(wintypes.POINT(0, 0)), 0, byref(blend), 2)
        if not ok:
            raise OSError("could not update the window")

    def show(self, visible):
        if visible != self.visible:
            self.visible = visible
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE if visible else SW_HIDE)
            if visible:                                # back above a game that put itself on top
                user32.SetWindowPos(self.hwnd, c_void_p(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def close(self):
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None


class Backdrop:
    """Blurs what is behind the panel, the way frosted glass does.

    Windows blurs behind whole rectangular windows only, so the shape is built from a few of them
    lying side by side (see overlay.blur_bands). They sit directly under the panel's own window,
    never take clicks and never become active. This uses a Windows feature that is not in
    Microsoft's documentation; when it is missing, `working` is False and nothing is shown.
    """

    def __init__(self, title, count):
        instance = _window_class()
        self.windows, self.working, self._last = [], False, None
        try:
            set_attribute = user32.SetWindowCompositionAttribute
            set_attribute.argtypes = [c_void_p, ctypes.POINTER(CompositionData)]
        except AttributeError:
            return
        for _ in range(count):
            hwnd = user32.CreateWindowExW(SEEN_NOT_TOUCHED, _class[0], title, WS_POPUP, 0, 0, 1, 1, None, None, instance, None)
            if not hwnd:
                break
            policy = AccentPolicy(3, 0, 0, 0)                   # 3: blur what is behind
            data = CompositionData(19, ctypes.cast(byref(policy), c_void_p), ctypes.sizeof(policy))
            if not set_attribute(hwnd, byref(data)):
                user32.DestroyWindow(hwnd)
                break
            self.windows.append(hwnd)
        self.working = len(self.windows) == count
        if not self.working:
            self.close()

    def place(self, rects, opacity, above):
        """Shows the blur in these (x, y, w, h) screen rectangles, directly under the window `above`."""
        if not self.working:
            return
        state = (tuple(rects), int(round(255 * max(0.0, min(1.0, opacity)))))
        if state == self._last:
            return
        self._last = state
        batch = user32.BeginDeferWindowPos(len(self.windows))
        for index, hwnd in enumerate(self.windows):
            if index < len(rects) and state[1] > 0 and rects[index][2] > 0 and rects[index][3] > 0:
                x, y, w, h = rects[index]
                user32.SetLayeredWindowAttributes(hwnd, 0, state[1], 2)
                batch = user32.DeferWindowPos(batch, hwnd, above, int(x), int(y), int(w), int(h), 0x10 | 0x40)   # show
            else:
                batch = user32.DeferWindowPos(batch, hwnd, above, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x80)           # hide
        user32.EndDeferWindowPos(batch)

    def hide(self):
        self.place((), 0.0, None)

    def close(self):
        for hwnd in self.windows:
            user32.DestroyWindow(hwnd)
        self.windows, self.working = [], False


KEYS = dict({chr(c): c for c in range(ord("A"), ord("Z") + 1)}, **{str(d): 0x30 + d for d in range(10)},
            **{"F%d" % n: 0x6F + n for n in range(1, 13)})
MODIFIERS = {"ALT": 0x1, "CTRL": 0x2, "SHIFT": 0x4, "WIN": 0x8}


def parse_hotkey(text):
    """"ctrl+alt+m" -> (modifier bits, key code), or None when it is empty or not understood.
    At least one of ctrl, alt, win is required, so a plain letter can never be taken from the game."""
    parts = [part.strip().upper() for part in str(text or "").split("+") if part.strip()]
    if len(parts) < 2 or parts[-1] not in KEYS or any(part not in MODIFIERS for part in parts[:-1]):
        return None
    bits = 0
    for part in parts[:-1]:
        bits |= MODIFIERS[part]
    if not bits & (0x1 | 0x2 | 0x8):
        return None
    return bits, KEYS[parts[-1]]


def register_hotkey(text, number=1):
    """True when Windows now sends this key combination to pump()."""
    parsed = parse_hotkey(text)
    return bool(parsed) and bool(user32.RegisterHotKey(None, number, parsed[0] | 0x4000, parsed[1]))


def unregister_hotkey(number=1):
    user32.UnregisterHotKey(None, number)


def pump():
    """Handles waiting window messages. -> (pointer events, hotkey pressed, quit asked)."""
    message = wintypes.MSG()
    hotkey = quit_asked = False
    while user32.PeekMessageW(byref(message), None, 0, 0, 1):
        if message.message == WM_HOTKEY:
            hotkey = True
        elif message.message == WM_QUIT:
            quit_asked = True
        else:
            user32.TranslateMessage(byref(message))
            user32.DispatchMessageW(byref(message))
    events = list(_pointer)
    del _pointer[:]
    return events, hotkey, quit_asked


def cursor_position():
    point = wintypes.POINT()
    user32.GetCursorPos(byref(point))
    return point.x, point.y


def window_at(x, y):
    return user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
