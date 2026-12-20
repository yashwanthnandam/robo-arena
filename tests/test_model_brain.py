"""Robots whose brain is a trained network instead of rules."""
import base64
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from arena import api, judge, match, net, variants, view
from arena.combat import play_round
from arena.spec import check

ROOT = Path(__file__).parent.parent
BOTS = {p.stem: json.loads(p.read_text()) for p in sorted((ROOT / "combat_robots").glob("*.json"))}


def with_net(name="thor", looks=2, hidden=(8,), every_ms=60, seed=0, **model):
    """A robot with random numbers for a brain. It fights badly, but it must be legal and repeatable."""
    r, rng = copy.deepcopy(BOTS[name]), np.random.default_rng(seed)
    n = net.weight_count(r, looks, list(hidden))
    r["brain"] = {"model": {"every_ms": every_ms, "looks": looks, "hidden": list(hidden), "weights": net.pack([(rng.normal(0, 0.6, n),)])} | model}
    return r


def codes(r):
    return {e["code"] for e in check(r)["errors"]}


def test_a_network_is_a_legal_brain():
    for name in BOTS:
        for hidden in ((), (8,), (128, 128)):
            assert check(with_net(name, hidden=hidden))["errors"] == []


def test_bad_networks_are_refused():
    text = lambda v: base64.b64encode(np.asarray(v, "<f4").tobytes()).decode()
    n = net.weight_count(BOTS["thor"], 2, [8])
    assert "wrong_size" in codes(with_net(weights=text(np.zeros(n - 1))))
    assert "wrong_size" in codes(with_net(weights=""))
    assert "wrong_type" in codes(with_net(weights="*" * len(text(np.zeros(n)))))
    for bad in (np.nan, np.inf, -np.inf, 1001):
        assert "out_of_range" in codes(with_net(weights=text([bad] + [0] * (n - 1))))
    assert {"out_of_range"} <= codes(with_net(every_ms=50)) and "out_of_range" in codes(with_net(every_ms=0))
    assert "out_of_range" in codes(with_net() | {"brain": {"model": with_net()["brain"]["model"] | {"looks": 99}}})
    assert "out_of_range" in codes(with_net() | {"brain": {"model": with_net()["brain"]["model"] | {"hidden": [100000]}}})
    assert "unknown_field" in codes(with_net() | {"brain": with_net()["brain"] | {"rules": []}})
    for field in ("every_ms", "looks", "hidden", "weights"):
        for junk in (None, [], {}, True, 2.5, -1, 10**400, "x", [None], [[]]):
            check(with_net() | {"brain": {"model": with_net()["brain"]["model"] | {field: junk}}})
    for junk in (None, [], 5, {}, "x"):
        assert not check(with_net() | {"brain": {"model": junk}})["ok"]


def test_changed_sensors_need_a_new_network():
    r = with_net()
    r["sensors"] = r["sensors"][:-1]
    assert "wrong_size" in codes(r)


def test_only_combat_robots_can_have_one():
    sumo = json.loads((ROOT / "robots" / "truck.json").read_text())
    assert not check(sumo | {"brain": with_net()["brain"]})["ok"]


def test_weights_survive_the_round_trip():
    r = with_net(hidden=(8, 4))
    layers = net.unpack(r)
    assert [a.shape for a, _ in layers] == [(8, net.input_size(r, 2)), (4, 8), (3, 4)]
    assert net.pack(layers) == r["brain"]["model"]["weights"]


def test_the_network_drives_the_robot():
    """Weights all 0 and a bias of 1 on both wheels: it must go straight ahead."""
    r = with_net(hidden=())
    n = net.input_size(r, 2)
    r["brain"]["model"]["weights"] = net.pack([(np.zeros((3, n)), [1, 1, -1])])
    out = play_round([r, BOTS["toad"]], "front", 1)
    assert list(out["rule_ms"][0]) == ["Model: forward"] and out["frames"][10][1][0] > out["frames"][0][1][0] + 0.05


