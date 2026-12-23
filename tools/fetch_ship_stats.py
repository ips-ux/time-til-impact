"""Developer tool: rebuilds defaults/ship_stats.json from the Star Citizen Wiki API.

    python tools/fetch_ship_stats.py [--cache DIR]

The mod itself never goes online; this runs on the developer's PC before a release, and the
result ships as plain data. Per ship it keeps the thruster strength in g (main, retro, VTOL)
that the Wiki extracted from the game files. Run it again after every game patch and read the
printed summary: the version line says which game build the numbers are from.
"""
import argparse
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.star-citizen.wiki/api/v2/vehicles?limit=50&page=%d"
MAX_G = 40.0


def page(number, cache):
    path = os.path.join(cache, "page-%d.json" % number) if cache else None
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    request = urllib.request.Request(API % number, headers={"Accept": "application/json",
                                                            "User-Agent": "time-til-impact dev tool"})
    with urllib.request.urlopen(request, timeout=120) as reply:
        data = json.load(reply)
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
    return data


def thruster_g(vehicle):
    out = {}
    for thruster in ((vehicle.get("propulsion") or {}).get("thrusters") or []):
        kind, g = str(thruster.get("type", "")).lower(), thruster.get("g")
        if kind in ("main", "retro", "vtol") and isinstance(g, (int, float)) and 0 < g <= MAX_G:
            out[kind] = round(float(g), 2)
    return out


def collect(cache=None):
    ships, versions, skipped, number = {}, {}, [], 1
    while True:
        data = page(number, cache)
        for vehicle in data["data"]:
            class_name = vehicle.get("class_name")
            if not class_name or not vehicle.get("is_spaceship"):
                continue
            g = thruster_g(vehicle)
            if "retro" not in g:
                skipped.append(class_name)
                continue
            ships[class_name.lower()] = dict(name=vehicle.get("game_name") or vehicle.get("name") or class_name, **g)
            versions[vehicle.get("version")] = versions.get(vehicle.get("version"), 0) + 1
        if number >= data["meta"]["last_page"]:
            break
        number += 1
    return ships, versions, skipped


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", help="folder to keep the downloaded pages in (re-runs read them)")
    parser.add_argument("--out", default=os.path.join(ROOT, "defaults", "ship_stats.json"))
    args = parser.parse_args(argv)
    if args.cache:
        os.makedirs(args.cache, exist_ok=True)
    ships, versions, skipped = collect(args.cache)
    version = max(versions, key=versions.get)
    result = {"source": "Star Citizen Wiki API (api.star-citizen.wiki), values extracted from the game files",
              "game_version": version, "unit": "g (1 g = 9.80665 m/s2), ship without cargo",
              "ships": dict(sorted(ships.items()))}
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, indent=1)
        handle.write("\n")
    print("ships written: %d   game versions seen: %s" % (len(ships), versions))
    print("spaceships skipped (no usable retro thrust): %d  %s" % (len(skipped), ", ".join(sorted(skipped)[:12])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
