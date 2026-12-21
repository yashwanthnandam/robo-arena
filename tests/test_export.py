"""Building a robot for real: the export, and the chip's brain answering like the arena's."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from arena.brain import make_brain
from arena.combat import COMBAT, TICK_MS, round_steps
from arena.export import ExportError, export, keys, parts_list, pins

ROOT = Path(__file__).parent.parent
load = lambda p: json.loads((ROOT / p).read_text())
CXX = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")


def readings(robot, foe, seed, start="front"):
    """What robot saw, tick by tick, in one simulated round."""
    out, steps = [], round_steps([robot, foe], start, seed)
    try:
        while True:
            t, f, winner, reason = next(steps)
            if f[0].seen is not None:
                out.append(dict(f[0].seen))
    except StopIteration:
        pass
    return out


@pytest.mark.parametrize("path", ["combat_robots/rhino.json", "combat_robots/buzz.json", "examples/toad-ai.json"])
def test_export_writes_everything(path, tmp_path):
    robot = load(path)
    export(robot, tmp_path)
    for f in ("BUILD.md", "wiring.svg", "body.scad", "firmware/robot.h", "firmware/brain.h", "firmware/arena_bot.ino"):
        assert (tmp_path / f).stat().st_size > 100, f
    build = (tmp_path / "BUILD.md").read_text()
    assert robot["name"] in build and "Test plan" in build
    if robot.get("weapon"):
        assert "stays in the simulation" in build


def test_parts_and_pins():
    robot = load("combat_robots/rhino.json")
    rows = parts_list(robot)
    assert any("N20" in r[0] and r[1] == 2 for r in rows)
    assert 30 < sum(q * u for _, q, u, _ in rows) < 120
    p = pins(robot)
    used = [v for v in p["distance"].values()] + [v for v in p["edge"].values()] + p["motor_left"] + p["motor_right"] + [p["battery_adc"], *p["i2c"].values()]
    assert len(used) == len(set(used))
    assert not set(used) & {0, 1, 2, 3, 5, 12, 15}   # boot and serial pins stay free


def test_too_many_sensors_is_refused(tmp_path):
    robot = load("combat_robots/rhino.json")
    robot["sensors"] = [{"name": f"e{i}", "part": "distance", "x": 0, "y": 0} for i in range(20)]
    with pytest.raises(ExportError):
        export(robot, tmp_path)


@pytest.mark.skipif(not CXX, reason="needs a C++ compiler")
@pytest.mark.parametrize("path,foe,seed", [("combat_robots/rhino.json", "combat_robots/thor.json", 3),
                                           ("combat_robots/buzz.json", "combat_robots/toad.json", 8),
                                           ("examples/toad-ai.json", "combat_robots/rhino.json", 5),
                                           ("examples/buzz-ai.json", "combat_robots/thor.json", 11)])
def test_chip_brain_answers_like_the_arena(path, foe, seed, tmp_path):
    robot = load(path)
    export(robot, tmp_path)
    host = tmp_path / "host"
    subprocess.run([CXX, "-std=c++17", "-O2", f"-I{tmp_path / 'firmware'}", str(ROOT / "arena/firmware/host_test.cpp"), "-o", str(host)], check=True)
    seen = readings(robot, load(foe), seed)
    assert len(seen) > 100
    order = keys(robot)
    text = "\n".join(" ".join(repr(float(s[k])) for k in order) for s in seen) + "\n"
    chip = [tuple(map(float, line.split())) for line in subprocess.run([str(host)], input=text, capture_output=True, text=True, check=True).stdout.splitlines()]
    brain = make_brain(robot, TICK_MS)
    arena = []
    for s in seen:
        left, right, _ = brain.act(s)
        arena.append((left, right, float(brain.weapon)))
    assert len(chip) == len(arena)
    worst = max(max(abs(a - b) for a, b in zip(x, y)) for x, y in zip(chip, arena))
    assert worst <= 0.0101, f"the chip and the arena disagree by up to {worst}"
    same = sum(x == pytest.approx(y, abs=1e-6) for x, y in zip(chip, arena)) / len(arena)
    assert same > 0.98, f"only {same:.0%} of ticks match exactly"
