"""Changed copies of a combat robot: other sizes, parts, armor and timing, always legal.

Practising only against the same few robots teaches tricks that work on those few. The judge also makes hidden ones.
"""
import copy

from . import COMBAT, PARTS
from .spec import check


def variant(robot, rng, tries=200):
    for _ in range(tries):
        r = copy.deepcopy(robot)
        c, near = r["chassis"], lambda v, by: float(v * rng.uniform(1 - by, 1 + by))
        for k, (lo, hi) in COMBAT["chassis"].items():
            c[k] = round(min(hi, max(lo, near(c[k], 0.12))))
        for s in r["sensors"]:
            s["x"], s["y"] = s["x"] * c["length"] / robot["chassis"]["length"], s["y"] * c["width"] / robot["chassis"]["width"]
        if rng.random() < 0.4:
            r["armor"] = str(rng.choice(list(COMBAT["armor"])))
        if rng.random() < 0.3:
            r["motors"] = str(rng.choice(list(PARTS["motors"])))
        if rng.random() < 0.3:
            r["wheels"]["part"] = str(rng.choice(list(PARTS["wheels"])))
        if r["weapon"] and rng.random() < 0.25:
            r["weapon"]["part"] = str(rng.choice(list(COMBAT["weapons"])))
            if r["weapon"]["part"] != "hammer":
                r["front"] = None
        r["ballast"] = [b for b in r["ballast"] if rng.random() < 0.8]
        if "rules" in r["brain"]:
            steps = lambda d: d if isinstance(d, list) else [d]
            for rule in r["brain"]["rules"]:
                for cond in rule["if"]:
                    if cond[2] > 1:
                        cond[2] = round(near(cond[2], 0.3))
            for s in [s for rule in r["brain"]["rules"] + [r["brain"]["otherwise"]] for s in steps(rule["do"])]:
                if "ms" in s:
                    s["ms"] = max(20, round(near(s["ms"], 0.3)))
                for k in ("left", "right"):
                    s[k] = round(min(1.0, max(-1.0, s[k] + rng.uniform(-0.12, 0.12))), 2)
        if check(r)["ok"]:
            return r
    return copy.deepcopy(robot)
