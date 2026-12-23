"""Every test runs with the real game unreachable and its own empty data folder."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["TIME_TIL_IMPACT_FORBID_PORT"] = "2942"
os.environ["TIME_TIL_IMPACT_NO_GAME_SCAN"] = "1"
os.environ.pop("SC_TELEMETRY_PASSPHRASE", None)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "data"
    monkeypatch.setenv("TIME_TIL_IMPACT_DATA_DIR", str(folder))
    monkeypatch.setenv("TIME_TIL_IMPACT_INSTALL_DIR", str(tmp_path / "install"))
    return folder


@pytest.fixture
def cfg():
    from time_til_impact import settings
    return settings.defaults()


@pytest.fixture
def facts():
    return {"sequence": 1, "in_game": True, "in_vehicle": True, "ship_class": "TEST_Ship", "ship_name": "Test Ship",
            "landed": False, "speed": 100.0, "radar_altitude": 3000.0, "vertical_speed": -100.0,
            "altitude": 3500.0, "gravity_g": 1.0}
