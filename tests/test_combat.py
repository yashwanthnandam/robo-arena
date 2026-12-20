"""Robot combat, the test version."""
import copy
import json
from pathlib import Path

import pytest

from arena import COMBAT, api, combat, match, view
from arena.spec import check

BOTS = {p.stem: json.loads(p.read_text()) for p in sorted((Path(__file__).parent.parent / "combat_robots").glob("*.json"))}
SUMO = json.loads((Path(__file__).parent.parent / "robots" / "truck.json").read_text())


def changed(robot, /, **edits):
    return copy.deepcopy(BOTS[robot]) | edits


def codes(r):
    return {e["code"] for e in check(r)["errors"]}


@pytest.fixture(scope="module")
def fights():
    """One round for every pair, short and different."""
    names = list(BOTS)
    return {(a, b): combat.play_round([BOTS[a], BOTS[b]], "front", 3) for i, a in enumerate(names) for b in names[i + 1:]}


@pytest.mark.parametrize("name", BOTS)
def test_starters_are_legal(name):
    assert check(BOTS[name])["errors"] == []


def test_combat_rules_are_checked():
    assert "unknown_part" in codes(changed("toad", weapon={"part": "laser"}))
    assert "unknown_part" in codes(changed("toad", armor="gold"))
    assert "overlap" in codes(changed("toad", front={"part": "skirt", "height": 16}))
    assert "missing" in codes({k: v for k, v in BOTS["toad"].items() if k != "armor"})
    assert "unknown_class" in codes(changed("toad", **{"class": "chess"}))
    assert "unknown_field" in codes(SUMO | {"weapon": {"part": "hammer"}})
    assert "unknown_field" in codes(changed("rhino", brain={"rules": [], "otherwise": {"name": "x", "do": {"left": 0, "right": 0, "weapon": 1}}}))   # no weapon to fire
    for junk in (None, [], 5, {}, {"part": []}, {"part": None}):
        for field in ("weapon", "armor", "class"):
            check(changed("toad", **{field: junk}))


def test_classes_do_not_mix():
    with pytest.raises(ValueError, match="can't fight"):
        match.play_match(BOTS["toad"], SUMO)


def test_same_seed_same_fight(fights):
    assert combat.play_round([BOTS["buzz"], BOTS["thor"]], "front", 3) == fights["buzz", "thor"]


def test_rounds_make_sense(fights):
    for r in fights.values():
        json.dumps(r, allow_nan=False)
        assert r["reason"] in ("thrown_out", "drove_out", "knocked_out", "counted_out", "decision")
        hp = [h[1:] for h in r["health"]]
        assert all(0 <= b <= a <= 100 for x, y in zip(hp, hp[1:]) for a, b in zip(x, y))
        assert len({(i, p) for _, i, p in r["breaks"]}) == len(r["breaks"])   # a part breaks only one time
        assert all(a[0] < b[0] for a, b in zip(r["frames"], r["frames"][1:]))
        assert r["top"][0] < 6 and r["top"][1] < 1   # nobody is fired across the arena by a physics glitch
        if r["reason"] == "knocked_out":
            assert r["health"][-1][2 - r["winner"]] == 0


def test_weapons_do_the_damage(fights):
    by_weapon = {n: 0 for n in BOTS}
    for (a, b), r in fights.items():
        by_weapon[a] += r["hurt_by"][1].get("weapon", 0)
        by_weapon[b] += r["hurt_by"][0].get("weapon", 0)
    assert by_weapon["rhino"] == 0 and all(by_weapon[n] > 5 for n in ("buzz", "thor"))


def test_pushing_alone_does_no_damage():
    """Two robots that only lean on each other lose almost nothing after the first bump."""
    b = {"rules": [], "otherwise": {"name": "lean", "do": {"left": 0.3, "right": 0.3}}}
    r = combat.play_round([changed("rhino", brain=b), changed("rhino", brain=b)], "front", 1)
    late = [h for h in r["health"] if h[0] > 2000] or r["health"][-1:]
    assert max(a - z for a, z in zip(late[0][1:], r["health"][-1][1:])) <= 3


def test_combat_for_ai_agents_and_the_viewer():
    parts = api.get_parts("combat")
    assert set(parts["parts"]["weapons"]) == {"flipper", "spinner", "hammer"} and parts["rules"]["budget"] == COMBAT["budget"]
    m = match.play_match(BOTS["toad"], BOTS["buzz"], 1)
    html = view.page([m, m])
    assert '"class":"combat"' in html and "ARENA_REPLAY_HERE" not in html
