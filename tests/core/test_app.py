import json
import math
import os
import struct
import wave

import pytest

from time_til_impact import app, model, overlay, paths, sound


class FakeLink:
    def __init__(self):
        self.now = 0.0
        self.value = None
        self.sequence = 0

    def set(self, value):
        self.sequence += 1
        self.value = None if value is None else dict(value, sequence=self.sequence)

    def facts(self):
        return self.value, self.now


def make(cfg):
    link = FakeLink()
    return link, app.Controller(link, cfg, clock=lambda: link.now)


def brake_point(cfg, g=None, descent=100.0):
    """Height at which full braking must start, for a ship counted at `g`."""
    net = (g or cfg["assumed_brake_g"]) * model.G0 * cfg["safety_factor"] - model.G0
    return descent * descent / (2 * net) + descent * cfg["reaction_s"]


def test_no_frame_is_hidden(cfg):
    link, controller = make(cfg)
    assert controller.tick()["level"] == model.HIDDEN


def test_alarm_rises_at_once_and_falls_after_a_hold(cfg, facts):
    link, controller = make(cfg)
    link.set(dict(facts, radar_altitude=brake_point(cfg) - 50))
    assert controller.tick()["level"] == model.TOO_LATE
    link.now = 0.2
    link.set(dict(facts, radar_altitude=9000.0))
    view = controller.tick()
    assert view["level"] == model.TOO_LATE and view["line"] == "MAYDAY MAYDAY"   # still held
    link.now = 1.0
    link.set(dict(facts, radar_altitude=9000.0))
    assert controller.tick()["level"] == model.OK


def test_landing_hides_at_once(cfg, facts):
    link, controller = make(cfg)
    link.set(dict(facts, radar_altitude=brake_point(cfg) - 50))
    controller.tick()
    link.now = 0.1
    link.set(dict(facts, landed=True))
    assert controller.tick()["level"] == model.HIDDEN


def fly(link, controller, facts, seconds, height, descent, slow_by=0.0, start=0.0):
    """Feeds frames at 20 Hz: `descent` m/s at first, slowing by `slow_by` m/s2. Returns the views."""
    views, steps = [], int(seconds * 20)
    for i in range(steps):
        link.now = start + i * 0.05
        link.set(dict(facts, radar_altitude=height, vertical_speed=-descent, speed=descent))
        views.append(controller.tick())
        height -= descent * 0.05
        descent = max(0.0, descent - slow_by * 0.05)
    return views


def test_steady_dive_counts_down_then_warns(cfg, facts):
    link, controller = make(cfg)
    views = fly(link, controller, facts, 6.0, brake_point(cfg) + 500.0, 100.0)
    lines = [v["line"] for v in views]
    assert lines[0] == "BRAKE IN 5 s" and "BRAKE NOW" in lines and lines[-1] == "MAYDAY MAYDAY"
    assert not any(v["recovering"] for v in views) and "BRAKING" not in lines


def test_pilot_already_braking_is_not_told_to_brake(cfg, facts):
    # In the warning zone the pilot brakes harder than the ship is counted for: the margin grows, so
    # the panel says BRAKING and goes quiet. It must not walk back through "BRAKE NOW" and
    # "BRAKE IN n s" as if the advice were arriving late.
    link, controller = make(cfg)
    before = fly(link, controller, facts, 1.0, brake_point(cfg) + 250.0, 100.0)
    assert before[-1]["level"] == model.WARNING and before[-1]["line"] == "BRAKE NOW"
    height = brake_point(cfg) + 250.0 - 100.0
    after = fly(link, controller, facts, 3.0, height, 100.0, slow_by=15.0, start=1.0)
    easing = [v for v in after[8:] if v["level"] in (model.CAUTION, model.WARNING)]
    assert easing and all(v["line"] == "BRAKING" and v["recovering"] for v in easing)
    assert not [v for v in after[8:] if v["line"].startswith("BRAKE ")]


def test_weak_braking_keeps_the_warning(cfg, facts):
    # slowing, but not enough: the margin still shrinks, so the warning stays and escalates
    link, controller = make(cfg)
    views = fly(link, controller, facts, 4.0, brake_point(cfg) + 250.0, 100.0, slow_by=1.0)
    assert not any(v["recovering"] for v in views)
    assert views[-1]["level"] == model.TOO_LATE


def test_mayday_is_never_softened(cfg, facts):
    link, controller = make(cfg)
    views = fly(link, controller, facts, 1.5, brake_point(cfg) - 150.0, 100.0, slow_by=15.0)
    mayday = [v for v in views if v["level"] == model.TOO_LATE]
    assert mayday and all(v["line"] == "MAYDAY MAYDAY" and not v["recovering"] for v in mayday)


