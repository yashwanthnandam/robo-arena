import copy
import json
import math
from pathlib import Path

import pytest

from arena import PARTS, RULES, api, match, model, view
from arena.brain import Brain
from arena.spec import check

ROBOTS = {p.stem: json.loads(p.read_text()) for p in sorted((Path(__file__).parent.parent / "robots").glob("*.json"))}


def changed(robot, /, **edits):
    r = copy.deepcopy(ROBOTS[robot])
    r.update(edits)
    return r


def codes(r):
    return {e["code"] for e in check(r)["errors"]}


@pytest.mark.parametrize("name", ROBOTS)
def test_starter_robots_are_legal(name):
    assert check(ROBOTS[name])["errors"] == []


def test_rules_are_enforced():
    t = ROBOTS["truck"]
    assert codes(changed("truck", front={"part": "wedge", "height": 12, "angle": 60})) >= {"over_budget", "too_long"}
    assert "too_wide" in codes(changed("truck", chassis={**t["chassis"], "width": 90}))
    heavy = [{"part": "steel", "x": x, "y": y} for x in (-36, 36) for y in (-24, 0, 24)]
    assert "too_heavy" in codes(changed("wasp", chassis={"length": 96, "width": 70, "height": 60}, battery={"part": "small", "x": 0, "y": 0}, ballast=heavy))
    assert "overlap" in codes(changed("truck", ballast=[{"part": "steel", "x": 0, "y": 0}]))
    assert "out_of_range" in codes(changed("truck", ballast=[{"part": "steel", "x": 60, "y": 0}]))
    assert "unknown_part" in codes(changed("truck", motors="rocket"))
    assert "unknown_field" in codes(changed("truck", cheat=1))


@pytest.mark.parametrize("junk", [None, 5, "x", [], {}, {"schema": 1}, changed("truck", chassis=None), changed("truck", wheels=[]), changed("truck", sensors=[None, 3]),
                                  changed("truck", sensors="x" * 50), changed("truck", motors={}), changed("truck", battery={"part": [], "x": 0, "y": 0}), changed("truck", front=[]),
                                  changed("truck", front={"part": {}, "height": 1}), changed("truck", name="a\nb"), changed("truck", name=""), changed("truck", color="red"),
                                  changed("truck", brain={"rules": [{}], "otherwise": None}), changed("truck", brain={"rules": [None], "otherwise": {"name": "x", "do": []}}),
                                  changed("truck", chassis={"length": float("nan"), "width": True, "height": "9"}), changed("truck", ballast=[{"part": "steel", "x": math.inf, "y": 0}] * 99)])
def test_broken_files_get_errors_not_crashes(junk):
    r = check(junk)
    assert not r["ok"] and all(set(e) == {"code", "field", "message"} for e in r["errors"])


def test_brain_can_only_read_its_own_sensors():
    b = {"rules": [{"name": "peek", "if": [["enemy.mm", "<", 5]], "do": {"left": 1, "right": 1}}], "otherwise": {"name": "wait", "do": {"left": 0, "right": 0}}}
    assert "unknown_sensor" in codes(changed("truck", brain=b))


def test_brain_order_steps_and_interrupts():
    go = lambda l, ms=None: {"left": l, "right": l, **({"ms": ms} if ms else {})}
    b = Brain({"rules": [{"name": "edge", "if": [["e.white", "==", 1]], "do": go(-1, 40)}, {"name": "dance", "if": [["time_ms", "<", 10]], "do": [go(.1, 40), go(.2, 40)]}],
               "otherwise": {"name": "wait", "do": go(0)}}, 20)
    run = lambda t, edge=0: b.act({"time_ms": t, "e.white": edge})[0]
    assert [run(0), run(20), run(40)] == [.1, .1, .2]       # steps play out even though the condition is now false
    assert [run(60, 1), run(80), run(100)] == [-1, -1, 0]   # a higher rule interrupts, and the old dance doesn't resume


def test_same_seed_same_match_and_other_seed_differs():
    a, b = ROBOTS["truck"], ROBOTS["doorstop"]
    one = match.digest(match.play_match(a, b, 3))
    assert one == match.digest(match.play_match(a, b, 3)) != match.digest(match.play_match(a, b, 4))


def test_a_match_does_not_change_the_robot_files():
    before = match.digest(ROBOTS)
    api.test_fight(ROBOTS["truck"], ROBOTS["wasp"])
    assert match.digest(ROBOTS) == before


