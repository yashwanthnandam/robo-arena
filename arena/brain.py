"""Runs a robot's rules. Rules are read top to bottom and the first match wins.

A rule's steps play out in order. While they play, only a rule higher up the list can interrupt, so put
"don't fall off" first. Steps without "ms" last one tick and are then decided again.
"""
def rule_names(robot):
    """What the numbers in a replay's rule column mean."""
    if "model" in robot["brain"]:
        from .net import MOVES
        return list(MOVES)
    return [r["name"] for r in robot["brain"]["rules"]] + [robot["brain"]["otherwise"]["name"]]


def make_brain(robot, tick_ms):
    if "model" in robot["brain"]:
        from .net import Net
        return Net(robot, tick_ms)
    return Brain(robot["brain"], tick_ms)


OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "==": lambda a, b: a == b}


class Brain:
    def __init__(self, brain, tick_ms):
        listify = lambda d: d if isinstance(d, list) else [d]
        self.rules = [(r["if"], listify(r["do"])) for r in brain["rules"]] + [([], listify(brain["otherwise"]["do"]))]
        self.tick, self.at, self.step, self.left_ms = tick_ms, None, 0, 0

    def act(self, seen):
        """seen: {"eye.mm": 120, ...}. Returns (left, right, index of the rule in charge). self.weapon says if the step uses the weapon."""
        busy = self.at if self.left_ms > 0 else len(self.rules)
        for i, (conds, steps) in enumerate(self.rules[:busy]):
            if all(OPS[op](seen[key], val) for key, op, val in conds):
                self.at, self.step, self.left_ms = i, 0, sum(s.get("ms", self.tick) for s in steps)
                self.step_ms = steps[0].get("ms", self.tick)
                break
        steps = self.rules[self.at][1]
        while self.step_ms <= 0 and self.step < len(steps) - 1:
            self.step += 1
            self.step_ms += steps[self.step].get("ms", self.tick)
        s = steps[self.step]
        self.step_ms -= self.tick
        self.left_ms -= self.tick
        self.weapon = bool(s.get("weapon", 0))
        return s["left"], s["right"], self.at
