"""The built app zip is a version folder that passes its self-test from an awkward path."""
import importlib.util
import json
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MOD = json.load(open(os.path.join(ROOT, "mod.json"), encoding="utf-8"))
BOOTSTRAP = ("import sys, runpy; root = sys.argv.pop(1); sys.path.insert(0, root); "
             "runpy.run_module(%r, run_name='__main__', alter_sys=True)" % MOD["package"])


def build(tmp_path):
    spec = importlib.util.spec_from_file_location("build_app", os.path.join(ROOT, "build", "build_app.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, module.build(str(tmp_path / "out"))


def test_zip_contents_and_reproducible(tmp_path):
    module, meta = build(tmp_path)
    path = tmp_path / "out" / meta["file"]
    assert meta["file"] == "%s-app-%s.zip" % (MOD["id"], meta["version"])
    assert meta["size"] == path.stat().st_size
    first = path.read_bytes()
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        shipped = json.loads(archive.read("mod.json"))
    assert shipped["version"] == meta["version"] and shipped["id"] == MOD["id"]
    tops = {name.split("/")[0] for name in names}
    assert tops == {MOD["package"], MOD["package"] + "_telemetry", "defaults", "mod.json", "LICENSE"}
    assert "defaults/settings.json" in names and "defaults/ship_stats.json" in names
    assert all("defaults/sounds/%s.wav" % name in names for name in
               ("initiate-TTI", "alarm-level-1", "alarm-level-2", "warning-female", "danger-female", "abort-female"))
    assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc") or n.startswith(("tests/", "tools/", "build/"))]
    module.build(str(tmp_path / "out"))
    assert path.read_bytes() == first


def test_built_copy_passes_selftest_from_an_awkward_folder(tmp_path):
    module, meta = build(tmp_path)
    version_dir = tmp_path / "Mods tést 名前" / "versions" / meta["version"]
    version_dir.mkdir(parents=True)
    with zipfile.ZipFile(tmp_path / "out" / meta["file"]) as archive:
        archive.extractall(version_dir)
    appdata = tmp_path / "empty-localappdata"
    appdata.mkdir()
    env = dict(os.environ, PYTHONPATH=str(tmp_path / "junk"), LOCALAPPDATA=str(appdata), PYTHONIOENCODING="utf-8")
    for key in list(env):
        if key.startswith(MOD["env_prefix"] + "_") and key.endswith("_DIR"):
            del env[key]       # the built copy must find its own folders
    for call, last in ((["--selftest"], "SELFTEST "), (["--version"], meta["version"])):
        done = subprocess.run([sys.executable, "-s", "-P", "-c", BOOTSTRAP, str(version_dir)] + call,
                              capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
        final = done.stdout.strip().splitlines()[-1]
        assert final.startswith(last)
        if call == ["--selftest"]:
            passed, total = final.split()[1].split("/")
            assert passed == total and int(total) >= 5
    assert list(appdata.iterdir()) == []      # the self-test writes nothing into the player's folders
