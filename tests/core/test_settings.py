import json

from time_til_impact import paths, settings


def write(text):
    with open(paths.settings_file(), "w", encoding="utf-8") as handle:
        handle.write(text)


def test_no_player_file_gives_the_defaults():
    values, problems = settings.load()
    assert values == settings.defaults() and problems == []
    assert set(values) == set(settings.RULES)


def test_player_values_override():
    write(json.dumps({"scale": 2, "sound": False, "top_offset_px": 120}))
    values, problems = settings.load()
    assert (values["scale"], values["sound"], values["top_offset_px"], problems) == (2.0, False, 120, [])


def test_bad_values_are_reported_and_the_default_kept():
    write(json.dumps({"scale": 99, "sound": "yes", "volume": True, "top_offset_px": 1.5, "nonsense": 1}))
    values, problems = settings.load()
    base = settings.defaults()
    assert all(values[k] == base[k] for k in ("scale", "sound", "volume", "top_offset_px"))
    assert len(problems) == 5


def test_a_broken_file_never_stops_the_mod():
    for text in ("{not json", "[1, 2]", ""):
        write(text)
        values, problems = settings.load()
        assert values == settings.defaults() and len(problems) == 1


def test_warning_must_be_below_caution():
    write(json.dumps({"warning_s": 10, "caution_s": 5}))
    values, problems = settings.load()
    assert values["warning_s"] < values["caution_s"] and problems
