"""Problem packs: every kind of contest the platform runs, behind one small interface.

The website, the API, the MCP server and the official scorer only talk to a pack, so a new kind of problem
(a company's research problem, a chip, a robot with new rules) is a new pack, not a new website.

A pack gives:
    id, title, version         what it is; version changes whenever scores stop being comparable
    rules()                    a dict describing the problem for people and agents
    check(entry)               [] or a list of problems, fast and safe on untrusted input
    quick(entry)               a quick score for the website, {"score", ...}
    official(entry, secret)    the score that counts, on the scoring computers; higher "score" is better
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


class Pack:
    id = title = ""
    version = 1
    higher_is_better = True

    def rules(self):
        return {"id": self.id, "title": self.title, "version": self.version, "higher_is_better": self.higher_is_better}

    def check(self, entry):
        raise NotImplementedError

    def quick(self, entry):
        raise NotImplementedError

    def official(self, entry, secret):
        return self.quick(entry)


class Robots(Pack):
    """The robot league. Version 1 is the live game; version 2 adds electronics that behave like real parts."""

    def __init__(self, version):
        self.version, self.id = version, f"robots-v{version}"
        self.title = "Robot combat" + (" with real electronics" if version == 2 else "")

    def rules(self):
        from arena import COMBAT
        return super().rules() | {"entry": "a robot file (see the robo-arena README)", "round_seconds": COMBAT["round_seconds"],
                                  "electronics": json.loads((ROOT / "arena/electronics.json").read_text()) if self.version == 2 else None}

    def check(self, entry):
        from arena.spec import check
        r = check(entry)
        return [] if r["ok"] else [str(e) for e in r["errors"]]

    def _house(self):
        return [json.loads(p.read_text()) for p in sorted((ROOT / "combat_robots").glob("*.json"))]

    def quick(self, entry, rounds=6):
        from arena.judge import judge
        return judge([entry], self._house(), "practice", rounds, rules=self.version)[0]

    def official(self, entry, secret, rounds=30):
        from arena.judge import judge
        return judge([entry], self._house(), secret, rounds, rules=self.version)[0]


class Logic(Pack):
    """Design a logic circuit from gates. Lower transistors x delay is better, and only right designs score."""
    higher_is_better = False

    def __init__(self, task):
        from .logic import TASKS
        self.task, self.id, self.title = task, f"logic-{task}", "Chip: " + TASKS[task]["title"]

    def rules(self):
        from .logic import GATES, MAX_GATES, TASKS
        t = TASKS[self.task]
        return super().rules() | {"entry": "a gate list (see contests/logic.py)", "about": t["about"], "inputs": t["inputs"], "outputs": t["outputs"],
                                  "gates": {k: {"transistors": v[0], "delay": v[1], "inputs": v[2]} for k, v in GATES.items()}, "max_gates": MAX_GATES,
                                  "score": "transistors x delay of the gates the outputs use, only when every input combination is right"}

    def check(self, entry):
        from .logic import check
        errs = check(entry)
        if not errs and entry["task"] != self.task:
            errs = [f"this contest is for task {self.task}"]
        return errs

    def quick(self, entry):
        from .logic import score
        return score(entry)


def packs():
    from .logic import TASKS
    out = [Robots(1), Robots(2)] + [Logic(t) for t in TASKS]
    return {p.id: p for p in out}
