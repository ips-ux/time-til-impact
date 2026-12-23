import time

import pytest

from time_til_impact_telemetry import client, mock


def wait_for(test, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.02)
    return test()


@pytest.fixture
def game():
    server, game, port = mock.serve(0)
    game.port = port
    yield game
    server.stop(0)


def link_to(game, **options):
    options.setdefault("passphrase", "test")
    return client.Link(address="127.0.0.1:%d" % game.port, **options).start()


def test_facts_from_a_ship_at_a_planet(game):
    game.flight.update(radar_altitude=812.0, vertical_speed=-33.0, speed=41.0, gravity_g=0.31)
    link = link_to(game)
    try:
        facts = wait_for(lambda: link.facts()[0])
        assert facts["in_game"] and facts["in_vehicle"] and facts["landed"] is False
        assert facts["ship_class"] == "ORIG_300i" and facts["ship_name"] == "Origin 300i"
        assert (facts["radar_altitude"], facts["vertical_speed"], facts["speed"]) == (812.0, -33.0, 41.0)
        assert facts["altitude"] == pytest.approx(1312.0)
        assert facts["gravity_g"] == pytest.approx(0.31)
        assert link.status == "connected"
    finally:
        link.stop()


def test_away_from_a_planet_altitude_is_none(game):
    game.flight["near_planet"] = False
    link = link_to(game)
    try:
        assert wait_for(lambda: link.facts()[0])["altitude"] is None
    finally:
        link.stop()


def test_on_foot_has_no_vehicle_facts(game):
    game.flight["in_vehicle"] = False
    link = link_to(game)
    try:
        facts = wait_for(lambda: link.facts()[0])
        assert facts["in_vehicle"] is False and facts["radar_altitude"] is None
    finally:
        link.stop()


def test_the_mod_never_triggers_an_action(game):
    link = link_to(game)
    try:
        wait_for(lambda: link.facts()[0])
        time.sleep(0.3)
    finally:
        link.stop()
    assert game.trigger_calls == 0
    assert not hasattr(link, "trigger")


def test_wrong_passphrase_is_tried_once_then_left_alone(game, monkeypatch):
    monkeypatch.setitem(client.BACKOFF_S, "wrong_passphrase", 0.1)   # the wait alone must not be the guard
    statuses = []
    link = link_to(game, passphrase="nope", on_status=lambda code, text: statuses.append((code, text)))
    try:
        wait_for(lambda: link.status == "wrong_passphrase")
        calls = game.calls
        time.sleep(1.0)
        assert game.calls == calls == 1
        assert link.facts() == (None, 0.0)
        assert "nope" not in repr(statuses)
    finally:
        link.stop()


def test_no_passphrase_means_no_call(game, tmp_path):
    link = link_to(game, passphrase=None, channel_dir=str(tmp_path))
    try:
        wait_for(lambda: link.status == "no_passphrase")
        time.sleep(0.3)
        assert game.calls == 0
    finally:
        link.stop()


def test_passphrase_is_read_from_the_game_profile(game, tmp_path):
    profile = tmp_path / "user" / "client" / "0" / "Profiles" / "default"
    profile.mkdir(parents=True)
    (profile / "attributes.xml").write_text(
        '<Attributes><Attr name="server.game.telemetry.passphrase" value="test"/></Attributes>', encoding="utf8")
    link = link_to(game, passphrase=None, channel_dir=str(tmp_path))
    try:
        assert wait_for(lambda: link.facts()[0])
        assert link.passphrase_source == "attributes.xml"
    finally:
        link.stop()


def test_a_changed_passphrase_file_is_tried_again(game, tmp_path, monkeypatch):
    monkeypatch.setitem(client.BACKOFF_S, "wrong_passphrase", 0.1)
    profile = tmp_path / "user" / "client" / "0" / "Profiles" / "default"
    profile.mkdir(parents=True)
    attributes = profile / "attributes.xml"
    attributes.write_text('<Attr name="server.game.telemetry.passphrase" value="old"/>', encoding="utf8")
    link = link_to(game, passphrase=None, channel_dir=str(tmp_path))
    try:
        wait_for(lambda: link.status == "wrong_passphrase")
        time.sleep(0.5)
        assert game.calls == 1
        attributes.write_text('<Attr name="server.game.telemetry.passphrase" value="test"/><!-- new -->', encoding="utf8")
        assert wait_for(lambda: link.facts()[0])
    finally:
        link.stop()


def test_lockout_status(game):
    game.lockout = True
    link = link_to(game)
    try:
        assert wait_for(lambda: link.status == "locked_out")
    finally:
        link.stop()


def test_stale_frames_are_not_facts(game):
    link = link_to(game)
    wait_for(lambda: link.facts()[0])
    link.stop()
    time.sleep(1.2)
    assert link.facts() == (None, 0.0)


def test_the_real_game_port_is_refused_in_tests():
    with pytest.raises(RuntimeError):
        client.Link(address="127.0.0.1:2942")
    with pytest.raises(ValueError):
        mock.serve(2942)


def test_scenarios_are_continuous():
    for name, scenario in mock.SCENARIOS.items():
        previous = scenario(0.0)
        for i in range(1, 600):
            now = scenario(i * 0.05)
            if now["radar_altitude"] < previous["radar_altitude"] + 500:   # not the restart
                assert abs(now["radar_altitude"] - previous["radar_altitude"]) < 10.0, (name, i)
            previous = now
