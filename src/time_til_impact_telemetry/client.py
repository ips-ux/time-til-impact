"""Read-only gRPC client for the game's Telemetry service.

Rules carried over from Hal's client:
- The passphrase is read from the environment or the game's own profile, never printed or logged.
- With no passphrase the API is not called at all (repeated empty passphrases risk the game's
  wrong-passphrase lockout).
- After the game says "wrong passphrase", no further call until the passphrase source changes.
- A lockout backs off for much longer than a plain "not reachable".
"""
import glob
import os
import re
import threading
import time

from . import add_stub_path

add_stub_path()

import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2  # noqa: E402

GAME_ADDRESS = "127.0.0.1:2942"
ENV_PASSPHRASE = "SC_TELEMETRY_PASSPHRASE"
ENV_FORBID_PORT = "TIME_TIL_IMPACT_FORBID_PORT"

STATUS_TEXT = {
    "starting": "starting",
    "no_game_folder": "Star Citizen's folder is not known yet (start the game once while this runs)",
    "no_passphrase": "no Game Telemetry passphrase found; the game is not called until there is one",
    "connected": "connected",
    "not_reachable": "not reachable: the game is not running, or Game Telemetry is off in its options",
    "wrong_passphrase": "the game says the passphrase is wrong; waiting until it changes",
    "locked_out": "the game locked this app out after wrong passphrases; waiting before trying again",
    "stream_closed": "the game closed the stream",
    "error": "error",
}
BACKOFF_S = {"not_reachable": 3, "stream_closed": 3, "error": 10, "wrong_passphrase": 30,
             "locked_out": 120, "no_passphrase": 5, "no_game_folder": 5}


def passphrase_files(channel_dir):
    if not channel_dir:
        return []
    places = sorted(glob.glob(os.path.join(channel_dir, "user", "client", "*", "Profiles", "*", "attributes.xml")))
    return places + [os.path.join(channel_dir, "user.cfg"), os.path.join(channel_dir, "USER.cfg")]


def source_signature(channel_dir, given=None):
    """What the passphrase sources look like on disk (names, sizes, times; never the content)."""
    if given is not None or os.environ.get(ENV_PASSPHRASE, "").strip():
        return ("fixed",)
    out = []
    for path in passphrase_files(channel_dir):
        try:
            st = os.stat(path)
            out.append((os.path.normcase(path), st.st_size, st.st_mtime_ns))
        except OSError:
            pass
    return (channel_dir, tuple(out))


def find_passphrase(channel_dir):
    """Returns (passphrase, where it came from). The caller must never log the first value."""
    value = os.environ.get(ENV_PASSPHRASE, "").strip()
    if value:
        return value, "environment variable"
    for path in passphrase_files(channel_dir):
        try:
            with open(path, encoding="utf8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        for pattern in (r'name="[^"]*telemetry[^"]*passphrase[^"]*"\s+value="([^"]+)"',
                        r'telemetry\.passphrase\s*=\s*"?([^"\r\n]+?)"?\s*$'):
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                return match.group(1).strip(), os.path.basename(path)
    return "", "not found"


def _check_port(address):
    """Test safety net: TIME_TIL_IMPACT_FORBID_PORT=2942 makes any attempt to reach the real game fail."""
    forbidden = os.environ.get(ENV_FORBID_PORT)
    if forbidden and address.rsplit(":", 1)[-1] == forbidden:
        raise RuntimeError("refusing to contact port %s (%s is set)" % (forbidden, ENV_FORBID_PORT))


def flight_facts(frame):
    """The plain values this mod uses from one frame. Keys are always present; a value the game
    did not send is None."""
    out = {"sequence": frame.header.sequence, "in_game": frame.game.state == types_pb2.GAME_STATE_IN_GAME,
           "in_vehicle": False, "ship_class": None, "ship_name": None, "landed": None, "speed": None,
           "radar_altitude": None, "vertical_speed": None, "altitude": None, "gravity_g": None}
    if frame.HasField("actor") and frame.actor.HasField("vitals"):
        out["gravity_g"] = frame.actor.vitals.gravity
    if frame.HasField("vehicle") and frame.vehicle.HasField("state"):
        ship = frame.vehicle.state
        out["in_vehicle"] = True
        out["ship_class"] = ship.class_name or ship.name or None
        out["ship_name"] = ship.name or ship.class_name or None
        if ship.HasField("flight"):
            if ship.flight.HasField("state"):
                out["landed"] = ship.flight.state.is_landed
            if ship.flight.HasField("instruments"):
                inst = ship.flight.instruments
                out["speed"] = inst.speed
                out["radar_altitude"] = inst.radar_altitude
                out["vertical_speed"] = inst.vertical_speed_indicator
                # "only set near a planet": this is how the mod knows it is at a planet or moon
                out["altitude"] = inst.altitude if inst.HasField("altitude") else None
    return out


