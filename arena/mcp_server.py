"""MCP server: lets an AI agent look at the parts, build a robot and fight it. Start it with `uv run arena-mcp`.

It talks over stdin/stdout, so nothing here may print. A failure the agent can fix must be raised as ToolError:
any other exception reaches the agent only as "Error executing tool".
"""
import json
import re
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import ENGINE, HERE, api
from .match import BadRobot, digest, play_match
from .view import page

ROOT = HERE.parent
STARTERS, COMBAT_STARTERS, GARAGE, REPLAYS = ROOT / "robots", ROOT / "combat_robots", ROOT / "garage", ROOT / "replays"
FILE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
MOST_ERRORS = 30

GUIDE = """\
A robot is one JSON object. It is data only, never code.
Lengths are mm, angles are degrees. x points forward, y points left, and 0,0 is the middle of the chassis.

schema: always 1. name: 1 to 40 characters. color: "#rrggbb", optional.
chassis: {length, width, height}. Bigger is heavier. The front part adds to the length and the wheels add to the width, and both totals have a limit.
motors: a name from parts.motors. wheels: {part, axle_x}. axle_x is how far forward the axle sits; the other end of the robot slides on the ring.
battery: {part, x, y}. ballast: a list of {part, x, y}. They must fit inside the chassis and not overlap. Weight over the axle gives grip.
front: {part: "wedge", height, angle}, {part: "skirt", height}, or null.
sensors: a list of {name, part, x, y, yaw}. You choose the name. yaw turns a distance sensor, positive is left.
brain: {rules: [{name, if, do}], otherwise: {name, do}}

The brain runs 50 times a second. Rules are read from the top and the first one whose conditions are all true is used.
if: a list of [value, "<" or ">" or "==", number]. An empty list is always true. Values you can read:
  time_ms
  NAME.sees (1 or 0), NAME.mm (9999 when it sees nothing) for a distance sensor
  NAME.white (1 or 0) for an edge sensor
  NAME.ago_ms for both: time since it last saw something (99999 for never)
do: {left, right} wheel power from -1 to 1, or a list of such steps, each with ms. left 1 and right -1 turns right on the spot.
While steps are running, only a rule higher in the list can interrupt them.

A match has three rounds: facing each other, side by side, and back to back. You lose a round when any part of you touches the floor outside the ring.
A round is a draw when time runs out, or when nothing moves for a few seconds."""

COMBAT_GUIDE = """

COMBAT (a test version). Add class: "combat" and armor (a name from parts.armor) to the robot. Combat and sumo robots can't fight each other.
weapon: {part: "flipper" | "spinner" | "hammer"} or null. With a flipper or a spinner, front must be null.
A step can have weapon: 1. A flipper or hammer then fires if it is ready. A spinner spins for as long as you keep sending weapon: 1.
More values to read: weapon.ready (1 or 0), me.flipped (1 when upside down), me.health (0 to 100), me.still_ms (time since you last moved), me.quiet_ms (time since the last hit between the robots).
Hard hits do damage, steady pushing doesn't. After 10 seconds every hit does 5 times the damage. Wheels, the weapon and the lid can break off. A robot about 27 mm tall or less can drive upside down.
The ring has a rim, so you must be thrown out. You also lose at health 0, or when you can't move for a few seconds. If time runs out, the robot with more health wins.
Instead of rules, brain can be a trained network: {model: {every_ms, looks, hidden, weights}}. A training tool writes it (tools/train.py in the project), so don't write one by hand. Its size depends on the sensors, so a robot with a network keeps its sensors. Use such a robot by name."""