def test_no_side_has_an_advantage():
    """Swapping sides shouldn't matter: the same robot against itself wins about half of the decided rounds from each side."""
    won = [0, 0]
    for s in range(40):
        for r in api.test_fight(ROBOTS["doorstop"], ROBOTS["doorstop"], s)["rounds"]:
            if r["winner"] >= 0:
                won[r["winner"]] += 1
    n = sum(won)
    assert n > 80 and abs(won[0] - n / 2) < 2.6 * math.sqrt(n) / 2, won


def test_skirt_stops_a_wedge_and_result_does_not_depend_on_step_size(monkeypatch):
    lifted = {}
    for step in (0.0005, 0.0002):
        monkeypatch.setattr(model, "STEP", step)
        monkeypatch.setattr(match, "STEP", step)
        for front in (ROBOTS["truck"]["front"], None):
            r = changed("truck", front=front)
            lifted[step, front is None] = sum(match.play_round([r, ROBOTS["doorstop"]], "front", s)["lifted"][0] for s in range(8)) / 8
    for step in (0.0005, 0.0002):
        assert lifted[step, False] < 0.15 < 0.3 < lifted[step, True], lifted


def test_motor_speed_and_rest():
    import mujoco
    for r in ROBOTS.values():
        m = mujoco.MjModel.from_xml_string(model.xml([r, r], [(-.25, 0, 0), (0, .3, 0)]))
        d = mujoco.MjData(m)
        n = round(1 / model.STEP)
        mujoco.mj_step(m, d, n)
        x = d.qpos[:2].copy()
        mujoco.mj_step(m, d, n)
        assert abs(d.qpos[:2] - x).max() < 1e-4                # sits still for a second
        power, mo = PARTS["battery"][r["battery"]["part"]]["power"], PARTS["motors"][r["motors"]]
        d.ctrl[:2] = power
        mujoco.mj_step(m, d, round(0.28 / model.STEP))
        top = mo["rpm"] * math.tau / 60 * PARTS["wheels"][r["wheels"]["part"]]["radius"] / 1000 * power
        assert 0.7 * top < d.qvel[0] <= 1.02 * top             # drives at what the motor allows, never faster


def test_illegal_robot_cannot_fight():
    with pytest.raises(match.BadRobot) as e:
        api.test_fight(changed("truck", motors="rocket"), ROBOTS["wasp"])
    assert e.value.errors[0]["code"] == "unknown_part"


def test_replay_page_is_safe_and_complete():
    evil = changed("truck", name="</script><b>hi")
    m = match.play_match(evil, ROBOTS["wasp"], 1)
    html = view.page(m)
    assert "</script><b>hi" not in html
    assert not any(f"ARENA_{slot}_HERE" in html for slot in ("THREE", "SCENE", "SOUND", "REPLAY"))
    assert [len(r["frames"][0]) for r in m["rounds"]] == [3] * len(RULES["starts"])
    json.dumps(m, allow_nan=False)


def test_starters_counter_each_other():
    """Pushing power beats a skirt, a skirt beats a wedge, a wedge beats a robot with no front."""
    for winner, loser in (("brick", "truck"), ("truck", "doorstop"), ("doorstop", "brick")):
        results = [api.test_fight(ROBOTS[winner], ROBOTS[loser], s)["winner"] for s in range(3)]
        assert results.count(0) >= 2 and 1 not in results, (winner, loser, results)


def test_random_robot_maker():
    import random
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
    import designs
    r = random.Random(0)
    assert all(check(designs.robot(r))["ok"] for _ in range(60))
    with pytest.raises(ValueError):   # six steel blocks on this one are always too heavy: say so, don't search forever
        designs.robot(r, "strong", "silicone", "big", "skirt", ballast=6, budget=False)


def test_replay_has_what_the_viewer_needs():
    m = match.play_match(ROBOTS["shovel"], ROBOTS["doorstop"], 1)
    for r in m["rounds"]:
        assert r["hits"] and r["hits"][0][0] >= r["first_touch_ms"]
        assert all(len(h) == 5 and h[4] > 0.2 for h in r["hits"])
    spin = [abs(f[1][7]) for r in m["rounds"] for f in r["frames"]]
    assert max(spin) > 7   # the true angle, not cut off at one turn
    assert [len(x["eyes"]) for x in m["robots"]] == [2, 2] and m["robots"][0]["wheels"] == "rubber"


def test_sumo_results_have_not_moved():
    """Combat shares code with sumo. These fingerprints only change when sumo itself is changed on purpose."""
    m = match.play_match(ROBOTS["shovel"], ROBOTS["doorstop"], 7)
    if m["platform"] == "Darwin-arm64":   # other computers may differ in the last digits
        assert match.digest(m["rounds"]) == "a9ce997574ddc3ae"