def test_same_seed_same_fight_and_it_can_be_watched():
    a, b = with_net(seed=3), BOTS["toad"]
    m = match.play_match(a, b, 4)
    assert json.dumps(m["rounds"]) == json.dumps(match.play_match(a, b, 4)["rounds"])
    assert m["robots"][0]["rules"] == list(net.MOVES) and "Model: forward" in view.page(m)
    assert a["brain"]["model"]["weights"] not in json.dumps(m)   # a replay doesn't give the brain away
    assert api.test_fight(a, b, 4)["won"] == m["won"]


def test_variants_are_legal_and_repeatable():
    for name, r in BOTS.items():
        before = json.dumps(r)
        made = [variants.variant(r, np.random.default_rng(k)) for k in range(12)]
        assert json.dumps(r) == before and all(check(v)["ok"] for v in made)
        assert made[0] == variants.variant(r, np.random.default_rng(0)) and len({json.dumps(v) for v in made}) > 8


def test_the_judge_is_fair_and_repeatable():
    foes = [BOTS["toad"]]
    both = judge.judge([BOTS["thor"], BOTS["buzz"]], foes, "s", 6, 2)
    alone = judge.judge([BOTS["buzz"]], foes, "s", 6, 2)
    assert alone[0] in both   # a result doesn't depend on who else entered
    for x in both:
        assert all(a["win"] + a["draw"] + a["loss"] == 6 for a in x["against"]) and 0 <= x["score"] <= 100
    a, b = judge.hidden_opponents(foes, "s", 2), judge.hidden_opponents(foes, "other", 2)
    assert a != b and a == judge.hidden_opponents(foes, "s", 2) and all(check(r)["ok"] for r in a + b)
    mirror = judge.judge([BOTS["toad"]], foes, "s", 6, 2)[0]["against"][0]
    assert mirror["win"] + mirror["loss"] + mirror["draw"] == 6


def test_one_bad_entry_cannot_stop_a_contest(monkeypatch):
    def boom(*a):
        raise RuntimeError("physics became unstable")
    monkeypatch.setattr(judge, "play_round", boom)
    assert judge.fight((BOTS["thor"], BOTS["toad"], "s", 0)) == (-1, "broke_the_physics", 0)


def test_very_deep_files_are_refused(tmp_path):
    from arena import cli
    (tmp_path / "deep.json").write_text("[" * 200000 + "]" * 200000)
    with pytest.raises(SystemExit, match="can't read"):
        cli.main(["check", str(tmp_path / "deep.json")])


# These need the training packages: uv sync --group train
def test_training_environment():
    pytest.importorskip("gymnasium")
    from gymnasium.utils.env_checker import check_env

    from arena.env import PRACTICE_SEEDS, CombatEnv
    env = CombatEnv(BOTS["thor"], [BOTS["toad"]], looks=2)
    check_env(env, skip_render_check=True)
    assert all(2**30 + judge.number("x", "round", k) % 2**30 >= PRACTICE_SEEDS for k in range(50))   # the judge never uses practice seeds


def test_training_and_matches_are_the_same_fight():
    """Drive the environment with a network's answers: it must see and do exactly what the robot file does in a real round."""
    pytest.importorskip("gymnasium")
    from arena import env as e
    robot, foe, seen = with_net(seed=5, hidden=(16,)), BOTS["toad"], []
    game = e.CombatEnv(robot | {"brain": BOTS["thor"]["brain"]}, [foe], looks=2, variants=0)
    x, _ = game.reset(seed=1)
    start, seed, me = game.round.gi_frame.f_locals["start"], game.round.gi_frame.f_locals["seed"], game.me
    brain = net.Net(robot, 20)
    while True:
        seen.append(x)
        x, _, over, _, info = game.step(brain.answer(x))
        if over:
            break

    class Spy(net.Inputs):
        def look(self, now):
            got = super().look(now)
            real.append(got)
            return got
    real, old, net.Inputs = [], net.Inputs, Spy
    try:
        r = play_round([foe, robot] if me else [robot, foe], start, seed)
    finally:
        net.Inputs = old
    assert len(seen) > 5 and all(np.array_equal(a, b) for a, b in zip(seen, real))
    assert info["won"] == (0 if r["winner"] < 0 else 1 if r["winner"] == me else -1) and info["reason"] == r["reason"]
