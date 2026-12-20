"""The MCP server, called the way an AI agent calls it."""
import asyncio
import copy
import json
import random
import sys

import pytest
from mcp import Client, StdioServerParameters

from arena import HERE, mcp_server
from arena.spec import check

ROBOTS = HERE.parent / "robots"


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "GARAGE", tmp_path / "garage")
    monkeypatch.setattr(mcp_server, "REPLAYS", tmp_path / "replays")


def call(tool, target=None, **args):
    async def go():
        async with Client(target or mcp_server.server) as c:
            return await c.call_tool(tool, args)
    r = asyncio.run(go())
    text = r.content[0].text
    return (None, text) if r.is_error else (json.loads(text), None)


def example(**changes):
    return copy.deepcopy(mcp_server.EXAMPLE) | changes


def test_the_tools_and_which_ones_only_read():
    async def go():
        async with Client(mcp_server.server) as c:
            return (await c.list_tools()).tools
    tools = {t.name: t for t in asyncio.run(go())}
    assert {n for n, t in tools.items() if t.annotations.read_only_hint} == {"get_parts", "list_robots", "check_robot", "test_fight"}
    assert set(tools) == {"get_parts", "list_robots", "check_robot", "test_fight", "build_robot", "watch_fight"}
    assert all(t.description for t in tools.values())


def test_get_parts_is_enough_to_start():
    r, _ = call("get_parts")
    assert r["parts"]["motors"] and r["rules"]["budget"] and "NAME.ago_ms" in r["guide"]
    assert check(r["example"])["ok"]


def test_design_save_fight_watch():
    r, _ = call("build_robot", robot=example())
    assert r["saved"] and r["name"] == "pebble"
    assert call("list_robots")[0] == {"starters": sorted(p.stem for p in ROBOTS.glob("*.json")), "combat_starters": sorted(p.stem for p in (ROBOTS.parent / "combat_robots").glob("*.json")), "garage": ["pebble"]}
    assert call("list_robots", show="pebble")[0]["robot"] == mcp_server.EXAMPLE
    r, _ = call("test_fight", robot="shovel", opponent="doorstop", matches=2, seed=1)
    assert [g["seed"] for g in r["played"]] == [1, 2] and sum(r["rounds"].values()) == 6 and "frames" not in json.dumps(r)
    back, _ = call("test_fight", robot="shovel", opponent="doorstop", matches=2, seed=1)
    assert back == r
    r, _ = call("watch_fight", robot="pebble", opponent="doorstop")
    html = (mcp_server.REPLAYS / r["page"].rsplit("/", 1)[1]).read_text()
    assert "Pebble" in html and len(json.dumps(r)) < 1000


def test_combat_through_the_tools():
    r, _ = call("get_parts", sport="combat")
    assert "flipper" in r["parts"]["weapons"] and "weapon.ready" in r["guide"] and check(r["example"])["ok"]
    r, _ = call("test_fight", robot="toad", opponent="buzz", seed=1)
    assert set(r["played"][0]["rounds"][0]["robot"]) == {"hurt_by", "rule_ms"}
    r, _ = call("watch_fight", robot="toad", opponent="buzz", seed=1)
    assert '"class":"combat"' in (mcp_server.REPLAYS / r["page"].rsplit("/", 1)[1]).read_text()
    assert "can't fight" in call("test_fight", robot="toad", opponent="truck")[1]
    assert "starter" in call("build_robot", robot=r_toad() | {"name": "Toad"})[1]


def test_a_trained_robot_through_the_tools():
    from test_model_brain import with_net
    robot = with_net() | {"name": "Learner"}
    assert call("build_robot", robot=robot)[0]["saved"]
    shown = call("list_robots", show="learner")[0]
    assert "left out" in shown["robot"]["brain"]["model"]["weights"] and len(json.dumps(shown)) < 3000
    r, _ = call("test_fight", robot="learner", opponent="toad", seed=1)
    assert all(k.startswith("Model: ") for k in r["played"][0]["rounds"][0]["robot"]["rule_ms"])
    bad = robot | {"brain": {"model": robot["brain"]["model"] | {"weights": "AAAA"}}}
    assert "wrong_size" in json.dumps(call("check_robot", robot=bad)[0])


def r_toad():
    return json.loads((ROBOTS.parent / "combat_robots" / "toad.json").read_text())


def test_a_robot_sent_as_text_works():
    assert call("check_robot", robot=json.dumps(mcp_server.EXAMPLE))[0]["ok"]


def test_problems_come_back_readable():
    r, _ = call("check_robot", robot=example(motors="warp"))
    assert not r["ok"] and r["errors"][0]["field"] == "motors"
    r, _ = call("build_robot", robot=example(motors="warp"))
    assert r["saved"] is False and r["errors"] and not mcp_server.GARAGE.exists()
    _, e = call("test_fight", robot=example(motors="warp"), opponent="brick")
    assert "first robot" in e and "unknown_part" in e and "strong" in e
    assert "no robot called" in call("test_fight", robot="nobody", opponent="brick")[1]
    assert "not valid JSON" in call("check_robot", robot="{oops")[1]
    assert call("test_fight", robot="brick", opponent="truck", matches=50)[1]
    r, _ = call("check_robot", robot=example(**{f"x{i}": 1 for i in range(99)}))
    assert len(r["errors"]) == mcp_server.MOST_ERRORS and r["more_errors"] == 69


@pytest.mark.parametrize("name", ["../pyproject", "../robots/brick", "/etc/hosts", "brick.json", "", "*", "BRICK"])
def test_names_cannot_leave_the_folders(name):
    assert "no robot called" in call("list_robots", show=name)[1]


def test_saving_is_careful():
    before = {p.name: p.read_bytes() for p in ROBOTS.iterdir()}
    assert "starter" in call("build_robot", robot=example(name="BRICK!"), replace=True)[1]
    assert "letter" in call("build_robot", robot=example(name="★"))[1]
    r, _ = call("build_robot", robot=example(name="../../robots/brick"))
    assert r["name"] == "robots-brick" and [p.name for p in mcp_server.GARAGE.iterdir()] == ["robots-brick.json"]
    assert "already" in call("build_robot", robot=example(name="Robots Brick"))[1]
    assert call("build_robot", robot=example(name="Robots Brick", motors="fast"), replace=True)[0]["saved"]
    assert json.loads((mcp_server.GARAGE / "robots-brick.json").read_text())["motors"] == "fast"
    assert before == {p.name: p.read_bytes() for p in ROBOTS.iterdir()}


def test_the_real_program_over_stdio():
    """Anything printed to stdout would break this one."""
    r, e = call("test_fight", StdioServerParameters(command=sys.executable, args=["-m", "arena.mcp_server"]), robot="shovel", opponent="doorstop")
    assert e is None and r["robot"] == "Shovel" and len(r["played"][0]["rounds"]) == 3


def test_check_never_crashes_on_junk():
    rng = random.Random(0)
    junk = [None, True, -1, 10**400, float("nan"), float("inf"), "", "x" * 5000, [], [[]], {}, {"part": []}, [None] * 50]
    for _ in range(3000):
        r = example()
        for _ in range(rng.randint(1, 3)):
            at = r
            while True:
                k = rng.choice(list(at) if isinstance(at, dict) else range(len(at)))
                if isinstance(at[k], (dict, list)) and at[k] and rng.random() < 0.7:
                    at = at[k]
                else:
                    at[k] = copy.deepcopy(rng.choice(junk))
                    break
        c = check(r)
        assert c["ok"] == (not c["errors"])
    for r in junk:
        assert not check(r)["ok"]