def test_ship_table_is_used_for_a_known_ship(cfg, facts):
    known = dict(facts, ship_class="ORIG_300i", ship_name="Origin 300i")
    height = brake_point(cfg) - 50           # mayday for a ship counted at the assumed 2 g
    link, controller = make(cfg)
    link.set(dict(known, radar_altitude=height))
    view = controller.tick()
    assert view["level"] == model.CAUTION and controller.brake == ("Origin 300i", 4.41, "ship table")
    assert view["brake_in"] == pytest.approx((height - brake_point(cfg, 4.41)) / 100.0, abs=0.01)
    link, controller = make(dict(cfg, use_ship_stats=False))
    link.set(dict(known, radar_altitude=height))
    assert controller.tick()["level"] == model.TOO_LATE and controller.brake[2] == "assumed"


def test_unknown_ship_and_unbelievable_figure_fall_back(cfg, facts):
    link, controller = make(cfg)
    link.set(facts)
    controller.tick()
    assert controller.brake == ("Test Ship", cfg["assumed_brake_g"], "assumed")
    link.set(dict(facts, ship_class="AEGS_Avenger_Titan", ship_name="Aegis Avenger Titan"))   # 0.09 g in the table
    controller.tick()
    assert controller.brake[1:] == (cfg["assumed_brake_g"], "assumed")


def test_shipped_ship_table_is_sane():
    data = json.load(open(os.path.join(paths.defaults_dir(), "ship_stats.json"), encoding="utf-8"))
    assert data["game_version"] and data["source"]
    ships = data["ships"]
    assert len(ships) > 150 and all(key == key.lower() for key in ships)
    assert all(isinstance(row["name"], str) and 0 < row["retro"] <= 40 for row in ships.values())
    assert app.load_ship_stats().retro_g("orig_300i", None, 2.0) == ships["orig_300i"]["retro"]


def test_learned_braking_is_saved_and_used_next_time(cfg, facts):
    link, controller = make(cfg)
    speed = 150.0
    for i in range(40):
        link.now = i * 0.05
        link.set(dict(facts, speed=speed, vertical_speed=-speed, radar_altitude=9000.0))
        controller.tick()
        speed -= 40.0 * 0.05
    controller.flush()
    saved = json.load(open(app.ships_file(), encoding="utf-8"))
    assert 45.0 < saved["TEST_Ship"] < 52.0
    # same height and speed: mayday with the assumed thrust, seconds in hand with the learned one
    height = brake_point(cfg) - 50
    link2, fresh = make(cfg)
    link2.set(dict(facts, radar_altitude=height))
    view = fresh.tick()
    assert view["level"] == model.CAUTION and view["brake_in"] > 4.0 and fresh.brake[2] == "learned"
    link3, unlearned = make(dict(cfg, learn_braking=False))
    link3.set(dict(facts, radar_altitude=height))
    assert unlearned.tick()["level"] == model.TOO_LATE


def test_damaged_ships_file_is_an_empty_table(cfg, facts):
    with open(app.ships_file(), "w", encoding="utf-8") as handle:
        handle.write('{"A": "fast", "B": -3, "C": 40, "D": true')
    assert app.load_ships() == {}
    with open(app.ships_file(), "w", encoding="utf-8") as handle:
        handle.write('{"A": "fast", "B": -3, "C": 40, "D": true}')
    assert app.load_ships() == {"C": 40.0}
    link, controller = make(cfg)
    link.set(facts)
    assert controller.tick()["level"] == model.OK


class FakePlayer:
    def __init__(self):
        self.calls = []

    def play(self, name):
        self.calls.append(name)

    def stop(self, name):
        self.calls.append("stop " + name)

    def close(self):
        self.calls.append("close")


def sounds(cfg):
    """-> (Sounds, player, clock list): set clock[0] to move time."""
    player, now = FakePlayer(), [100.0]
    return sound.Sounds(cfg, player=lambda files: player, clock=lambda: now[0]), player, now


def view(level, brake_in=None, recovering=False):
    return {"level": level, "brake_in": brake_in, "recovering": recovering}


def run_for(s, now, seconds, a_view, step=0.05):
    for _ in range(int(round(seconds / step))):
        s.update(a_view)
        now[0] += step


def test_all_shipped_recordings_convert(cfg):
    s, player, now = sounds(cfg)
    assert sorted(s.files) == sorted(sound.NAMES) and s.notes == []
    for name, path in s.files.items():
        assert os.path.dirname(path) == paths.cache_dir()
        with wave.open(path) as handle:
            assert handle.getsampwidth() == 2 and handle.getnchannels() in (1, 2)
            assert abs(handle.getnframes() / handle.getframerate() - s.lengths[name]) < 0.001
        assert 0.15 < s.lengths[name] < 2.5


def test_pop_up_sound_plays_when_the_panel_appears_and_not_again_at_once(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.HIDDEN))
    assert player.calls == []
    s.update(view(model.IDLE))
    s.update(view(model.OK))
    assert player.calls == [sound.INITIATE]
    s.update(view(model.HIDDEN))
    now[0] += sound.INITIATE_AGAIN_AFTER_S - 1
    s.update(view(model.IDLE))
    assert player.calls.count(sound.INITIATE) == 1
    s.update(view(model.HIDDEN))
    now[0] += 2
    s.update(view(model.IDLE))
    assert player.calls.count(sound.INITIATE) == 2


