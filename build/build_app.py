"""Build the app zip (MOD_STANDARD.md, "The app zip").

    python build/build_app.py [--out build/out]

Writes build/out/<id>-app-<version>.zip and <same>.zip.json (size, SHA-256). The zip holds every
shipped package, `defaults/`, `LICENSE` and `mod.json` (with the version written in).
Reproducible: sorted entries, fixed timestamps, no __pycache__. A named input that is missing
is a build error, never a silent skip.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
SKIP_EXT = {".pyc", ".pyo"}


def read_mod():
    with open(os.path.join(ROOT, "mod.json"), encoding="utf-8") as handle:
        return json.load(handle)


def read_version(package):
    with open(os.path.join(ROOT, "src", package, "__init__.py"), encoding="utf-8") as handle:
        match = re.search(r"""^__version__\s*=\s*["']([^"']+)["']""", handle.read(), re.M)
    if not match:
        raise SystemExit("no __version__ in src/%s/__init__.py" % package)
    return match.group(1)


def files_of(src, arc_root):
    if not os.path.isdir(src):
        raise SystemExit("missing build input: %s" % src)
    out = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if os.path.splitext(name)[1] in SKIP_EXT:
                continue
            full = os.path.join(dirpath, name)
            out.append((full, arc_root + "/" + os.path.relpath(full, src).replace(os.sep, "/")))
    return out


def build(out_dir):
    mod = read_mod()
    package = mod["package"]
    version = read_version(package)
    entries = []
    for name in sorted(os.listdir(os.path.join(ROOT, "src"))):
        if name == package or name.startswith(package + "_"):
            entries += files_of(os.path.join(ROOT, "src", name), name)
    entries += files_of(os.path.join(ROOT, "defaults"), "defaults")
    if not os.path.isfile(os.path.join(ROOT, "LICENSE")):
        raise SystemExit("missing build input: LICENSE")
    entries.append((os.path.join(ROOT, "LICENSE"), "LICENSE"))
    entries.append((json.dumps(dict(mod, version=version), indent=2).encode("utf-8") + b"\n", "mod.json"))
    entries.sort(key=lambda entry: entry[1])
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.join(out_dir, "%s-app-%s.zip" % (mod["id"], version))
    with zipfile.ZipFile(zpath + ".tmp", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source, arc in entries:
            if isinstance(source, bytes):
                data = source
            else:
                with open(source, "rb") as handle:
                    data = handle.read()
            info = zipfile.ZipInfo(arc, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    os.replace(zpath + ".tmp", zpath)
    with open(zpath, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    meta = {"id": "app", "mod": mod["id"], "version": version, "file": os.path.basename(zpath),
            "size": os.path.getsize(zpath), "sha256": digest}
    with open(zpath + ".json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(meta, handle, indent=2)
        handle.write("\n")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(ROOT, "build", "out"))
    args = parser.parse_args(argv)
    print(json.dumps(build(args.out), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
