"""Looks for a combat robot that nothing can beat.   uv run python tools/balance_combat.py --robots 40

1. Makes many robots, changed a lot from the starters, and lets each fight the same field.
2. The best ones then fight everybody. A robot is only a problem if no other robot beats it.
"""
import argparse
import collections
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from arena import COMBAT
from arena.combat import play_round
from arena.variants import variant

ROOT = Path(__file__).resolve().parent.parent


def job(a):
    x, y, i, j, k = a
    r = play_round([y, x] if k % 2 else [x, y], COMBAT["starts"][k % 3], 900_000 + k)
    return i, j, 0.5 if r["winner"] < 0 else float(r["winner"] == k % 2), r["reason"], r["decided_ms"]


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--robots", type=int, default=40)
    a.add_argument("--rounds", type=int, default=6)
    a.add_argument("--top", type=int, default=5)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    o = a.parse_args()
    rng = np.random.default_rng(o.seed)
    bots = [json.loads(p.read_text()) for p in sorted((ROOT / "combat_robots").glob("*.json"))]
    starters = len(bots)
    for k in range(o.robots):
        r = bots[k % starters]
        for _ in range(3):
            r = variant(r, rng)
        bots.append(r | {"name": f"{r['name']} #{k + 1}"})
    with ProcessPoolExecutor(o.workers) as pool:
        def play(pairs, rounds):
            got = collections.defaultdict(list)
            for i, j, won, why, ms in pool.map(job, [(bots[i], bots[j], i, j, k) for i, j in pairs for k in range(rounds)], chunksize=2):
                got[i, j].append(won)
                ends[why] += 1
                length.append(ms)
            return {p: sum(v) / len(v) for p, v in got.items()}
        ends, length = collections.Counter(), []
        field = list(range(starters)) + [int(v) for v in rng.choice(np.arange(starters, len(bots)), 4, replace=False)]
        first = play([(i, j) for i in range(len(bots)) for j in field if i != j], o.rounds // 2)
        mean = lambda i, t: np.mean([v for (x, _), v in t.items() if x == i])
        best = sorted(range(len(bots)), key=lambda i: -mean(i, first))[:o.top]
        second = play([(i, j) for i in best for j in range(len(bots)) if i != j], o.rounds)
        kind = lambda r: f"{(r['weapon'] or {'part': 'no weapon'})['part']}, {r['armor']} armor, {r['motors']} motors, {r['wheels']['part']} wheels, front {(r['front'] or {'part': 'none'})['part']}, {r['chassis']['height']} mm high"
        for i in best:
            foes = sorted((v, j) for (x, j), v in second.items() if x == i)
            print(f"{bots[i]['name']}: wins {100 * mean(i, second):.0f}% | {kind(bots[i])}\n    beaten by {sum(v < .5 for v, _ in foes)} of {len(foes)}, hardest: " + ", ".join(f"{bots[j]['name']} {100 * v:.0f}%" for v, j in foes[:4]))
        by = collections.defaultdict(list)
        for i in range(len(bots)):
            by[(bots[i]["weapon"] or {"part": "no weapon"})["part"]].append(mean(i, first))
        print("average by weapon:", {k: f"{100 * np.mean(v):.0f}% of {len(v)} robots" for k, v in by.items()})
        print(f"{len(length)} rounds, ends: {dict(ends.most_common())}, half under {np.median(length) / 1000:.1f} s")


if __name__ == "__main__":
    main()
