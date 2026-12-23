"""Warning sounds: recorded alarms and voice lines, timed by this module.

The recordings ship in defaults\\sounds. A file of the same name in data\\sounds replaces one.
Each is converted once to plain 16-bit sound at the chosen volume and kept in data\\cache.

Two things play at once: an alarm (repeated at an interval this module chooses) and a voice.

  panel appears          initiate-TTI, once (never when it leaves)
  caution  (level 1)     alarm-level-1 at a slow interval; "warning" spoken once
  warning  (level 2)     alarm-level-2, faster as the braking point comes closer; "danger" once
  too late               alarm-level-2 at its fastest; "abort" repeated
  pilot is braking       silence
"""
import array
import hashlib
import os
import struct
import threading
import time
import wave

from . import model, paths

INITIATE, ALARM_1, ALARM_2 = "initiate-TTI", "alarm-level-1", "alarm-level-2"
VOICE = {model.CAUTION: "warning-female", model.WARNING: "danger-female", model.TOO_LATE: "abort-female"}
NAMES = (INITIATE, ALARM_1, ALARM_2) + tuple(VOICE.values())
ALARM = {model.CAUTION: ALARM_1, model.WARNING: ALARM_2, model.TOO_LATE: ALARM_2}

CAUTION_EVERY_S = 1.5       # alarm-level-1 repeats this often
WARNING_SLOWEST_S = 1.1     # alarm-level-2 when the warning starts ...
ALARM_GAP_S = 0.06          # ... down to back-to-back with this pause, at the braking point and after it
ABORT_PAUSE_S = 0.9         # silence between two "abort"s
SAY_AGAIN_AFTER_S = 6.0     # a voice line is not repeated sooner when its level comes back
INITIATE_AGAIN_AFTER_S = 10.0
SILENCE = 0.003             # of full scale; quieter than this at either end of a file is cut off
QUIET = 0.005               # a volume at or below this is mute
CONVERTER = 3               # part of the cache file name: raise it when convert() changes


