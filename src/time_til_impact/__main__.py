"""Entry point.

    python -m time_til_impact              run against the game
    python -m time_til_impact --demo       show the overlay with a scripted dive (no game needed)
    python -m time_til_impact --selftest   last line `SELFTEST <passed>/<total>`; exit 0 only when all passed
    python -m time_til_impact --version

Exit codes (MOD_STANDARD.md): 0 ok, 1 a fault in the mod, 3 a problem on this PC or in the player's files.
"""
import argparse
import os
import sys
import time


def _safe_output():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def selftest():
    """Built-in data only, in a throw-away data folder; no game, no window, no sound played."""
    import shutil
    import tempfile
    from . import paths
    checks = []

    def check(name, fn):
        try:
            ok = bool(fn())
        except Exception as error:  # a self-test reports, it does not crash
            ok = False
            name += " (%s: %s)" % (type(error).__name__, error)
        checks.append(ok)
        print(("ok   " if ok else "FAIL ") + name)

    keep = os.environ.get(paths.ENV_PREFIX + "_DATA_DIR")
    scratch = tempfile.mkdtemp(prefix="time-til-impact-selftest-")
    os.environ[paths.ENV_PREFIX + "_DATA_DIR"] = scratch
    try:
        from . import app, model, settings, sound
        cfg = settings.defaults()
        check("defaults: every setting has a rule and a valid value",
              lambda: set(cfg) == set(settings.RULES) and settings.load(os.path.join(scratch, "none.json")) == (cfg, []))
        facts = {"sequence": 1, "in_game": True, "in_vehicle": True, "ship_class": "X", "ship_name": "X",
                 "landed": False, "speed": 100.0, "radar_altitude": 3000.0, "vertical_speed": -100.0,
                 "altitude": 3500.0, "gravity_g": 1.0}
        thrust = cfg["assumed_brake_g"] * model.G0
        net = thrust * cfg["safety_factor"] - model.G0
        stop = 100.0 * 100.0 / (2 * net) + 100.0 * cfg["reaction_s"]     # height of the braking point

        def at(height, **change):
            return model.assess(dict(facts, radar_altitude=height, **change), 1, thrust, cfg)
        check("timer: 3000 m at 100 m/s is 00:30", lambda: at(3000.0)["clock"] == "00:30" and at(3000.0)["level"] == model.OK)
        check("caution inside %.0f s of the braking point" % cfg["caution_s"],
              lambda: at(stop + 100.0 * (cfg["caution_s"] - 1))["level"] == model.CAUTION)
        check("warning inside %.0f s" % cfg["warning_s"],
              lambda: at(stop + 100.0 * (cfg["warning_s"] - 1))["level"] == model.WARNING)
        check("mayday below the braking point",
              lambda: at(stop - 10.0)["level"] == model.TOO_LATE and at(stop - 10.0)["line"] == "MAYDAY MAYDAY")
        check("hidden when landed, on foot, or away from a planet",
              lambda: at(50.0, landed=True)["level"] == at(50.0, in_vehicle=False)["level"]
              == at(50.0, altitude=None)["level"] == model.HIDDEN)
        check("climbing shows --:--", lambda: at(500.0, vertical_speed=30.0)["clock"] == "--:--")
        check("telemetry stubs load", lambda: __import__("time_til_impact_telemetry.client", fromlist=["x"]).flight_facts)
        played = []

        class Recorder:
            play = staticmethod(lambda name: played.append(name))
            stop = staticmethod(lambda name: played.append("stop " + name))
            close = staticmethod(lambda: None)
        sounds = sound.Sounds(cfg, player=lambda files: Recorder(), clock=lambda: 0.0)
        check("all six recordings are readable and converted",
              lambda: sorted(sounds.files) == sorted(sound.NAMES) and not sounds.notes
              and all(os.path.getsize(path) > 1000 for path in sounds.files.values()))
        sounds.update({"level": model.WARNING, "recovering": False, "brake_in": 1.0})
        sounds.update({"level": model.WARNING, "recovering": True, "brake_in": 1.5})
        check("a warning starts the pop-up sound, the voice and the alarm; braking stops the alarm",
              lambda: played == [sound.INITIATE, "stop " + sound.INITIATE, "danger-female", sound.ALARM_2,
                                 "stop " + sound.ALARM_2])
        check("ship table: a known ship brakes harder than the assumed %.0f g" % cfg["assumed_brake_g"],
              lambda: app.load_ship_stats().retro_g("ORIG_300i", None, cfg["assumed_brake_g"]) > cfg["assumed_brake_g"])

        class OneFrame:
            def facts(self):
                return dict(facts, radar_altitude=30.0), time.monotonic()
        check("controller: frame in, alarm out", lambda: app.Controller(OneFrame(), cfg).tick()["level"] == model.TOO_LATE)
    finally:
        if keep is None:
            os.environ.pop(paths.ENV_PREFIX + "_DATA_DIR", None)
        else:
            os.environ[paths.ENV_PREFIX + "_DATA_DIR"] = keep
        shutil.rmtree(scratch, ignore_errors=True)
    print("SELFTEST %d/%d" % (sum(checks), len(checks)))
    return 0 if all(checks) else 1