class Link:
    """Keeps the newest frame's flight facts. Never triggers anything in the game."""

    def __init__(self, address=GAME_ADDRESS, channel_dir=None, passphrase=None, on_status=None):
        _check_port(address)
        self.address = address
        self.channel_dir = channel_dir
        self._given = passphrase
        self._passphrase, self.passphrase_source = "", "not found"
        self._facts = None
        self._facts_time = 0.0
        self.status = "starting"
        self.on_status = on_status
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._channel = None
        self._stub = None
        self._rejected_sig = None
        self._load_passphrase()

    def _load_passphrase(self):
        if self._given is not None:
            self._passphrase, self.passphrase_source = self._given, "given"
        else:
            self._passphrase, self.passphrase_source = find_passphrase(self.channel_dir)
        return bool(self._passphrase)

    def set_channel_dir(self, channel_dir):
        if channel_dir != self.channel_dir:
            self.channel_dir = channel_dir
            self._load_passphrase()

    def _passphrase_blocked(self):
        if self._rejected_sig is None:
            return False
        if source_signature(self.channel_dir, self._given) == self._rejected_sig:
            return True
        self._rejected_sig = None
        self._load_passphrase()
        return False

    def _set_status(self, code, detail=""):
        changed = code != self.status
        self.status = code
        if changed and self.on_status:
            self.on_status(code, STATUS_TEXT.get(code, code) + (": " + detail if detail else ""))

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="telemetry-stream").start()
        return self

    def stop(self):
        self._stop.set()
        if self._channel:
            self._channel.close()

    def _run(self):
        while not self._stop.is_set():
            if self._passphrase_blocked():
                self._stop.wait(BACKOFF_S["wrong_passphrase"])
                continue
            if not self._passphrase and not self._load_passphrase():
                known = self.channel_dir or self._given is not None or os.environ.get(ENV_PASSPHRASE)
                self._set_status("no_passphrase" if known else "no_game_folder")
                self._stop.wait(BACKOFF_S["no_passphrase"])
                continue
            try:
                if self._channel is None:
                    self._channel = grpc.insecure_channel(self.address)
                    self._stub = api_pb2_grpc.GameTelemetryServiceStub(self._channel)
                stream = self._stub.TelemetryStream(api_pb2.TelemetryStreamRequest(),
                                                    metadata=[("authorization", "Bearer " + self._passphrase)])
                for frame in stream:
                    facts = flight_facts(frame)
                    with self._lock:
                        self._facts, self._facts_time = facts, time.monotonic()
                    self._set_status("connected")
                    if self._stop.is_set():
                        return
                self._set_status("stream_closed")
            except grpc.RpcError as error:
                if self._stop.is_set():
                    return
                code = error.code() if hasattr(error, "code") else None
                if code == grpc.StatusCode.UNAVAILABLE:
                    self._set_status("not_reachable")
                elif code == grpc.StatusCode.UNAUTHENTICATED:
                    self._set_status("wrong_passphrase")
                    self._rejected_sig = source_signature(self.channel_dir, self._given)
                elif code == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    self._set_status("locked_out")
                else:
                    self._set_status("error", code.name if code else type(error).__name__)
            except ValueError:  # channel closed by stop()
                return
            with self._lock:
                self._facts = None
            self._stop.wait(BACKOFF_S.get(self.status, 3))

    def facts(self):
        """(facts, receive time on time.monotonic()) of the newest frame, or (None, 0) when there
        is no frame younger than one second."""
        with self._lock:
            facts, when = self._facts, self._facts_time
        if facts is None or time.monotonic() - when > 1.0:
            return None, 0.0
        return facts, when
