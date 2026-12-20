"""The three calls an AI agent needs. The MCP server will be a thin wrapper around these."""
from . import PARTS, RULES
from .match import play_match
from .spec import check


def get_parts():
    """Every part with its cost and numbers, plus the rules and the budget."""
    return {"parts": PARTS, "rules": RULES}


def check_robot(robot):
    """Is this robot file legal? Lists exactly what to fix."""
    return check(robot)


def test_fight(a, b, seed=0):
    """Plays one match and returns the story as numbers, without the bulky frames."""
    m = play_match(a, b, seed)
    return {"winner": m["winner"], "won": m["won"], "robots": [r["name"] for r in m["robots"]],
            "rounds": [{k: v for k, v in r.items() if k != "frames"} for r in m["rounds"]]}


test_fight.__test__ = False   # not a pytest test