def run(args):
    from . import app, discovery, paths, settings, sound
    from time_til_impact_telemetry import client
    cfg, problems = settings.load()
    for problem in problems:
        print("NOTE " + problem, flush=True)

    def on_status(code, text):
        print("%s game link: %s" % (time.strftime("%H:%M:%S"), text), flush=True)

    server = None
    if args.demo:
        from time_til_impact_telemetry import mock
        server, _game, port = mock.serve(0, scenario=mock.SCENARIOS[args.demo])
        link = client.Link(address="127.0.0.1:%d" % port, passphrase="test", on_status=on_status)
        cfg = dict(cfg, learn_braking=False)     # a demo teaches nothing about real ships
        print("DEMO: scripted '%s', not the game" % args.demo, flush=True)
    elif args.address:
        link = client.Link(address=args.address, passphrase=args.passphrase, on_status=on_status)
    else:
        link = client.Link(channel_dir=discovery.find_channel_dir(), on_status=on_status)
    link.start()
    controller = app.Controller(link, cfg)
    old_choice = app.take_old_mute_choice()
    if old_choice is not None:
        settings.save({"muted": old_choice})
        cfg["muted"] = old_choice
    sounds = sound.Sounds(cfg)
    for note in sounds.notes:
        print("NOTE " + note, flush=True)
    sounds.set_muted(args.mute or cfg["muted"] or sounds.muted)

    def remember(changes):
        problem = settings.save(changes)
        if problem:
            print("NOTE " + problem, flush=True)

    def toggle_mute():
        sounds.set_muted(not sounds.muted)
        remember({"muted": sounds.muted})
        print("%s sound %s" % (time.strftime("%H:%M:%S"), "muted" if sounds.muted else "on"), flush=True)
        return sounds.volume, sounds.muted

    def set_volume(value, final):
        """From the slider: while it is dragged (final False) nothing changes yet."""
        if not final:
            return value, value <= sound.QUIET
        sounds.set_volume(value)
        remember({"volume": round(sounds.volume, 2), "muted": sounds.muted})
        print("%s sound %s" % (time.strftime("%H:%M:%S"),
                               "muted" if sounds.muted else "volume %d %%" % round(sounds.volume * 100)), flush=True)
        return (0.0 if sounds.muted else sounds.volume), sounds.muted

    def log(text):
        """One line into logs\\time-til-impact.log; the file starts again when it reaches 200 KB."""
        try:
            path = os.path.join(paths.logs_dir(), "time-til-impact.log")
            big = os.path.exists(path) and os.path.getsize(path) > 200000
            with open(path, "w" if big else "a", encoding="utf-8") as handle:
                handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
        except OSError:
            pass

    started = time.monotonic()
    state = {"next_scan": 0.0, "level": None, "brake": None, "shown": False}
    overlay = None
    if not args.no_overlay:
        from . import overlay as overlay_module
        overlay = overlay_module.Overlay(dict(cfg, volume=sounds.volume), x=args.x, on_mute=toggle_mute,
                                         on_volume=set_volume, muted=sounds.muted, sound_available=sounds.enabled)
        if cfg["glass_blur"] and not overlay.frosted:
            print("NOTE this Windows cannot blur behind the panel; it is drawn as dark glass instead", flush=True)
        if cfg["mute_hotkey"] and not overlay.hotkey:
            print("NOTE mute hotkey '%s' is not usable (not understood, or another program has it)" % cfg["mute_hotkey"],
                  flush=True)

    def tick():
        now = time.monotonic()
        if not args.demo and not args.address and link.status in ("no_game_folder", "no_passphrase") \
                and now >= state["next_scan"]:
            state["next_scan"] = now + 5.0
            link.set_channel_dir(discovery.find_channel_dir())
        view = controller.tick()
        sounds.update(view)
        if view["shown"] != state["shown"]:
            state["shown"] = view["shown"]
            facts = link.facts()[0] or {}
            log("panel %s: level=%s in_vehicle=%s landed=%s height=%s descent=%s" % (
                "appears" if view["shown"] else "leaves", view["level"], facts.get("in_vehicle"), facts.get("landed"),
                facts.get("radar_altitude"), view["descent"]))
        if controller.brake != state["brake"] and controller.brake[0]:
            state["brake"] = controller.brake
            print("%s ship: %s, braking counted at %.2f g (%s)" % ((time.strftime("%H:%M:%S"),) + controller.brake),
                  flush=True)
        if overlay:
            overlay.show(view, now)
        if args.no_overlay and view["level"] != state["level"]:
            state["level"] = view["level"]
            print("%6.1f %-8s %s %s" % (now - started, view["level"], view["clock"], view["line"]), flush=True)
        if args.seconds and now - started >= args.seconds:
            raise KeyboardInterrupt

    print("Time 'Til Impact is running. Close this window (or press Ctrl+C) to stop.", flush=True)
    try:
        if overlay:
            overlay.run(tick)
        else:
            while True:
                tick()
                time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        controller.flush()
        sounds.close()
        if overlay:
            overlay.close()
        link.stop()
        if server:
            server.stop(0)
    return 0


def main(argv=None):
    _safe_output()
    from . import __version__
    parser = argparse.ArgumentParser(prog="time_til_impact", description="Time 'Til Impact")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--demo", nargs="?", const="dive", choices=["dive", "crash"],
                        help="show the overlay with a scripted flight instead of the game")
    parser.add_argument("--no-overlay", action="store_true", help="print level changes instead of showing the panel")
    parser.add_argument("--mute", action="store_true", help="start this run with the sound muted")
    parser.add_argument("--seconds", type=float, default=0, help="stop after this many seconds")
    parser.add_argument("--address", help="(tests) a stand-in service, e.g. 127.0.0.1:2943")
    parser.add_argument("--passphrase", default="test", help="(tests) passphrase for --address")
    parser.add_argument("--x", type=int, default=None, help="left edge of the panel in pixels (default: centred)")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.selftest:
        return selftest()
    return run(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as error:
        print("Time 'Til Impact cannot run on this PC: %s" % error, file=sys.stderr)
        sys.exit(3)