EXAMPLE = {
    "schema": 1, "name": "Pebble", "color": "#8e44ad",
    "chassis": {"length": 90, "width": 70, "height": 35},
    "motors": "standard", "wheels": {"part": "rubber", "axle_x": -10}, "battery": {"part": "small", "x": 10, "y": 0},
    "front": {"part": "skirt", "height": 15}, "ballast": [],
    "sensors": [{"name": "eye", "part": "distance", "x": 44, "y": 0, "yaw": 0}, {"name": "line", "part": "edge", "x": 44, "y": 0}],
    "brain": {
        "rules": [
            {"name": "Back off the line", "if": [["line.white", "==", 1], ["eye.sees", "==", 0]],
             "do": [{"left": -1, "right": -1, "ms": 200}, {"left": 1, "right": -1, "ms": 200}]},
            {"name": "Charge", "if": [["eye.sees", "==", 1]], "do": {"left": 1, "right": 1}},
        ],
        "otherwise": {"name": "Look around", "do": {"left": 0.5, "right": -0.5}},
    },
}

server = MCPServer(
    "robo-arena", version=ENGINE,
    instructions="Robot sumo with real physics. Call get_parts first, design a robot, check_robot until it is legal, "
                 "test_fight it against the robots in list_robots, change it, then save it with build_robot.")

Robot = Annotated[str | dict[str, Any], Field(description="A robot name from list_robots, or a whole robot object")]
Seed = Annotated[int, Field(ge=0, lt=2**31 - 5, description="Same robots and same seed give exactly the same match")]
READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def names(folder):
    return sorted(p.stem for p in folder.glob("*.json") if FILE_NAME.fullmatch(p.stem))


def find(robot):
    """The robot object for a name or an object. A name can only reach files inside robots/ and garage/."""
    if isinstance(robot, dict):
        return robot
    if robot.lstrip().startswith("{"):   # some clients send the object as text
        try:
            return json.loads(robot)
        except (ValueError, RecursionError) as e:
            raise ToolError(f"the robot is not valid JSON: {e}") from None
    for folder in (STARTERS, COMBAT_STARTERS, GARAGE):
        if robot in names(folder):
            try:
                return json.loads((folder / f"{robot}.json").read_text())
            except (OSError, ValueError, RecursionError) as e:
                raise ToolError(f"can't read the saved robot {robot}: {e}") from None
    raise ToolError(f"no robot called {robot[:60]!r}. Saved robots: {', '.join(names(STARTERS) + names(COMBAT_STARTERS) + names(GARAGE))}")


def short(check):
    extra = len(check["errors"]) - MOST_ERRORS
    return check if extra <= 0 else check | {"errors": check["errors"][:MOST_ERRORS], "more_errors": extra}


def play(fight, *args):
    """Runs a fight and turns every failure into something the agent can read."""
    try:
        return fight(*args)
    except BadRobot as e:
        who = str(e).split(":", 1)[0]
        raise ToolError(f"the {who} is not legal, fix these: {json.dumps(e.errors[:MOST_ERRORS])}") from None
    except (ValueError, RuntimeError) as e:
        raise ToolError(str(e)) from None


def slug(robot):
    return re.sub(r"[^a-z0-9]+", "-", robot["name"].lower())[:40].strip("-")


@server.tool(annotations=READS)
def get_parts(sport: Annotated[Literal["sumo", "combat"], Field(description="combat adds weapons, armor and damage")] = "sumo") -> dict[str, Any]:
    """Everything needed to design a robot: the parts with their costs and numbers, the limits, how the robot file works, and a small legal example."""
    if sport == "combat":
        return api.get_parts(sport) | {"guide": GUIDE + COMBAT_GUIDE, "example": json.loads((COMBAT_STARTERS / "toad.json").read_text())}
    return api.get_parts() | {"guide": GUIDE, "example": EXAMPLE}


@server.tool(annotations=READS)
def list_robots(show: Annotated[str | None, Field(description="Give a name to get that robot's whole file")] = None) -> dict[str, Any]:
    """The robots you can fight: the starters, and the ones saved with build_robot. With `show`, returns one robot's file."""
    if show is not None:
        r = find(show)
        if "model" in r["brain"]:   # thousands of numbers are no use to read
            r["brain"]["model"]["weights"] = f"(left out: {len(r['brain']['model']['weights'])} characters. Fight with this robot by its name.)"
        return {"name": show, "robot": r}
    return {"starters": names(STARTERS), "combat_starters": names(COMBAT_STARTERS), "garage": names(GARAGE)}


