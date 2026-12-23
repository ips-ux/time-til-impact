"""A stand-in for the game's Telemetry service, for tests and `--demo`. Never listens on the
game's port.

    python -m time_til_impact_telemetry.mock --port 0 --scenario dive

Prints `MOCK READY <port>` once listening. `MockGame.flight` is a plain dict the test changes
while the stream runs; a scenario is a function(seconds since start) -> that dict.
"""
import argparse
import sys
import threading
import time
from concurrent import futures

from . import add_stub_path

add_stub_path()

import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2  # noqa: E402

GAME_PORT = 2942


def scenario_dive(t):
    """A 300i 3 km up: hovers 2 s, speeds up to 100 m/s, dives, brakes hard at 20 m/s2 from 420 m
    (late, but in time), stops at 170 m, holds 5 s, repeats."""
    cruise = (2750.0 - 420.0) / 100.0
    brake = 100.0 / 20.0
    t = t % (2 + 5 + cruise + brake + 5)
    if t < 2:
        h, v = 3000.0, 0.0
    elif t < 7:
        u = t - 2
        h, v = 3000.0 - 10.0 * u * u, 20.0 * u
    elif t < 7 + cruise:
        h, v = 2750.0 - 100.0 * (t - 7), 100.0
    elif t < 7 + cruise + brake:
        u = t - 7 - cruise
        h, v = 420.0 - (100.0 * u - 10.0 * u * u), 100.0 - 20.0 * u
    else:
        h, v = 170.0, 0.0
    return {"radar_altitude": h, "vertical_speed": -v, "speed": v}


def scenario_crash(t):
    """Falls from 2 km at 120 m/s and never brakes; restarts after the ground."""
    t = t % 22.0
    h = max(0.0, 2000.0 - 120.0 * t)
    return {"radar_altitude": h, "vertical_speed": -120.0 if h > 0 else 0.0, "speed": 120.0 if h > 0 else 0.0,
            "landed": h <= 0}


SCENARIOS = {"dive": scenario_dive, "crash": scenario_crash}


class MockGame(api_pb2_grpc.GameTelemetryServiceServicer):
    def __init__(self, passphrase="test", scenario=None, lockout=False):
        self.passphrase = passphrase
        self.scenario = scenario
        self.lockout = lockout
        self.calls = 0
        self.trigger_calls = 0
        # near_planet False = the game leaves `altitude` unset; in_vehicle False = on foot
        self.flight = {"in_vehicle": True, "near_planet": True, "landed": False, "class_name": "ORIG_300i",
                       "name": "Origin 300i", "radar_altitude": 1000.0, "vertical_speed": 0.0, "speed": 0.0,
                       "terrain_height": 500.0, "gravity_g": 1.0}
        self._lock = threading.Lock()

    def _check(self, context):
        with self._lock:
            self.calls += 1
        if self.lockout:
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "too many attempts")
        if dict(context.invocation_metadata()).get("authorization") != "Bearer " + self.passphrase:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "wrong passphrase")

    def TelemetryStream(self, request, context):
        self._check(context)
        sequence, started = 0, time.monotonic()
        while context.is_active():
            f = dict(self.flight)
            if self.scenario:
                f.update(self.scenario(time.monotonic() - started))
            frame = api_pb2.TelemetryStreamResponse()
            sequence += 1
            frame.header.sequence = sequence
            frame.game.state = types_pb2.GAME_STATE_IN_GAME
            frame.actor.vitals.gravity = f["gravity_g"]
            if f["in_vehicle"]:
                frame.actor.state.locomotion = types_pb2.ACTOR_LOCOMOTION_STATE_SEATED
                ship = frame.vehicle.state
                ship.name, ship.class_name = f["name"], f["class_name"]
                ship.type = types_pb2.VEHICLE_TYPE_SPACESHIP
                ship.flight.state.is_landed = bool(f["landed"])
                inst = ship.flight.instruments
                inst.speed = f["speed"]
                inst.radar_altitude = f["radar_altitude"]
                inst.vertical_speed_indicator = f["vertical_speed"]
                if f["near_planet"]:
                    inst.altitude = f["radar_altitude"] + f["terrain_height"]
            else:
                frame.actor.state.locomotion = types_pb2.ACTOR_LOCOMOTION_STATE_ON_FOOT
            yield frame
            time.sleep(0.05)

    def ListTriggerableActions(self, request, context):
        self._check(context)
        return api_pb2.ListTriggerableActionsResponse()

    def TriggerGameAction(self, request, context):
        self._check(context)
        with self._lock:
            self.trigger_calls += 1     # the tests assert this stays 0: the mod is read-only
        return api_pb2.TriggerGameActionResponse(status=api_pb2.TRIGGER_GAME_ACTION_STATUS_FILTERED)


def serve(port=0, **options):
    """Starts the mock; returns (server, game, port). Port 0 picks a free port."""
    if int(port) == GAME_PORT:
        raise ValueError("the mock never listens on the game's port %d" % GAME_PORT)
    game = MockGame(**options)
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=8))
    api_pb2_grpc.add_GameTelemetryServiceServicer_to_server(game, server)
    bound = server.add_insecure_port("127.0.0.1:%d" % int(port))
    server.start()
    return server, game, bound


def main(argv=None):
    parser = argparse.ArgumentParser(description="stand-in game Telemetry service")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--passphrase", default="test")
    parser.add_argument("--scenario", default="dive", choices=sorted(SCENARIOS))
    parser.add_argument("--seconds", type=float, default=60)
    args = parser.parse_args(argv)
    server, _, port = serve(args.port, passphrase=args.passphrase, scenario=SCENARIOS[args.scenario])
    print("MOCK READY %d" % port, flush=True)
    time.sleep(args.seconds)
    server.stop(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
