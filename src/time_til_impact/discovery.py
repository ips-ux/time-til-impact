"""Where Star Citizen is installed, found from the running StarCitizen.exe (any drive, any channel).

    <channel>\\Bin64\\StarCitizen.exe  ->  channel folder <channel>
When the game is not running, the last folder seen (data\\state\\game.json) is used. This module
finds folders only; the passphrase is read inside time_til_impact_telemetry.
"""
import ctypes
import json
import os
from ctypes import wintypes

from . import paths

GAME_EXE = "starcitizen.exe"
ENV_NO_SCAN = paths.ENV_PREFIX + "_NO_GAME_SCAN"


def _image_path(pid):
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def running_game_exes():
    """Full paths of every running StarCitizen.exe. TIME_TIL_IMPACT_NO_GAME_SCAN=1 (tests) turns it off."""
    if os.environ.get(ENV_NO_SCAN):
        return []
    psapi = ctypes.windll.psapi
    pids = (wintypes.DWORD * 4096)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(needed)):
        return []
    found = []
    for pid in pids[: needed.value // ctypes.sizeof(wintypes.DWORD)]:
        path = _image_path(pid) if pid else None
        if path and os.path.basename(path).lower() == GAME_EXE:
            found.append(path)
    return found


def channel_from_exe(exe_path):
    folder = os.path.dirname(os.path.abspath(exe_path))
    if os.path.basename(folder).lower() != "bin64":
        return None
    return os.path.dirname(folder)


def _memory_file():
    return os.path.join(paths.state_dir(), "game.json")


def find_channel_dir(exes=None):
    """The game's channel folder, or None. `exes` replaces the process scan (tests)."""
    for exe in (running_game_exes() if exes is None else exes):
        channel = channel_from_exe(exe)
        if channel:
            try:
                with open(_memory_file(), "w", encoding="utf-8") as handle:
                    json.dump({"channel_dir": channel}, handle)
            except OSError:
                pass
            return channel
    try:
        with open(_memory_file(), encoding="utf-8") as handle:
            folder = json.load(handle).get("channel_dir")
        return folder if folder and os.path.isdir(folder) else None
    except (OSError, ValueError, AttributeError):
        return None
