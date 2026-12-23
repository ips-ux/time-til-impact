import pytest

from time_til_impact import model

THRUST = 2.0 * model.G0


def stop_distance(cfg, descent=100.0, gravity_g=1.0):
    """Height of the braking point: stopping distance plus the distance fallen while reacting."""
    net = max(THRUST * cfg["safety_factor"] - model.G0 * gravity_g, model.MIN_NET_BRAKE)
    return descent * descent / (2 * net) + descent * cfg["reaction_s"]


def test_clock_format():
    assert model.format_clock(None) == "--:--"
    assert model.format_clock(0.9) == "00:00"
    assert model.format_clock(75.9) == "01:15"
    assert model.format_clock(1e9) == "99:59"


def test_timer_is_height_over_descent_rate(cfg, facts):
    view = model.assess(facts, 1, THRUST, cfg)
    assert (view["level"], view["clock"], round(view["seconds"])) == (model.OK, "00:30", 30)


@pytest.mark.parametrize("change", [{"landed": True}, {"in_vehicle": False}, {"in_game": False},
                                    {"altitude": None}, {"radar_altitude": None}, {"vertical_speed": None}])
def test_hidden_when_there_is_nothing_to_time(cfg, facts, change):
    assert model.assess(dict(facts, **change), 1, THRUST, cfg)["level"] == model.HIDDEN
    assert model.assess(None, 1, THRUST, cfg)["level"] == model.HIDDEN


def test_not_descending_shows_dashes_or_hides(cfg, facts):
    climbing = dict(facts, vertical_speed=40.0)
    assert model.assess(climbing, 1, THRUST, cfg)["level"] == model.IDLE
    assert model.assess(climbing, 1, THRUST, dict(cfg, show_when_not_descending=False))["level"] == model.HIDDEN


def test_levels_follow_the_braking_point(cfg, facts):
    stop = stop_distance(cfg)

    def level(seconds_before_braking_point):
        height = stop + 100.0 * seconds_before_braking_point
        return model.assess(dict(facts, radar_altitude=height), 1, THRUST, cfg)["level"]
    assert level(cfg["caution_s"] + 1) == model.OK
    assert level(cfg["caution_s"] - 0.5) == model.CAUTION
    assert level(cfg["warning_s"] - 0.5) == model.WARNING
    assert level(-0.5) == model.TOO_LATE


def test_caution_line_counts_down(cfg, facts):
    view = model.assess(dict(facts, radar_altitude=stop_distance(cfg) + 550.0), 1, THRUST, cfg)
    assert view["line"] == "BRAKE IN 5 s" and view["brake_in"] == pytest.approx(5.5)


def test_mayday_wording_and_reaction_time(cfg, facts):
    view = model.assess(dict(facts, radar_altitude=stop_distance(cfg) - 20.0), 1, THRUST, cfg)
    assert (view["level"], view["line"]) == (model.TOO_LATE, "MAYDAY MAYDAY")
    # the same height is still a warning for a pilot who needs no time to react
    instant = model.assess(dict(facts, radar_altitude=stop_distance(cfg) - 20.0), 1, THRUST, dict(cfg, reaction_s=0.0))
    assert instant["level"] == model.WARNING


def test_view_carries_height_and_descent(cfg, facts):
    view = model.assess(dict(facts, radar_altitude=812.4, vertical_speed=-33.0), 1, THRUST, cfg)
    assert (view["height"], view["descent"]) == (812.4, 33.0)
    assert model.assess(dict(facts, landed=True), 1, THRUST, cfg)["height"] is None


def test_ship_stats_lookup():
    stats = model.ShipStats({"orig_300i": {"name": "Origin 300i", "retro": 4.41},
                             "aegs_gladius": {"name": "Aegis Gladius", "retro": 0.4},
                             "rsi_x": {"name": "RSI Twin", "retro": 3.0}, "rsi_x_gs": {"name": "RSI Twin", "retro": 2.6},
                             "bad1": {"name": "Bad", "retro": "fast"}, "bad2": {"name": "Bad2", "retro": True},
                             "bad3": {"name": "Bad3", "retro": 400}, "bad4": 7})
    assert stats.retro_g("ORIG_300i", None, 2.0) == 4.41            # the game's capitals do not matter
    assert stats.retro_g("something_else", "Origin 300i", 2.0) == 4.41   # found by display name
    assert stats.retro_g("AEGS_Gladius", "Aegis Gladius", 2.0) is None   # a figure too low to be true is not used
    assert stats.retro_g(None, "RSI Twin", 2.0) == 2.6              # one name, two entries: the weaker
    assert stats.retro_g("nope", "Nope", 2.0) is None and stats.retro_g(None, None, 2.0) is None
    assert all(stats.retro_g(k, None, 0.0) is None for k in ("bad1", "bad2", "bad3", "bad4"))
    assert model.ShipStats(None).retro_g("orig_300i", None, 2.0) is None