def read_wav(path):
    """-> (channels, rate, samples as array('h'), interleaved). Reads 16/24/32-bit whole-number
    and 32-bit decimal WAV files, mono or stereo. Raises ValueError for anything else."""
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    form = body = None
    at = 12
    while at + 8 <= len(data):
        size = struct.unpack("<I", data[at + 4:at + 8])[0]
        if data[at:at + 4] == b"fmt ":
            form = data[at + 8:at + 8 + size]
        elif data[at:at + 4] == b"data":
            body = data[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)
    if form is None or body is None or len(form) < 16:
        raise ValueError("WAV file without sound data")
    kind, channels, rate, _, _, bits = struct.unpack("<HHIIHH", form[:16])
    if kind == 0xFFFE and len(form) >= 26:
        kind = struct.unpack("<H", form[24:26])[0]
    if channels not in (1, 2) or not 8000 <= rate <= 192000:
        raise ValueError("unsupported WAV layout")
    width = bits // 8
    body = body[:len(body) - len(body) % (width * channels or 1)]
    if kind == 1 and bits == 16:
        samples = array.array("h", body)
    elif kind == 1 and bits == 24:          # keep the upper two of every three bytes
        raw = bytearray(len(body) // 3 * 2)
        raw[0::2] = body[1::3]
        raw[1::2] = body[2::3]
        samples = array.array("h", bytes(raw))
    elif kind == 1 and bits == 32:
        raw = bytearray(len(body) // 2)
        raw[0::2] = body[2::4]
        raw[1::2] = body[3::4]
        samples = array.array("h", bytes(raw))
    elif kind == 3 and bits == 32:
        samples = array.array("h", (int(max(-1.0, min(1.0, v)) * 32767) for v in array.array("f", body)))
    else:
        raise ValueError("unsupported WAV sample type")
    return channels, rate, samples


def convert(source, target, volume):
    """Writes `source` as 16-bit sound at `volume`, silence cut from both ends. Returns seconds."""
    channels, rate, samples = read_wav(source)
    floor = int(32767 * SILENCE)
    loud = [i for i in (next((i for i, v in enumerate(samples) if abs(v) > floor), None),
                        next((i for i, v in enumerate(reversed(samples)) if abs(v) > floor), None)) if i is not None]
    if len(loud) < 2:
        raise ValueError("the file is silent")
    first = loud[0] - loud[0] % channels
    last = len(samples) - loud[1]
    last += -last % channels
    cut = array.array("h", (max(-32767, min(32767, int(v * volume))) for v in samples[first:last]))
    fade = min(int(rate * 0.004) * channels, len(cut) // 2)      # 4 ms in and out: no click at the cuts
    for i in range(fade):
        cut[i] = cut[i] * i // fade
        cut[-1 - i] = cut[-1 - i] * i // fade
    with wave.open(target + ".tmp", "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(cut.tobytes())
    os.replace(target + ".tmp", target)
    return len(cut) / channels / rate


def seconds_of(path):
    with wave.open(path, "rb") as handle:
        return handle.getnframes() / handle.getframerate()


def prepare(volume):
    """-> ({name: cache file}, {name: seconds}, [notes]). The player's file wins when it can be read."""
    files, lengths, notes = {}, {}, []
    for name in NAMES:
        shipped = os.path.join(paths.defaults_dir(), "sounds", name + ".wav")
        own = os.path.join(paths.sounds_dir(), name + ".wav")
        for source in ([own] if os.path.isfile(own) else []) + [shipped]:
            try:
                with open(source, "rb") as handle:
                    mark = hashlib.sha256(handle.read()).hexdigest()[:10]
                target = os.path.join(paths.cache_dir(), "%s-c%d-%s-%d.wav" % (name, CONVERTER, mark, round(volume * 100)))
                lengths[name] = seconds_of(target) if os.path.exists(target) else convert(source, target, volume)
                files[name] = target
                break
            except (OSError, ValueError, EOFError, wave.Error) as error:
                notes.append("sound %s not usable (%s): %s" % (name, error, source))
    return files, lengths, notes


def tidy_cache(in_use):
    """Deletes sound files in the cache that this version does not use (older versions' sounds, other
    volumes, replaced files). The cache belongs to the mod alone; the player's own sounds live elsewhere."""
    folder = paths.cache_dir()
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.lower().endswith((".wav", ".wav.tmp")) and path not in in_use and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass


class WindowsPlayer:
    """Plays prepared files through Windows' media control interface, which mixes several at once.
    All calls must come from the thread that made the player."""

    def __init__(self, files):
        import ctypes
        self._send = ctypes.windll.winmm.mciSendStringW
        self._alias = {}
        for number, (name, path) in enumerate(sorted(files.items())):
            alias = "tti_%d_%d" % (os.getpid(), number)
            if self._send('open "%s" type waveaudio alias %s' % (path, alias), None, 0, None) == 0:
                self._alias[name] = alias

    def play(self, name):
        alias = self._alias.get(name)
        return bool(alias) and self._send("play %s from 0" % alias, None, 0, None) == 0

    def stop(self, name):
        alias = self._alias.get(name)
        if alias:
            self._send("stop %s" % alias, None, 0, None)

    def close(self):
        for alias in self._alias.values():
            self._send("close %s" % alias, None, 0, None)
        self._alias = {}


def alarm_every(level, brake_in, lengths, cfg):
    """Seconds from one alarm start to the next."""
    if level == model.CAUTION:
        return CAUTION_EVERY_S
    fastest = lengths.get(ALARM_2, 0.3) + ALARM_GAP_S
    if level == model.TOO_LATE or brake_in is None:
        return fastest
    share = max(0.0, min(1.0, brake_in / cfg["warning_s"]))     # 1 = warning just began, 0 = brake now
    return fastest + (max(WARNING_SLOWEST_S, fastest) - fastest) * share


class Sounds:
    """Call update(view) on every tick, from the thread that made it.

    player: None for real sound, or a function (files) -> something with play/stop/close (tests)."""

    def __init__(self, cfg, player=None, clock=time.monotonic):
        self.cfg, self.clock = cfg, clock
        self.enabled = bool(cfg["sound"])
        self.volume = cfg["volume"] if cfg["volume"] > QUIET else 0.5
        self.muted = cfg["volume"] <= QUIET
        self.files, self.lengths, self.notes, self.player = {}, {}, [], None
        self._make_player = player or WindowsPlayer
        self._visible = False
        self._level = None                 # the alarm level sounding now
        self._alarm = None                 # (name, started)
        self._voice = None                 # (name, started)
        self._said = {}                    # voice name -> when it was last started
        self._initiated = None
        self._worker = None                # converts the recordings for a new volume, off the main thread
        self._converted = None             # (volume, files, lengths, notes) waiting to be taken into use
        if not self.enabled:
            return
        self.files, self.lengths, self.notes = prepare(self.volume)
        tidy_cache(set(self.files.values()))
        self.player = self._make_player(self.files)

    def set_volume(self, volume):
        """A new volume, 0..1. Next to nothing means mute, and the volume itself is kept.
        The recordings are converted in the background and taken into use by a later update()."""
        if not self.enabled:
            return
        if volume <= QUIET:
            self.set_muted(True)
            return
        self.volume = min(1.0, volume)
        self.set_muted(False)
        self._convert()

    def _convert(self):
        if self._worker is None or not self._worker.is_alive():
            volume = self.volume

            def work():
                self._converted = (volume,) + prepare(volume)
            self._worker = threading.Thread(target=work, name="tti-sound-convert", daemon=True)
            self._worker.start()

    def _take_converted(self):
        """Swaps in recordings converted for a new volume, and sounds one alarm beep at it."""
        if self._converted is None or (self._worker is not None and self._worker.is_alive()):
            return
        volume, files, lengths, notes = self._converted
        self._converted = None
        if abs(volume - self.volume) > 0.001:
            self._convert()                    # the slider moved on meanwhile: convert again for where it is now
            return
        self._hush(voice_too=True, everything=True)
        self.player.close()
        self.files, self.lengths, self.notes = files, lengths, notes
        tidy_cache(set(files.values()))
        self.player = self._make_player(files)
        self._level = None
        if not self.muted:
            self.player.play(ALARM_1)          # so the player hears how loud it now is

    def _say(self, name, now):
        if self._voice and self._voice[0] != name:
            self.player.stop(self._voice[0])
        self.player.play(name)
        self._voice = (name, now)
        self._said[name] = now

    def _hush(self, voice_too, everything=False):
        if self._alarm:
            self.player.stop(self._alarm[0])
            self._alarm = None
        if voice_too and self._voice and (everything or self._voice[0] != INITIATE):
            self.player.stop(self._voice[0])
            self._voice = None

    def set_muted(self, muted):
        """Muted: everything stops at once and nothing starts, the pop-up sound included."""
        self.muted = bool(muted)
        if self.muted and self.player is not None:
            self._hush(voice_too=True, everything=True)
            self._level = None

    def update(self, view):
        if not self.enabled:
            return
        self._take_converted()
        now = self.clock()
        level = view["level"]
        visible = bool(view.get("shown", level != model.HIDDEN))
        if self.muted:
            self._visible = visible        # so that un-muting does not replay the pop-up sound
            return
        if self._voice and now - self._voice[1] >= self.lengths.get(self._voice[0], 2.0):
            self._voice = None                 # it has finished by itself
        if visible and not self._visible and (self._initiated is None or now - self._initiated >= INITIATE_AGAIN_AFTER_S):
            self._initiated = now
            self._say(INITIATE, now)
        self._visible = visible
        sounding = level if level in ALARM and not view.get("recovering") else None
        if sounding is None:
            self._hush(voice_too=level not in ALARM)       # braking: the alarm stops, a started word may finish
            self._level = None
            return
        rank = model.ORDER.index
        risen = self._level is None or rank(sounding) > rank(self._level)
        self._level = sounding
        line = VOICE[sounding]
        if sounding == model.TOO_LATE:
            if risen or now - self._said.get(line, -1e9) >= self.lengths.get(line, 0.8) + ABORT_PAUSE_S:
                self._say(line, now)
        elif risen and now - self._said.get(line, -1e9) >= SAY_AGAIN_AFTER_S:
            self._say(line, now)
        alarm = ALARM[sounding]
        if self._alarm and self._alarm[0] != alarm:
            self.player.stop(self._alarm[0])
            self._alarm = None
        if self._alarm is None or now - self._alarm[1] >= alarm_every(sounding, view.get("brake_in"), self.lengths, self.cfg):
            self.player.play(alarm)
            self._alarm = (alarm, now)

    def close(self):
        if self._worker is not None:
            self._worker.join(5.0)
        if self.player is not None:
            self._hush(voice_too=True, everything=True)
            self.player.close()
            self.player = None
