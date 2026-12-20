"""The three calls an AI agent needs. The MCP server (mcp_server.py) is a thin wrapper around these."""
from . import COMBAT, PARTS, RULES
from .match import play_match
from .spec import check


def get_parts(sport="sumo"):
    """Every part with its cost and numbers, plus the rules and the budget. Combat has its own rules, and weapons and armor on top."""
    if sport == "combat":
        extra = ("weapons", "armor")
        return {"parts": PARTS | {k: COMBAT[k] for k in extra}, "rules": {k: v for k, v in COMBAT.items() if k not in extra}}
    return {"parts": PARTS, "rules": RULES}


def check_robot(robot):
    """Is this robot file legal? Lists exactly what to fix."""
    return check(robot)


def test_fight(a, b, seed=0):
    """Plays one match and returns the story as numbers, without the data that only the viewer needs."""
    m = play_match(a, b, seed)
    return {"winner": m["winner"], "won": m["won"], "robots": [r["name"] for r in m["robots"]],
            "rounds": [{k: v for k, v in r.items() if k not in ("frames", "hits", "health", "top")} for r in m["rounds"]]}


test_fight.__test__ = False   # not a pytest test