def test_slow_descent_never_alarms(cfg, facts):
    # a normal landing: 10 m/s, 5 m up. Timer yes, alarm no.
    view = model.assess(dict(facts, vertical_speed=-10.0, speed=10.0, radar_altitude=5.0), 1, THRUST, cfg)
    assert view["level"] == model.OK and view["line"] == ""


def test_heavier_gravity_warns_earlier(cfg, facts):
    height = stop_distance(cfg) + 100.0 * (cfg["caution_s"] + 2)
    light = model.assess(dict(facts, radar_altitude=height, gravity_g=0.2), 1, THRUST, cfg)
    heavy = model.assess(dict(facts, radar_altitude=height, gravity_g=1.5), 1, THRUST, cfg)
    assert light["level"] == model.OK and heavy["level"] in (model.CAUTION, model.WARNING, model.TOO_LATE)


def test_opposite_sign_convention(cfg, facts):
    # with sign -1 a positive vertical speed means going down
    assert model.assess(dict(facts, vertical_speed=100.0), -1, THRUST, cfg)["clock"] == "00:30"
    assert model.assess(facts, -1, THRUST, cfg)["level"] == model.IDLE


def test_sign_check_keeps_plus_one_for_the_usual_convention():
    check = model.SignCheck()
    for i in range(100):
        check.feed(i * 0.05, 5000.0 - 50.0 * i * 0.05, -50.0)
    assert check.sign == 1


def test_sign_check_flips_on_clear_evidence_and_back():
    check = model.SignCheck()
    for i in range(100):          # altitude falls while the game reports +50
        check.feed(i * 0.05, 5000.0 - 50.0 * i * 0.05, 50.0)
    assert check.sign == -1
    for i in range(100, 300):
        check.feed(i * 0.05, 4000.0 - 50.0 * i * 0.05, -50.0)
    assert check.sign == 1


def test_sign_check_ignores_hover_and_gaps():
    check = model.SignCheck()
    for i in range(200):
        check.feed(i * 0.05, 5000.0 + (0.01 if i % 2 else 0.0), 0.5)
    check.feed(100.0, 1000.0, 50.0)     # a jump after a long gap is not evidence
    assert check.sign == 1


def feed_braking(learner, slow_by, vertical_share=1.0, ship="A", gravity_g=1.0, start=0.0):
    speed = 150.0
    for i in range(40):
        when = start + i * 0.05
        f = {"ship_class": ship, "speed": speed, "vertical_speed": -speed * vertical_share, "altitude": 3000.0,
             "landed": False, "gravity_g": gravity_g}
        learner.feed(when, f, 1)
        speed -= slow_by * 0.05


def test_learner_measures_a_vertical_braking():
    learner = model.BrakeLearner()
    feed_braking(learner, slow_by=30.0)
    assert learner.known["A"] == pytest.approx(30.0 + model.G0, rel=0.03)
    assert learner.changed


def test_learner_ignores_a_pull_up():
    # direction changes, speed does not: vertical speed collapses but nothing was braked
    learner = model.BrakeLearner()
    for i in range(40):
        share = max(0.0, 1.0 - i * 0.05)
        learner.feed(i * 0.05, {"ship_class": "A", "speed": 150.0, "vertical_speed": -150.0 * share,
                                "altitude": 3000.0, "landed": False, "gravity_g": 1.0}, 1)
    assert learner.known == {}


def test_learner_ignores_level_flight_and_glitches():
    learner = model.BrakeLearner()
    feed_braking(learner, slow_by=30.0, vertical_share=0.3)
    assert learner.known == {}


def test_learner_ignores_an_impossible_braking():
    # 2000 m/s to 250 m/s in under a second (leaving quantum, a teleport): not a braking
    learner = model.BrakeLearner()
    speed = 2000.0
    for i in range(15):
        learner.feed(i * 0.05, {"ship_class": "A", "speed": speed, "vertical_speed": -speed, "altitude": 9000.0,
                                "landed": False, "gravity_g": 1.0}, 1)
        speed -= 2500.0 * 0.05
    assert learner.known == {}


def test_learner_keeps_ships_apart_and_only_goes_up():
    learner = model.BrakeLearner({"A": 60.0})
    feed_braking(learner, slow_by=20.0, ship="A")
    feed_braking(learner, slow_by=20.0, ship="B", start=10.0)
    assert learner.known["A"] == 60.0
    assert learner.known["B"] == pytest.approx(20.0 + model.G0, rel=0.03)


def test_assumed_thrust_is_a_floor():
    learner = model.BrakeLearner({"weak": 5.0, "strong": 80.0})
    assert learner.thrust_for("weak", 19.6) == 19.6
    assert learner.thrust_for("strong", 19.6) == 80.0
    assert learner.thrust_for(None, 19.6) == 19.6
