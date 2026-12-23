"""Build the portable copy: the app, a Python of its own and a start file, in one zip.

    python build/build_portable.py --project-url https://... [--out build/out]

Writes build/out/<id>-portable-<version>.zip (top folder `<folder>/`) and <same>.zip.json.
Unzipped anywhere, "Time Til Impact.cmd" starts it; everything it writes stays in `<folder>/data`.

Steps:
  1. the pinned python-build-standalone CPython (build/tools.lock.json; size and SHA-256 checked)
  2. the pinned packages of requirements-runtime.txt, installed into it with uv (binary wheels only)
  3. parts the mod never uses are removed (Tk, tests, pip, headers)
  4. smoke test with a junk PYTHONPATH and PYTHONHOME
  5. the app zip's content goes in `app/`; start file, README.txt, THIRD-PARTY.txt beside it
  6. the built folder's own self-test must pass before it is zipped
This Python is a stop-gap until the shared runtime of MOD_STANDARD.md section 9 exists.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_app  # noqa: E402

TOOLS = os.path.join(HERE, "tools")
STRIP = ["include", "libs", "Scripts", "tcl", os.path.join("Lib", "test"), os.path.join("Lib", "idlelib"),
         os.path.join("Lib", "tkinter"), os.path.join("Lib", "turtledemo"), os.path.join("Lib", "ensurepip"),
         os.path.join("Lib", "lib2to3"), os.path.join("DLLs", "_tkinter.pyd"), os.path.join("DLLs", "tcl86t.dll"),
         os.path.join("DLLs", "tk86t.dll"), os.path.join("Lib", "site-packages", "bin")]
SMOKE = ("import sys, ctypes, wave, json, threading, grpc, google.protobuf\n"
         "bad = [p for p in sys.path if 'JUNK' in p.upper()]\n"
         "assert not bad, bad\n"
         "print('RUNTIME OK', sys.version.split()[0], grpc.__version__, google.protobuf.__version__)\n")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def python_folder():
    """The unpacked pinned Python, downloaded on first use. A file of the wrong size or hash is refused."""
    with open(os.path.join(HERE, "tools.lock.json"), encoding="utf-8") as handle:
        pin = json.load(handle)["python"]
    archive = os.path.join(TOOLS, "_downloads", pin["file"])
    if not os.path.exists(archive):
        os.makedirs(os.path.dirname(archive), exist_ok=True)
        print("downloading", pin["url"], flush=True)
        urllib.request.urlretrieve(pin["url"], archive + ".part")
        os.replace(archive + ".part", archive)
    if os.path.getsize(archive) != pin["size"] or sha256(archive) != pin["sha256"]:
        raise SystemExit("the Python download does not match build/tools.lock.json: %s" % archive)
    target = os.path.join(TOOLS, "python-" + pin["runtime_id"])
    if not os.path.exists(os.path.join(target, "python", "python.exe")):
        shutil.rmtree(target, ignore_errors=True)
        with tarfile.open(archive) as tar:
            tar.extractall(target, filter="data")
    return os.path.join(target, "python"), pin


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
           and not k.startswith("TIME_TIL_IMPACT_")}
    env.update(extra)
    return env


def third_party(runtime, pin):
    """A plain list of what is bundled, with each part's licence as its own files state it."""
    lines = ["Bundled with Time 'Til Impact (portable copy)", "",
             "Python %s (python-build-standalone build %s)" % (pin["version"].split("+")[0], pin["version"].split("+")[1]),
             "  Licence: Python Software Foundation License; full text in runtime\\LICENSE.txt", ""]
    site = os.path.join(runtime, "Lib", "site-packages")
    for name in sorted(os.listdir(site)):
        if not name.endswith(".dist-info"):
            continue
        meta = {}
        with open(os.path.join(site, name, "METADATA"), encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    break
                key, _, value = line.partition(":")
                if key in ("Name", "Version", "License", "License-Expression", "Home-page"):
                    meta.setdefault(key, value.strip())
        licence = meta.get("License-Expression") or meta.get("License") or "see the files named below"
        files = [f for f in os.listdir(os.path.join(site, name))
                 if f.upper().startswith(("LICENSE", "NOTICE", "COPYING")) and os.path.isfile(os.path.join(site, name, f))]
        nested = os.path.join(site, name, "licenses")
        if os.path.isdir(nested):
            files += ["licenses\\" + f for f in sorted(os.listdir(nested))]
        lines += ["%s %s" % (meta.get("Name", name), meta.get("Version", "")), "  Licence: %s" % licence.splitlines()[0][:120],
                  "  Licence files: runtime\\Lib\\site-packages\\%s\\ (%s)" % (name, ", ".join(sorted(files)) or "METADATA"), ""]
    lines += ["Ship braking figures (app\\defaults\\ship_stats.json)",
              "  From the Star Citizen Wiki API, https://api.star-citizen.wiki (game data; non-commercial use, credit asked)", "",
              "Star Citizen game API definitions (app\\time_til_impact_telemetry\\proto, sc)",
              "  Cloud Imperium; their terms are in app\\time_til_impact_telemetry\\", ""]
    return "\r\n".join(lines)


def build(out_dir, project_url):
    mod = build_app.read_mod()
    version = build_app.read_version(mod["package"])
    app_meta = build_app.build(out_dir)
    stage = os.path.join(out_dir, "portable", mod["folder"])
    shutil.rmtree(os.path.dirname(stage), ignore_errors=True)
    os.makedirs(stage)
    source_python, pin = python_folder()
    runtime = os.path.join(stage, "runtime")
    shutil.copytree(source_python, runtime)
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv not found on PATH (it installs the pinned packages into the runtime)")
    subprocess.run([uv, "pip", "install", "--quiet", "--only-binary", ":all:", "--python", os.path.join(runtime, "python.exe"),
                    "--target", os.path.join(runtime, "Lib", "site-packages"),
                    "-r", os.path.join(ROOT, "requirements-runtime.txt")], check=True, env=clean_env())
    site = os.path.join(runtime, "Lib", "site-packages")
    for part in STRIP + [os.path.join("Lib", "site-packages", n) for n in os.listdir(site) if n == "pip" or n.startswith("pip-")]:
        path = os.path.join(runtime, part)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    for dirpath, dirnames, filenames in os.walk(runtime):
        for name in list(dirnames):
            if name == "__pycache__":
                shutil.rmtree(os.path.join(dirpath, name))
                dirnames.remove(name)
        if "uv_cache.json" in filenames:
            os.remove(os.path.join(dirpath, "uv_cache.json"))
    junk = os.path.join(out_dir, "JUNK")
    smoke = subprocess.run([os.path.join(runtime, "python.exe"), "-E", "-s", "-P", "-B", "-c", SMOKE],
                           env=clean_env(PYTHONPATH=junk, PYTHONHOME=junk), capture_output=True, text=True, cwd=out_dir)
    print(smoke.stdout.strip() or smoke.stderr.strip(), flush=True)
    if smoke.returncode != 0:
        raise SystemExit("runtime smoke test failed")
    with zipfile.ZipFile(os.path.join(out_dir, app_meta["file"])) as archive:
        archive.extractall(os.path.join(stage, "app"))
    shutil.copy2(os.path.join(ROOT, "README.md"), os.path.join(stage, "app", "README.md"))
    for name in ("start.py", "Time Til Impact.cmd"):
        shutil.copy2(os.path.join(HERE, "portable", name), os.path.join(stage, name))
    with open(os.path.join(HERE, "portable", "README.txt"), encoding="utf-8", newline="") as handle:
        text = handle.read().format(version=version, project_url=project_url, support=mod["support"])
    with open(os.path.join(stage, "README.txt"), "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    with open(os.path.join(stage, "THIRD-PARTY.txt"), "w", encoding="utf-8", newline="") as handle:
        handle.write(third_party(runtime, pin))
    with open(os.path.join(stage, "portable.txt"), "w", encoding="utf-8", newline="") as handle:
        handle.write("This is a portable copy: everything it writes stays in the data folder here.\r\n")
    # the finished folder must pass its own self-test, started the way a player starts it
    test = subprocess.run(["cmd.exe", "/c", os.path.join(stage, "Time Til Impact.cmd"), "--selftest"],
                          env=clean_env(PYTHONPATH=junk, PYTHONHOME=junk), capture_output=True, text=True, stdin=subprocess.DEVNULL)
    last = (test.stdout.strip().splitlines() or [""])[-1]
    print(last, flush=True)
    if test.returncode != 0 or not last.startswith("SELFTEST"):
        raise SystemExit("the portable copy failed its self-test:\n" + test.stdout + test.stderr)
    shutil.rmtree(os.path.join(stage, "data"), ignore_errors=True)        # the self-test's own traces do not ship
    entries = []
    for dirpath, dirnames, filenames in os.walk(stage):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            entries.append((full, mod["folder"] + "/" + os.path.relpath(full, stage).replace(os.sep, "/")))
    zpath = os.path.join(out_dir, "%s-portable-%s.zip" % (mod["id"], version))
    with zipfile.ZipFile(zpath + ".tmp", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for full, arc in entries:
            info = zipfile.ZipInfo(arc, build_app.FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(full, "rb") as handle:
                archive.writestr(info, handle.read())
    os.replace(zpath + ".tmp", zpath)
    meta = {"mod": mod["id"], "version": version, "file": os.path.basename(zpath), "size": os.path.getsize(zpath),
            "sha256": sha256(zpath), "files": len(entries), "python": pin["version"], "selftest": last}
    with open(zpath + ".json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(meta, handle, indent=2)
        handle.write("\n")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(ROOT, "build", "out"))
    parser.add_argument("--project-url", required=True, help="the public page with the source; printed in README.txt")
    args = parser.parse_args(argv)
    print(json.dumps(build(os.path.abspath(args.out), args.project_url), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
