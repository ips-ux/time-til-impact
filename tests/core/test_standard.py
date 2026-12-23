"""Checks this repo against release/MOD_STANDARD.md (version 1). Reads everything from mod.json,
so the same file works unchanged in any mod built to the standard."""
import importlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MOD = json.load(open(os.path.join(ROOT, "mod.json"), encoding="utf-8"))
PACKAGE = MOD["package"]
ALLOWED_TOP = {"mod.json", "README.md", "LICENSE", "requirements-runtime.txt", ".gitignore", ".git", ".venv",
               ".pytest_cache", "src", "defaults", "tests", "build", "installer", "docs", "tools"}
STUB_DIRS = {"sc", "proto"}


def source_files(package_filter=lambda name: True):
    for package in sorted(os.listdir(os.path.join(ROOT, "src"))):
        if not package_filter(package):
            continue
        for folder, dirs, files in os.walk(os.path.join(ROOT, "src", package)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name.endswith(".py"):
                    yield package, os.path.join(folder, name)


def test_identity_names_follow_from_the_id():
    assert MOD["standard"] == 1
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", MOD["id"])
    assert PACKAGE == MOD["id"].replace("-", "_")
    assert MOD["env_prefix"] == PACKAGE.upper()
    assert re.fullmatch(r"[A-Z][A-Za-z0-9]*", MOD["folder"])
    assert MOD["folder"].lower() == MOD["id"].replace("-", "")
    assert os.path.basename(ROOT) == MOD["id"]
    for key in ("name", "summary", "kind", "network", "support"):
        assert isinstance(MOD[key], str) and MOD[key]
    assert MOD["sends_keys_or_clicks"] is False
    assert isinstance(MOD["game_api"]["triggers_actions"], bool)
    assert "version" not in MOD


def test_only_the_standard_top_level_names():
    assert set(os.listdir(ROOT)) <= ALLOWED_TOP
    for needed in ("mod.json", "README.md", "LICENSE", "requirements-runtime.txt", "src", "tests", "build", "docs"):
        assert os.path.exists(os.path.join(ROOT, needed)), needed
    assert os.path.isfile(os.path.join(ROOT, "docs", "KNOWN_ISSUES.md"))
    assert os.path.isfile(os.path.join(ROOT, "build", "build_app.py"))


def test_packages_are_named_after_the_mod():
    packages = os.listdir(os.path.join(ROOT, "src"))
    assert PACKAGE in packages
    assert all(name == PACKAGE or name.startswith(PACKAGE + "_") for name in packages)
    for needed in ("__init__.py", "__main__.py", "paths.py"):
        assert os.path.isfile(os.path.join(ROOT, "src", PACKAGE, needed))


def test_paths_module_matches_mod_json(monkeypatch):
    paths = importlib.import_module(PACKAGE + ".paths")
    assert (paths.FOLDER, paths.ENV_PREFIX) == (MOD["folder"], MOD["env_prefix"])
    for name in ("install_dir", "data_dir", "app_dir", "defaults_dir", "settings_file", "logs_dir", "state_dir"):
        assert callable(getattr(paths, name))
    assert paths.data_dir() == os.environ[MOD["env_prefix"] + "_DATA_DIR"]
    monkeypatch.delenv(MOD["env_prefix"] + "_DATA_DIR")
    monkeypatch.delenv(MOD["env_prefix"] + "_INSTALL_DIR")
    local = os.environ["LOCALAPPDATA"]
    assert paths.data_dir() == os.path.join(local, MOD["folder"])
    assert paths.install_dir() == os.path.join(local, "Programs", MOD["folder"])


KINDS = {"cache", "logs", "staging", "state", "settings", "content"}
OUTSIDE_KINDS = {"registry", "shortcut", "startup", "file", "folder"}


def test_player_data_is_declared_well():
    declared = MOD["player_data"]
    assert declared["root"] == "%LOCALAPPDATA%\\" + MOD["folder"]
    paths_seen = [entry["path"] for entry in declared["entries"]]
    assert len(paths_seen) == len(set(p.lower() for p in paths_seen)) > 0
    for entry in declared["entries"]:
        assert set(entry) == {"path", "kind", "holds"}
        assert entry["kind"] in KINDS and entry["holds"].strip()
        path = entry["path"]         # one name directly inside the root: nothing that could point elsewhere
        assert path and path == os.path.basename(path) and path not in (".", "..") and ":" not in path and "%" not in path
    for item in declared["retired"]:
        assert set(item) == {"path", "kind", "since", "holds"} and item["kind"] in KINDS and item["holds"].strip()
        assert re.fullmatch(r"\d+\.\d+\.\d+", item["since"])
        parts = item["path"].split("\\")
        assert parts[0] in paths_seen or len(parts) == 1         # inside something the mod owns
        assert all(p and p not in (".", "..") and "*" not in p and ":" not in p and "%" not in p for p in parts[:-1])
        assert parts[-1] and parts[-1] not in (".", "..", "*") and ":" not in parts[-1] and "/" not in item["path"]
    assert isinstance(declared["outside_root"], list)
    for item in declared["outside_root"]:
        assert set(item) == {"where", "kind", "holds"} and item["kind"] in OUTSIDE_KINDS and item["where"] and item["holds"]


def test_declared_player_data_matches_what_paths_can_make():
    """Both directions: every file or folder paths.py can produce in the data root is declared,
    and nothing is declared that paths.py does not produce."""
    import inspect
    paths = importlib.import_module(PACKAGE + ".paths")
    root = paths.data_dir()
    made = set()
    for name, function in inspect.getmembers(paths, inspect.isfunction):
        if name.startswith("_") or inspect.signature(function).parameters:
            continue
        value = function()
        if isinstance(value, str) and os.path.abspath(value).startswith(os.path.abspath(root) + os.sep):
            made.add(os.path.relpath(value, root).split(os.sep)[0])
    declared = {entry["path"] for entry in MOD["player_data"]["entries"]}
    assert made == declared, "paths.py makes %s, mod.json declares %s" % (sorted(made), sorted(declared))


def test_a_real_run_leaves_only_declared_files(tmp_path):
    """Runs the self-test with the data root in an empty folder and LOCALAPPDATA elsewhere: whatever
    then exists must be declared, and nothing may land in LOCALAPPDATA or stay in the temp folder."""
    import subprocess
    import sys
    data, local, temp = tmp_path / "data", tmp_path / "local", tmp_path / "temp"
    for folder in (local, temp):
        folder.mkdir()
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), LOCALAPPDATA=str(local),
               TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp))        # Python looks at TMPDIR first
    env[MOD["env_prefix"] + "_DATA_DIR"] = str(data)
    calls = [["--selftest"]]
    if os.path.exists(os.path.join(ROOT, "src", PACKAGE, "overlay.py")):
        calls.append(["--demo", "--no-overlay", "--seconds", "1"])    # a short real run; no alarm that early
    for call in calls:
        done = subprocess.run([sys.executable, "-m", PACKAGE] + call, env=env, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
    declared = {entry["path"] for entry in MOD["player_data"]["entries"]}
    left = set(os.listdir(data)) if data.exists() else set()
    assert left <= declared, sorted(left - declared)
    assert os.listdir(local) == [] and os.listdir(temp) == []


def test_no_other_file_computes_a_folder():
    for package, path in source_files():
        if os.path.basename(path) == "paths.py" and package == PACKAGE:
            continue
        text = open(path, encoding="utf-8").read()
        assert "LOCALAPPDATA" not in text and "APPDATA" not in text, path


def test_settings_defaults_and_rules_list_the_same_keys():
    file = os.path.join(ROOT, "defaults", "settings.json")
    if not os.path.exists(file):
        return
    settings = importlib.import_module(PACKAGE + ".settings")
    keys = set(json.load(open(file, encoding="utf-8")))
    assert keys == set(settings.RULES)
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    assert all("`%s`" % key in readme for key in keys)


def test_game_api_only_in_the_telemetry_package():
    telemetry = PACKAGE + "_telemetry"
    for needed in ("NOTICE.md", "client.py", "mock.py"):
        assert os.path.isfile(os.path.join(ROOT, "src", telemetry, needed))
    assert [n for n in os.listdir(os.path.join(ROOT, "src", telemetry)) if n.startswith("LicenseRef-")]
    pattern = re.compile(r"^\s*(import grpc|from grpc|from sc\.|import sc\.|from google\.protobuf)", re.M)
    for package, path in source_files(lambda name: name != telemetry):
        assert not pattern.search(open(path, encoding="utf-8").read()), path
    for package, path in source_files(lambda name: name != telemetry):
        assert "passphrase_files" not in open(path, encoding="utf-8").read(), path


def test_read_only_mod_has_no_action_call():
    if MOD["game_api"]["triggers_actions"]:
        return
    telemetry_dir = os.path.join(ROOT, "src", PACKAGE + "_telemetry")
    for package, path in source_files():
        relative = os.path.relpath(path, telemetry_dir)
        if relative.split(os.sep)[0] in STUB_DIRS or relative == "mock.py":
            continue      # generated stubs, and the stand-in game that must answer the call
        assert "TriggerGameAction" not in open(path, encoding="utf-8").read(), path


def test_no_keys_clicks_or_screen_reading():
    banned = ("SendInput", "keybd_event", "mouse_event", "pyautogui", "pynput", "ReadProcessMemory", "ImageGrab")
    for package, path in source_files():
        text = open(path, encoding="utf-8").read()
        assert not [word for word in banned if word in text], path


def test_conftest_sets_the_safety_switches():
    assert os.environ[MOD["env_prefix"] + "_FORBID_PORT"] == "2942"
    assert os.environ[MOD["env_prefix"] + "_NO_GAME_SCAN"] == "1"