def test_caution_is_a_slow_alarm_and_one_spoken_warning(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    player.calls.clear()
    run_for(s, now, 4.6, view(model.CAUTION, 6.0))
    assert player.calls.count("warning-female") == 1 and player.calls[0] == "warning-female"
    assert player.calls.count(sound.ALARM_1) == 4            # at 0, 1.5, 3.0, 4.5 s
    assert sound.ALARM_2 not in player.calls


def test_warning_alarm_speeds_up_towards_the_braking_point(cfg):
    lengths = {sound.ALARM_2: 0.5}
    slow = sound.alarm_every(model.WARNING, cfg["warning_s"], lengths, cfg)
    mid = sound.alarm_every(model.WARNING, cfg["warning_s"] / 2, lengths, cfg)
    fast = sound.alarm_every(model.WARNING, 0.0, lengths, cfg)
    assert slow == sound.WARNING_SLOWEST_S > mid > fast == 0.5 + sound.ALARM_GAP_S
    assert sound.alarm_every(model.TOO_LATE, -3.0, lengths, cfg) == fast      # a set rate past the point of no return
    assert sound.alarm_every(model.WARNING, 99.0, lengths, cfg) == slow
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    player.calls.clear()
    run_for(s, now, 3.0, view(model.WARNING, cfg["warning_s"]))
    early = player.calls.count(sound.ALARM_2)
    player.calls.clear()
    run_for(s, now, 3.0, view(model.WARNING, 0.1))
    assert player.calls.count(sound.ALARM_2) > early >= 2
    assert player.calls.count("danger-female") == 0          # said once, when the level began


def test_rising_levels_speak_in_turn_and_abort_repeats(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    player.calls.clear()
    run_for(s, now, 0.5, view(model.CAUTION, 5.0))
    run_for(s, now, 0.5, view(model.WARNING, 2.0))
    assert player.calls[:2] == ["warning-female", sound.ALARM_1]
    at = player.calls.index("danger-female")
    assert player.calls[at - 1] == "stop warning-female"     # the higher level cuts the lower one's word
    assert player.calls[at + 1:at + 3] == ["stop " + sound.ALARM_1, sound.ALARM_2]
    player.calls.clear()
    run_for(s, now, 5.0, view(model.TOO_LATE, -1.0))
    gap = s.lengths["abort-female"] + sound.ABORT_PAUSE_S
    assert player.calls[0] == "stop danger-female" and player.calls[1] == "abort-female"
    assert player.calls.count("abort-female") == int(4.95 / gap) + 1 >= 3
    assert player.calls.count(sound.ALARM_2) == int(4.95 / (s.lengths[sound.ALARM_2] + sound.ALARM_GAP_S)) + 1


def test_braking_silences_the_alarm_and_coming_back_does_not_nag(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    player.calls.clear()
    run_for(s, now, 0.3, view(model.WARNING, 2.0))
    run_for(s, now, 1.0, view(model.WARNING, 2.5, recovering=True))
    assert player.calls == ["danger-female", sound.ALARM_2, "stop " + sound.ALARM_2]     # the word may finish
    run_for(s, now, 0.3, view(model.WARNING, 2.0))
    assert player.calls[3:] == [sound.ALARM_2]               # alarm again, the word not: said 1.3 s ago
    now[0] += sound.SAY_AGAIN_AFTER_S
    s.update(view(model.WARNING, 2.5, recovering=True))
    s.update(view(model.WARNING, 2.0))
    assert player.calls.count("danger-female") == 2


def test_everything_stops_when_the_danger_is_over_or_the_mod_closes(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    player.calls.clear()
    s.update(view(model.TOO_LATE, -1.0))
    s.update(view(model.HIDDEN))
    assert player.calls == ["abort-female", sound.ALARM_2, "stop " + sound.ALARM_2, "stop abort-female"]
    s.update(view(model.CAUTION, 5.0))
    player.calls.clear()
    s.close()
    assert player.calls == ["stop " + sound.ALARM_1, "stop warning-female", "close"]


def write_wav(path, kind, bits, values, channels=1, rate=8000):
    if kind == 3:
        body = struct.pack("<%df" % len(values), *values)
    else:
        body = b"".join(int(v * (2 ** (bits - 1) - 1)).to_bytes(bits // 8, "little", signed=True) for v in values)
    form = struct.pack("<HHIIHH", kind, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits)
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", 36 + len(body)) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + form
                     + b"data" + struct.pack("<I", len(body)) + body)


def test_wav_reader_handles_the_sample_types_and_refuses_the_rest(tmp_path):
    values = [0.0, 0.5, -0.5, 1.0, -1.0, 0.25]
    for kind, bits in ((1, 16), (1, 24), (1, 32), (3, 32)):
        path = str(tmp_path / ("%d-%d.wav" % (kind, bits)))
        write_wav(path, kind, bits, values)
        channels, rate, samples = sound.read_wav(path)
        assert (channels, rate, len(samples)) == (1, 8000, 6)
        assert all(abs(got - want * 32767) <= 1 for got, want in zip(samples, values)), (kind, bits, list(samples))
    bad = str(tmp_path / "bad.wav")
    write_wav(bad, 1, 8, [0.1, 0.2])
    for path, content in ((bad, None), (str(tmp_path / "text.wav"), b"hello there, not sound")):
        if content:
            with open(path, "wb") as handle:
                handle.write(content)
        with pytest.raises(ValueError):
            sound.read_wav(path)


def test_convert_cuts_silence_applies_volume_and_keeps_stereo(tmp_path):
    source, target = str(tmp_path / "in.wav"), str(tmp_path / "out.wav")
    frames = [0.0] * 800 + [0.8, -0.8] * 400 + [0.0] * 1600          # 0.1 s silence, 0.1 s sound, 0.2 s silence
    write_wav(source, 1, 24, [v for v in frames for _ in range(2)], channels=2)
    seconds = sound.convert(source, target, 0.5)
    assert abs(seconds - 0.1) < 0.002
    with wave.open(target) as handle:
        assert (handle.getnchannels(), handle.getsampwidth(), handle.getframerate()) == (2, 2, 8000)
        data = struct.unpack("<%dh" % (handle.getnframes() * 2), handle.readframes(handle.getnframes()))
    assert abs(max(data) - 0.4 * 32767) < 40 and abs(data[0]) < 400 and abs(data[-1]) < 400
    write_wav(source, 1, 16, [0.0] * 500)
    with pytest.raises(ValueError):
        sound.convert(source, target, 0.5)


def test_the_players_own_recording_wins_and_a_broken_one_falls_back(cfg):
    write_wav(os.path.join(paths.sounds_dir(), "abort-female.wav"), 1, 16, [0.5, -0.5] * 2000)
    with open(os.path.join(paths.sounds_dir(), "alarm-level-1.wav"), "wb") as handle:
        handle.write(b"RIFF")
    s, player, now = sounds(cfg)
    assert abs(s.lengths["abort-female"] - 0.5) < 0.01                 # the player's half second, not the shipped one
    assert abs(s.lengths[sound.ALARM_1] - 0.25) < 0.02                 # shipped file used
    assert len(s.notes) == 1 and "alarm-level-1" in s.notes[0]
    assert sorted(s.files) == sorted(sound.NAMES)


def test_outdated_cache_files_are_removed_and_the_players_files_are_not(cfg):
    old = [os.path.join(paths.cache_dir(), name) for name in ("tone-caution-60.wav", "mayday-v2-60.wav", "x.wav.tmp")]
    other = os.path.join(paths.cache_dir(), "notes.txt")
    own = os.path.join(paths.sounds_dir(), "tone-caution-60.wav")
    for path in old + [other, own]:
        with open(path, "wb") as handle:
            handle.write(b"x")
    s, player, now = sounds(cfg)
    first = sorted(os.listdir(paths.cache_dir()))
    assert not any(os.path.exists(path) for path in old) and os.path.exists(other) and os.path.exists(own)
    assert len(first) == 7 and set(os.path.join(paths.cache_dir(), n) for n in first) == set(s.files.values()) | {other}
    louder, _, _ = sounds(dict(cfg, volume=0.9))                     # another volume: new files, the old ones go
    again = sorted(os.listdir(paths.cache_dir()))
    assert len(again) == 7 and set(again) & set(first) == {"notes.txt"}


def test_sound_off_writes_and_plays_nothing(cfg):
    s, player, now = sounds(dict(cfg, sound=False))
    s.update(view(model.TOO_LATE, -1.0))
    s.close()
    assert player.calls == [] and not os.path.exists(os.path.join(paths.data_dir(), "cache"))


def test_panel_appears_and_leaves_steadily_but_alarms_are_never_delayed(cfg, facts):
    link, controller = make(cfg)
    link.set(dict(facts, radar_altitude=brake_point(cfg) - 50))
    view = controller.tick()
    assert view["level"] == model.TOO_LATE and view["shown"] is False      # the alarm is there at once
    link.now = app.Controller.SHOW_AFTER_S + 0.01
    assert controller.tick()["shown"] is True
    # a bounce on landing: "landed" for a moment, then flying again, then landed for good
    link.now = 5.0
    link.set(dict(facts, landed=True))
    view = controller.tick()
    assert view["level"] == model.HIDDEN and view["shown"] is True
    link.now = 5.3
    link.set(dict(facts, radar_altitude=9000.0))
    assert controller.tick()["shown"] is True
    link.now = 6.0
    link.set(dict(facts, landed=True))
    assert controller.tick()["shown"] is True
    link.now = 6.0 + app.Controller.HIDE_AFTER_S - 0.05
    assert controller.tick()["shown"] is True
    link.now = 6.0 + app.Controller.HIDE_AFTER_S + 0.01
    assert controller.tick()["shown"] is False
    # a blip of "flying" while parked does not bring it back
    link.now = 20.0
    link.set(dict(facts, radar_altitude=9000.0))
    assert controller.tick()["shown"] is False
    link.now = 20.2
    link.set(dict(facts, landed=True))
    assert controller.tick()["shown"] is False
    link.now = 21.0
    assert controller.tick()["shown"] is False


def test_pop_up_sound_follows_the_steadied_panel_and_is_silent_when_it_leaves(cfg):
    s, player, now = sounds(cfg)
    s.update(dict(view(model.OK), shown=False))             # something to show, panel not there yet
    assert player.calls == []
    s.update(dict(view(model.OK), shown=True))
    assert player.calls == [sound.INITIATE]
    now[0] += 60
    s.update(dict(view(model.HIDDEN), shown=True))          # landed; the panel is still on its way out
    s.update(dict(view(model.OK), shown=True))              # bounce
    s.update(dict(view(model.HIDDEN), shown=True))
    s.update(dict(view(model.HIDDEN), shown=False))         # gone
    now[0] += 60
    s.update(dict(view(model.HIDDEN), shown=False))
    assert player.calls == [sound.INITIATE]                 # nothing on the way out


def test_mute_stops_everything_and_unmute_does_not_replay_the_pop_up(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    s.update(view(model.TOO_LATE, -1.0))
    player.calls.clear()
    s.set_muted(True)
    assert player.calls == ["stop " + sound.ALARM_2, "stop abort-female"]
    run_for(s, now, 3.0, view(model.TOO_LATE, -1.0))
    s.update(view(model.HIDDEN))
    now[0] += 60
    s.update(view(model.OK))                                # the panel appears while muted
    assert player.calls == ["stop " + sound.ALARM_2, "stop abort-female"]
    s.set_muted(False)
    s.update(view(model.OK))
    assert sound.INITIATE not in player.calls
    s.update(view(model.CAUTION, 5.0))
    assert player.calls[2:] == ["warning-female", sound.ALARM_1]


def test_starting_muted_and_unmuting_later_does_not_play_the_pop_up(cfg):
    s, player, now = sounds(cfg)
    s.set_muted(True)
    s.update(view(model.HIDDEN))
    s.update(view(model.OK))
    s.set_muted(False)
    s.update(view(model.OK))
    assert player.calls == []


def test_mute_and_volume_are_remembered_in_the_players_settings(cfg):
    from time_til_impact import settings
    assert settings.save({"muted": True}) is None
    with open(paths.settings_file(), "w") as handle:
        handle.write('{"scale": 1.5, "muted": true}')
    assert settings.save({"volume": 0.35, "muted": False}) is None
    values, problems = settings.load()
    assert (values["scale"], values["volume"], values["muted"], problems) == (1.5, 0.35, False, [])
    with open(paths.settings_file(), "w") as handle:
        handle.write("{broken")
    assert "not saved" in settings.save({"volume": 0.9})
    with open(paths.settings_file()) as handle:
        assert handle.read() == "{broken"                    # the player's file is never overwritten blind


def test_old_mute_file_is_taken_over_once_and_removed(cfg):
    assert app.take_old_mute_choice() is None
    old = os.path.join(paths.state_dir(), "ui.json")
    with open(old, "w") as handle:
        handle.write('{"muted": true}')
    assert app.take_old_mute_choice() is True and not os.path.exists(old)
    with open(old, "w") as handle:
        handle.write("{broken")
    assert app.take_old_mute_choice() is False and not os.path.exists(old)


def test_new_volume_is_converted_swapped_in_and_beeps_once(cfg):
    s, player, now = sounds(cfg)
    s.update(view(model.OK))
    now[0] += 30
    before = dict(s.files)
    player.calls.clear()
    s.set_volume(0.25)
    s._worker.join(20)
    assert player.calls == []                                  # nothing changes until the next update
    s.update(view(model.OK))
    assert player.calls[-2:] == ["close", sound.ALARM_1] and player.calls.count(sound.ALARM_1) == 1
    assert s.volume == 0.25 and set(s.files.values()).isdisjoint(before.values())
    assert sorted(os.listdir(paths.cache_dir())) == sorted(os.path.basename(p) for p in s.files.values())
    with wave.open(s.files[sound.ALARM_2]) as quiet, wave.open(before[sound.ALARM_2] if os.path.exists(before[sound.ALARM_2]) else s.files[sound.ALARM_2]) as _:
        frames = struct.unpack("<%dh" % (quiet.getnframes() * quiet.getnchannels()), quiet.readframes(quiet.getnframes()))
    assert 0.20 * 32767 < max(frames) <= 0.25 * 32767          # the recording peaks at 0.89 of full scale
    # dragging on while a conversion runs: the last place wins
    s.set_volume(0.5)
    s.set_volume(0.8)
    for _ in range(4):
        s._worker.join(20)
        s.update(view(model.OK))
    assert all(name.endswith("-80.wav") for name in os.listdir(paths.cache_dir()))


def test_volume_zero_is_mute_and_keeps_the_volume(cfg):
    s, player, now = sounds(cfg)
    s.set_volume(0.0)
    assert s.muted and s.volume == cfg["volume"] and s._worker is None
    s.set_volume(0.4)
    assert not s.muted and s.volume == 0.4
    s.close()
    quiet, _, _ = sounds(dict(cfg, volume=0.0))                # a settings file that says volume 0
    assert quiet.muted and quiet.volume == 0.5 and quiet.enabled


def test_slider_and_drawer(cfg):
    assert overlay.slider_value(0) == 0.0 and overlay.slider_value(overlay.TRACK_FROM) == 0.0
    assert overlay.slider_value(overlay.TRACK_TO) == 1.0 and overlay.slider_value(9999) == 1.0
    assert overlay.slider_value((overlay.TRACK_FROM + overlay.TRACK_TO) / 2) == pytest.approx(0.5)
    assert 2 * overlay.BUTTON_R < overlay.TRACK_FROM < overlay.TRACK_TO < 2 * overlay.BUTTON_R + overlay.DRAWER - overlay.KNOB_R
    d = overlay.Drawer(0.6)
    assert d.pointer("move", 50, 0.0) is None and not d.open           # hovering does nothing
    assert d.pointer("down", 10, 1.0) is None and d.open               # the first click only opens it
    assert d.pointer("up", 10, 1.1) is None and d.volume == 0.6
    assert d.pointer("down", 10, 2.0) == ("mute",) and not d.dragging   # on the loudspeaker: mute
    d.pointer("up", 10, 2.1)
    middle = (overlay.TRACK_FROM + overlay.TRACK_TO) / 2
    assert d.pointer("down", middle, 3.0) == ("volume", pytest.approx(0.5), False) and d.dragging
    assert d.pointer("move", 9999, 3.1) == ("volume", 1.0, False)
    assert d.pointer("move", -50, 3.2) == ("volume", 0.0, False)        # dragged out past the left end
    assert d.pointer("up", overlay.TRACK_FROM + 0.25 * (overlay.TRACK_TO - overlay.TRACK_FROM), 3.3) == ("volume", pytest.approx(0.25), True)
    assert not d.dragging
    d.pointer("down", middle, 4.0)
    assert d.pointer("up", None, 4.1) == ("volume", pytest.approx(0.5), True)   # Windows took the mouse away mid-drag
    # it opens with a spring, stays while touched or hovered, closes by itself, and with the pill
    d = overlay.Drawer(0.6)
    d.pointer("down", 10, 10.0)
    d.step(overlay.OPEN_S / 2, 10.2)
    assert d.motion.moving and d.motion.entering
    d.step(overlay.OPEN_S, 10.6)
    assert d.motion.progress == 1.0
    d.step(0.1, 10.0 + overlay.CLOSE_AFTER_S - 0.1)
    assert d.open
    d.step(0.1, 20.0, hover=True)
    assert d.open
    d.step(0.1, 20.0 + overlay.CLOSE_AFTER_S + 0.1)
    assert not d.open
    d.pointer("down", 10, 30.0)
    d.step(0.1, 30.1, panel_there=False)
    assert not d.open
    d.pointer("down", 10, 40.0)
    d.pointer("down", middle, 40.1)
    d.step(0.1, 99.0)
    assert d.open                                                       # never closes under a drag


def test_pill_box_grows_to_the_right_only():
    x, y, width = overlay.pill_box()
    assert (x, y, width) == (overlay.PAD, overlay.PAD, overlay.WIDTH)
    x2, y2, wide = overlay.pill_box(drawer=1.0)
    assert (x2, y2, wide) == (overlay.PAD, overlay.PAD, overlay.WIDTH + overlay.DRAWER)     # the left edge stays put
    most = max(overlay.spring(i / 100.0, True) for i in range(101))
    assert overlay.pill_box(drawer=most)[2] + 8 < overlay.WIDTH + overlay.DRAWER + overlay.PAD   # the spring stays on the canvas
    assert overlay.pill_box(0.0)[2] == pytest.approx(overlay.HEIGHT)     # it starts as a dot


def test_blur_bands_fill_the_pill_from_inside_without_overlap():
    for x, y, width, height in ((10.0, 5.0, 300.0, 46.0), (0.0, 0.0, 46.0, 46.0), (3.0, 3.0, 824.0, 92.0)):
        bands = overlay.blur_bands(x, y, width, height)
        assert 1 <= len(bands) <= 2 * len(overlay.BAND_EDGES) - 1
        radius = height / 2.0
        for bx, by, bw, bh in bands:
            assert bw > 0 and bh > 0
            for px, py in ((bx, by), (bx + bw, by), (bx, by + bh), (bx + bw, by + bh)):     # every corner inside the pill
                cx = min(max(px, x + radius), x + width - radius)
                assert math.hypot(px - cx, py - (y + radius)) <= radius + 1e-6
        for i, a in enumerate(bands):
            for b in bands[i + 1:]:
                assert a[1] + a[3] <= b[1] + 1e-6 or b[1] + b[3] <= a[1] + 1e-6           # stacked, never overlapping
        area = sum(bw * bh for _, _, bw, bh in bands)
        pill = (width - height) * height + math.pi * radius * radius
        assert area > 0.86 * pill


def test_bar_and_readouts(cfg):
    view = {"level": model.OK, "brake_in": None, "height": None, "descent": None}
    assert overlay.bar_share(view, cfg) == 0 and overlay.readouts(view) == ("ALT ----- M", "V/S ---- M/S")
    assert overlay.bar_share(dict(view, brake_in=2 * cfg["caution_s"] + 5), cfg) == 0
    assert overlay.bar_share(dict(view, brake_in=cfg["caution_s"]), cfg) == 0.5
    assert overlay.bar_share(dict(view, brake_in=0.0), cfg) == 1.0
    assert overlay.bar_share(dict(view, level=model.TOO_LATE, brake_in=-3.0), cfg) == 1.0
    texts = [overlay.readouts(dict(view, height=h, descent=d)) for h, d in ((7.2, 3.0), (1240.0, 85.4), (250000.0, 1200.0))]
    assert texts[1] == ("ALT  1240 M", "V/S   85 M/S")
    assert len({len(a) for a, b in texts}) == 1 and len({len(b) for a, b in texts}) == 1   # same width always


def test_pill_motion_and_pose():
    motion = overlay.Motion()
    assert motion.step(False, 1.0) == 0.0 and not motion.moving
    assert 0.0 < motion.step(True, overlay.IN_S / 2) < 1.0 and motion.moving and motion.entering
    assert motion.step(True, overlay.IN_S) == 1.0 and not motion.moving
    assert 0.0 < motion.step(False, overlay.OUT_S / 2) < 1.0 and not motion.entering
    assert motion.step(False, overlay.OUT_S) == 0.0
    for entering in (True, False):
        grow, lift, shell, content = overlay.pose(0.0, entering)
        assert (round(grow, 6), shell, content) == (0.0, 0.0, 0.0)
        assert tuple(round(v, 6) for v in overlay.pose(1.0, entering)) == (1.0, 0.0, 1.0, 1.0)
    grows = [overlay.pose(i / 200.0, True)[0] for i in range(201)]
    assert 1.02 < max(grows) < 1.08                                   # a small spring past full width ...
    widest = overlay.HEIGHT + (overlay.WIDTH - overlay.HEIGHT) * max(grows)
    assert (widest - overlay.WIDTH) / 2 + 6 < overlay.PAD             # ... that stays inside the window with its glow
    leaving = [overlay.pose(i / 200.0, False)[0] for i in range(201)]
    assert leaving == sorted(leaving) and max(leaving) == 1.0         # no spring on the way out
    assert overlay.pose(0.5, True)[3] == 0.0                          # the content comes last


def test_pill_layout_fits(cfg):
    assert overlay.WIDTH * overlay.HEIGHT < 340 * 172 / 4             # under a quarter of the old panel
    clock_right = overlay.CLOCK_LEFT + 4 * overlay.DIGIT + overlay.COLON
    assert overlay.CLOCK_LEFT >= 12 and clock_right < overlay.DIVIDER_X < overlay.TEXT_LEFT
    assert overlay.TEXT_RIGHT < overlay.BUTTON_X - overlay.BUTTON_R - 3
    assert overlay.BUTTON_X + overlay.BUTTON_R < overlay.WIDTH - 4 and overlay.BUTTON_R < overlay.HEIGHT / 2 - 4
    assert overlay.pulse(model.OK, 0.3) == 0.0 and overlay.pulse(model.WARNING, 0.3, recovering=True) == 0.0
    assert overlay.pulse(model.TOO_LATE, 0.0) == 0.0 and overlay.pulse(model.TOO_LATE, 0.125) == pytest.approx(1.0)


def painted(canvas):
    """-> set of (x, y) on a coarse grid where something is drawn."""
    return {(x, y) for x in range(0, canvas.width, 2) for y in range(0, canvas.height, 2) if canvas.pixel(x, y)[3] > 8}


def test_pill_is_drawn_with_see_through_corners_and_the_same_outline_in_every_state(cfg):
    from time_til_impact import win
    k = 1.0
    canvas = win.Canvas(round(overlay.WIDTH + overlay.DRAWER + 2 * overlay.PAD), round(overlay.HEIGHT + 2 * overlay.PAD),
                        overlay.FONTS)
    canvas.grain(round(overlay.WIDTH + overlay.DRAWER + 4), round(overlay.HEIGHT))
    try:
        base = {"brake_in": None, "height": 1240.0, "descent": 85.4, "recovering": False}
        states = [dict(base, level=model.IDLE, clock="--:--", line=""), dict(base, level=model.OK, clock="00:42", line=""),
                  dict(base, level=model.CAUTION, clock="00:11", line="BRAKE IN 7 S", brake_in=7.0),
                  dict(base, level=model.WARNING, clock="00:06", line="BRAKE NOW", brake_in=1.0),
                  dict(base, level=model.TOO_LATE, clock="00:03", line="MAYDAY MAYDAY", brake_in=-1.0)]
        outlines = []
        for state in states:
            overlay.draw(canvas, k, state, cfg, now=0.0)
            assert canvas.pixel(1, 1)[3] == 0 and canvas.pixel(canvas.width - 2, canvas.height - 2)[3] == 0
            middle = canvas.pixel(overlay.PAD + overlay.WIDTH / 2, overlay.PAD + overlay.HEIGHT / 2 + 8)
            assert 150 < middle[3] < 255                               # glass: dark, not solid
            row = overlay.PAD + overlay.HEIGHT / 2
            solid = [x for x in range(canvas.width) if canvas.pixel(x, row)[3] > 120]
            outlines.append((solid[0], solid[-1]))
        assert all(abs(a - outlines[0][0]) <= 1 and abs(b - outlines[0][1]) <= 1 for a, b in outlines)   # nothing shifts
        assert abs(outlines[0][0] - overlay.PAD) <= 1 and abs(outlines[0][1] - (overlay.PAD + overlay.WIDTH - 1)) <= 1
        # the mute button changes when muted, and only there
        overlay.draw(canvas, k, states[1], cfg)
        before = {(x, y): canvas.pixel(x, y) for x in range(0, canvas.width, 2) for y in range(0, canvas.height, 2)}
        overlay.draw(canvas, k, states[1], cfg, muted=True)
        changed = [point for point, value in before.items() if canvas.pixel(*point) != value]
        assert changed and all(abs(x - (overlay.PAD + overlay.BUTTON_X)) <= overlay.BUTTON_R + 1 for x, y in changed)
        # the open drawer adds to the right and leaves everything left of the sound control as it was
        overlay.draw(canvas, k, states[1], cfg)
        before = {(x, y): canvas.pixel(x, y) for x in range(0, canvas.width, 2) for y in range(0, canvas.height, 2)}
        overlay.draw(canvas, k, states[1], cfg, drawer=1.0, volume=0.5)
        changed = [point for point, value in before.items() if canvas.pixel(*point) != value]
        keep = overlay.PAD + overlay.TEXT_RIGHT + 4
        assert changed and min(x for x, y in changed) > keep
        row = overlay.PAD + overlay.HEIGHT / 2
        assert canvas.pixel(overlay.PAD + overlay.WIDTH + overlay.DRAWER - 12, row)[3] > 120
        knob_x = overlay.PAD + overlay.BUTTON_X - overlay.BUTTON_R + (overlay.TRACK_FROM + overlay.TRACK_TO) / 2
        assert min(canvas.pixel(knob_x, row)[:3]) > 180                      # the white knob, at the half-way mark
        # frosted (the screen behind is blurred): the same shape, clearer glass
        overlay.draw(canvas, k, states[1], cfg, frosted=False)
        dark = canvas.pixel(overlay.PAD + overlay.WIDTH / 2, overlay.PAD + overlay.HEIGHT / 2 + 8)[3]
        overlay.draw(canvas, k, states[1], cfg, frosted=True)
        assert 60 < canvas.pixel(overlay.PAD + overlay.WIDTH / 2, overlay.PAD + overlay.HEIGHT / 2 + 8)[3] < dark - 40
        # appearing: nothing at 0, a short pill without content half-way, never outside the canvas
        overlay.draw(canvas, k, states[1], cfg, progress=0.0)
        assert painted(canvas) == set()
        overlay.draw(canvas, k, states[1], cfg, progress=0.12)
        early = painted(canvas)
        overlay.draw(canvas, k, states[1], cfg, progress=1.0)
        assert early and max(x for x, y in early) - min(x for x, y in early) < overlay.WIDTH * 0.9
        for progress in (0.3, 0.5, 0.64, 0.8):
            overlay.draw(canvas, k, states[4], cfg, progress=progress, now=0.125, drawer=overlay.spring(progress, True))
            edge = [canvas.pixel(x, y)[3] for x in (0, canvas.width - 1) for y in range(canvas.height)]
            assert max(edge) == 0
    finally:
        canvas.close()


def test_hotkey_text_is_understood_or_refused():
    from time_til_impact import win
    assert win.parse_hotkey("ctrl+alt+m") == (0x3, ord("M"))
    assert win.parse_hotkey(" Ctrl + Shift + F9 ") == (0x6, 0x78)
    for bad in ("", None, "m", "shift+m", "ctrl+", "ctrl+alt+", "ctrl+banana", "hyper+m", "ctrl+alt+mm"):
        assert win.parse_hotkey(bad) is None, bad