@server.tool(annotations=READS)
def check_robot(robot: Robot) -> dict[str, Any]:
    """Is this robot legal? Lists every problem with the field to fix. Also gives its cost, weight and size once the file's shape is right."""
    return short(api.check_robot(find(robot)))


@server.tool(annotations=READS)
def test_fight(robot: Robot, opponent: Robot, matches: Annotated[int, Field(ge=1, le=5, description="How many matches, each with the next seed")] = 1, seed: Seed = 0) -> dict[str, Any]:
    """Plays matches and tells you how each round went, from `robot`'s side. Takes up to a few seconds per match. Nothing is saved.

    Combat matches take longer, up to about 20 seconds each.
    Why a round ended: pushed_out, drove_out (left the ring before any contact), both_out, stuck (nobody moved), time.
    In combat also: thrown_out, knocked_out, counted_out (couldn't move), decision (time ran out, more health wins).
    hurt_by is the health each thing cost that robot. lifted is the share of the round a robot had both wheels off the ring. rule_ms is how long each brain rule was in charge.
    """
    a, b = find(robot), find(opponent)
    result, games = lambda w: ("draw", "win", "loss")[w + 1], []
    for s in range(seed, seed + matches):
        m = play(api.test_fight, a, b, s)
        games.append({"seed": s, "result": result(m["winner"]), "rounds": [
            {"start": r["start"], "result": result(r["winner"]), "reason": r["reason"], "ms": r["ms"], "first_touch_ms": r["first_touch_ms"],
             **({"broke_off": [{"ms": t, "from": ("robot", "opponent")[i], "part": p} for t, i, p in r["breaks"]]} if "breaks" in r else {}),
             **{who: {k: r[k][i] for k in ("lifted", "hurt_by", "rule_ms") if k in r} for i, who in enumerate(("robot", "opponent"))}} for r in m["rounds"]]})
    count = lambda key: {k: sum(g == k for g in key) for k in ("win", "loss", "draw")}
    return {"robot": a["name"], "opponent": b["name"], "matches": count([g["result"] for g in games]),
            "rounds": count([r["result"] for g in games for r in g["rounds"]]), "played": games}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def build_robot(robot: dict[str, Any], replace: Annotated[bool, Field(description="Set to true to change a robot you saved before")] = False) -> dict[str, Any]:
    """Saves a legal robot in the garage, so it can be used by name. An illegal robot is not saved, and you get the list of problems."""
    c = short(api.check_robot(robot))
    if not c["ok"]:
        return {"saved": False} | c
    name = slug(robot)
    if not name:
        raise ToolError("the name needs at least one letter a-z or digit, because it becomes the file name")
    if name in names(STARTERS) + names(COMBAT_STARTERS):
        raise ToolError(f"{name} is a starter robot. Pick another name.")
    GARAGE.mkdir(exist_ok=True)
    path = GARAGE / f"{name}.json"
    try:
        with path.open("w" if replace else "x") as f:
            f.write(json.dumps(robot, indent=1) + "\n")
    except FileExistsError:
        raise ToolError(f"{name} is already in the garage. Use replace: true to change it, or pick another name.") from None
    return {"saved": True, "name": name, "file": str(path), "totals": c["totals"]}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def watch_fight(robot: Robot, opponent: Robot, seed: Seed = 0) -> dict[str, Any]:
    """Plays one match and saves it as a 3D replay page. Give the person the file path, they open it in a browser."""
    a, b = find(robot), find(opponent)
    m = play(play_match, a, b, seed)
    REPLAYS.mkdir(exist_ok=True)
    path = REPLAYS / f"{slug(a) or 'robot'}-vs-{slug(b) or 'robot'}-{seed}-{digest([a, b])[:6]}.html"   # the code keeps replays of older versions
    path.write_text(page(m))
    return {"page": str(path), "rounds_won": {"robot": m["won"][0], "opponent": m["won"][1]}}


def main():
    server.run("stdio")


if __name__ == "__main__":
    main()
