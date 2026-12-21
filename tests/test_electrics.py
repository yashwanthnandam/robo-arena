"""Rules version 2: electronics that behave like real parts."""
import json
import math
from pathlib import Path

import pytest

from arena.combat import play_round
from arena.electrics import SPEC, Electrics, Motor, open_volts, start_charge

ROBOTS = Path(__file__).parent.parent / "combat_robots"
load = lambda n: json.loads((ROBOTS / f"{n}.json").read_text())


def test_battery_volts_follow_charge():
    assert open_volts(1.0) == pytest.approx(8.4)
    assert open_volts(0.0) == pytest.approx(6.6)
    assert open_volts(0.6) < open_volts(0.8) < open_volts(1.0)


def test_both_robots_start_with_the_same_charge():
    lo, hi = SPEC["battery"]["charge_at_start"]
    c = start_charge(1234)
    assert lo <= c <= hi and c == start_charge(1234)
    e = [Electrics(load(n), None, 1234, i, 20) for i, n in enumerate(("rhino", "toad"))]
    assert e[0].charge == e[1].charge


def test_motor_matches_version_1_at_rated_volts():
    """At the rated volts and no current limit, the motor gives exactly the torque the version 1 actuator gives."""
    m = Motor(0.06, 625)
    v = SPEC["motors"]["rated_volts"]
    for duty, speed in ((1.0, 0.0), (0.5, 20.0), (-1.0, -10.0)):
        assert m.drive(duty, v, speed) == pytest.approx(duty)


def test_driver_limits_current():
    limit = SPEC["driver"]["amps_per_motor"]
    m = Motor(0.045, 1000, amps_limit=limit)   # the fast motor: its reverse current goes past the limit
    m.drive(1.0, 8.4, 0.0)   # a hard push from a standstill stays under the limit with these motors
    assert abs(m.amps) < limit
    w0 = 1000 * math.tau / 60
    c = m.drive(-1.0, 8.4, w0)   # full reverse while driving forward at full speed: the current would be about double
    assert abs(m.amps) == pytest.approx(limit)
    free = Motor(0.045, 1000).drive(-1.0, 8.4, w0)
    assert free < c   # the limit takes away braking force


def test_hot_motor_is_weaker():
    m = Motor(0.06, 625)
    cold = m.drive(1.0, 7.4, 0.0)
    m.temp = 85
    assert m.drive(1.0, 7.4, 0.0) < cold


def test_sensors_read_late():
    r = load("rhino")
    e = Electrics(r, None, 1, 0, 20)
    names = [(s["name"], s["part"]) for s in r["sensors"]]
    dist = next(n for n, k in names if k == "distance")
    for t in range(0, 200, 20):   # the true distance grows by 10 mm a tick
        seen = {}
        for n, k in names:
            seen |= {f"{n}.mm": 100.0 + t / 2, f"{n}.sees": 1, f"{n}.ago_ms": 0} if k == "distance" else {f"{n}.white": 0, f"{n}.ago_ms": 99999}
        out = e.sense(t, seen)
    late = SPEC["sensors"]["distance"]["delay_ms"]
    expect = 100.0 + (180 - math.ceil(late / 20) * 20) / 2
    if out[f"{dist}.sees"]:   # unless this one dropped out
        assert out[f"{dist}.mm"] == pytest.approx(expect, rel=0.15)
        assert out[f"{dist}.ago_ms"] >= late


def test_version_2_rounds_repeat_and_report_electrics():
    a, b = load("rhino"), load("buzz")
    r1, r2 = play_round([a, b], "front", 77, rules=2), play_round([a, b], "front", 77, rules=2)
    assert (r1["winner"], r1["reason"], r1["ms"], r1["electrics"]) == (r2["winner"], r2["reason"], r2["ms"], r2["electrics"])
    assert r1["rules"] == 2
    for log in r1["electrics"]:
        assert 5.0 < log["lowest_volts"] < 8.5
        assert log["hottest_c"] >= SPEC["motors"]["heat"]["room_c"]


def test_version_1_is_unchanged_by_version_2():
    a, b = load("toad"), load("thor")
    r = play_round([a, b], "side", 5)
    assert "electrics" not in r and "rules" not in r


def test_unknown_rules_version_is_refused():
    with pytest.raises(ValueError):
        play_round([load("toad"), load("thor")], "front", 1, rules=3)
