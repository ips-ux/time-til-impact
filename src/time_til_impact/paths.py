"""Every folder the mod reads or writes, in one place (MOD_STANDARD.md, "Folders on the player's PC").

Two roots:
  install: the program itself. Replaced by updates. Never written while running.
  data:    everything that belongs to the player. Never touched by an update.

Both can be pointed elsewhere with TIME_TIL_IMPACT_INSTALL_DIR and TIME_TIL_IMPACT_DATA_DIR
(tests, portable mode).
"""
import os

FOLDER = "TimeTilImpact"
ENV_PREFIX = "TIME_TIL_IMPACT"


def install_dir():
    return os.environ.get(ENV_PREFIX + "_INSTALL_DIR") or os.path.join(os.environ["LOCALAPPDATA"], "Programs", FOLDER)


def data_dir():
    return os.environ.get(ENV_PREFIX + "_DATA_DIR") or os.path.join(os.environ["LOCALAPPDATA"], FOLDER)


def app_dir():
    """The folder that holds the packages and `defaults\\`: a version folder, or the repo root in
    a source tree (where the packages are one level down, in `src\\`)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.basename(here) == "src" and not os.path.isdir(os.path.join(here, "defaults")):
        return os.path.dirname(here)
    return here


def defaults_dir():
    """Read-only data that ships with the mod: <app>\\defaults."""
    return os.path.join(app_dir(), "defaults")


def _data(*parts):
    path = os.path.join(data_dir(), *parts)
    os.makedirs(path, exist_ok=True)
    return path


def settings_file():
    return os.path.join(_data(), "settings.json")


def logs_dir():
    return _data("logs")


def state_dir():
    """Small files the mod writes itself: learned ship braking, the last game folder seen."""
    return _data("state")


def sounds_dir():
    """The player's own sounds: a file named like one in defaults\\sounds replaces it."""
    return _data("sounds")


def cache_dir():
    """Files that can be deleted at any time and are made again (the converted sounds)."""
    return _data("cache")
