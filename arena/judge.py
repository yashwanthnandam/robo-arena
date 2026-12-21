"""Scores combat robots fairly: every entry plays exactly the same fights, and the fights come from a secret.

The secret picks the starts, the random numbers and some opponents nobody has seen. Keep it private until a contest is over,
then publish it, and anyone can replay the judging.
"""
import hashlib
import math
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import COMBAT
from .combat import play_round
from .variants import variant


def number(secret, *what):
    return int.from_bytes(hashlib.sha256(":".join(map(str, (secret, *what))).encode()).digest()[:4])


def hidden_opponents(known, secret, n):
    """n changed copies of the known robots."""
    out = [variant(known[k % len(known)], np.random.default_rng(number(secret, "robot", k))) for k in range(n)]
    return [r | {"name": f"Hidden {k + 1} ({r['name']})"} for k, r in enumerate(out)]


def fight(job):
    """job: (robot, foe, secret, k), and the rules version (1 or 2) as a fifth item if not 1."""
    robot, foe, secret, k, rules = (*job, 1) if len(job) == 4 else job
    flip = k // 3 % 2   # half of the rounds from each side
    try:
        r = play_round([foe, robot] if flip else [robot, foe], COMBAT["starts"][k % 3], 2**30 + number(secret, "round", k) % 2**30, rules)
    except Exception:   # an entry that breaks the physics loses the round. It must never stop a contest for everybody
        return -1, "broke_the_physics", 0
    return (0 if r["winner"] < 0 else 1 if r["winner"] == flip else -1), r["reason"], r["ms"]


def margin(share, n):
    """Half of the 95% range around a share of n rounds (Wilson)."""
    z = 1.96
    return z / (1 + z * z / n) * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))


def judge(robots, opponents, secret, rounds=30, workers=None, rules=1):
    """Returns one result per robot, best first. score: 100 is winning everything, a draw counts half, every opponent weighs the same."""
    jobs = [(r, o, secret, k, rules) for r in robots for o in opponents for k in range(rounds)]
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 2)) as pool:
        games = iter(list(pool.map(fight, jobs, chunksize=2)))
    out = []
    for r in robots:
        rows = []
        for o in opponents:
            g = [next(games) for _ in range(rounds)]
            won = [x[0] for x in g]
            rows.append({"opponent": o["name"], "win": won.count(1), "draw": won.count(0), "loss": won.count(-1), "ends": {w: sum(x[1] == w for x in g) for w in sorted({x[1] for x in g})}})
        share = sum(x["win"] + x["draw"] / 2 for x in rows) / (rounds * len(opponents))
        out.append({"robot": r["name"], "score": round(100 * share, 1), "plus_minus": round(100 * margin(share, rounds * len(opponents)), 1), "against": rows})
    return sorted(out, key=lambda x: -x["score"])
