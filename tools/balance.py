"""Is one robot unbeatable? Run this after every change to parts.json or rules.json.

    uv run python tools/balance.py [--seed 1] [--reigns 8] [--tries 240]

King of the hill: take a king, search random legal robots (then small changes to the best ones) for one that beats it,
crown the winner, repeat. At the end all kings play each other. Healthy: kings keep falling, and no king beats all the others.
"""
import argparse
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
import designs as D   # noqa: E402

from arena.api import check_robot, test_fight   # noqa: E402


def points(job):
    """Average result for a against b: 1 = always wins, -1 = always loses. Plays from both sides."""
    a, b, seeds = job
    p = 0
    for s in seeds:
        x, y = test_fight(a, b, s)["winner"], test_fight(b, a, s)["winner"]
        p += (x == 0) - (x == 1) + (y == 1) - (y == 0)
    return p / (2 * len(seeds))


def mutate(bot, r):
    """Same main parts, slightly different body, or a new brain."""
    f = bot["front"]["part"] if bot["front"] else None
    if r.random() < 0.3:
        return {**D.clone(bot), "brain": D.brain(r)}
    try:
        new = D.robot(r, bot["motors"], bot["wheels"]["part"], bot["battery"]["part"], f, ballast=max(0, min(6, len(bot["ballast"]) + r.choice([-1, 0, 0, 1]))))
    except ValueError:
        return D.clone(bot)
    return {**new, "brain": D.clone(bot["brain"])} if r.random() < 0.7 else new


def describe(b):
    c = check_robot(b)["totals"]
    f = b["front"]["part"] if b["front"] else "bare"
    style = next((x["name"] for x in b["brain"]["rules"] if x["name"] in ("Swerve round", "Dodge")), "Push")
    return f"{f:6s} {b['motors']:9s}{b['wheels']['part']:9s}{b['battery']['part']:6s}{len(b['ballast'])} steel {style:13s}{c['cost']:3d} points {c['mass']:.0f} g"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--reigns", type=int, default=8)
    p.add_argument("--tries", type=int, default=240)
    p.add_argument("--start", default="truck", help="a robot in robots/")
    o = p.parse_args()
    r = random.Random(o.seed)
    kings, survived = [D.presets()[o.start]], None
    with Pool(max(1, min(8, (os.cpu_count() or 2) - 2))) as pool:
        for reign in range(o.reigns):
            king = kings[-1]
            print(f"King {reign}: {describe(king)}", flush=True)
            field = [D.robot(r) for _ in range(o.tries)]
            for extra in range(3):
                first = pool.map(points, [(b, king, (extra * 10,)) for b in field], chunksize=4)
                best = [b for _, b in sorted(zip(first, field), key=lambda x: -x[0])[:16]]
                # check again on fresh seeds, so luck alone can't win the crown
                again = pool.map(points, [(b, king, range(500, 504)) for b in best], chunksize=1)
                top = max(again)
                if top > 0.3:
                    break
                field = [mutate(r.choice(best), r) for _ in range(o.tries // 2)]
            print(f"   {sum(x > 0 for x in first)} of {len(field)} challengers won at first try, best after re-check {top:+.2f}", flush=True)
            if top <= 0.3:
                survived = reign
                print("   nobody beat this king")
                break
            kings.append(best[again.index(top)])
        n = len(kings)
        jobs = [(i, j) for i in range(n) for j in range(i + 1, n)]
        res = pool.map(points, [(kings[i], kings[j], range(900, 904)) for i, j in jobs], chunksize=1)
    beats = [[False] * n for _ in range(n)]
    for (i, j), x in zip(jobs, res):
        beats[i][j], beats[j][i] = x > 0.2, x < -0.2
    print("\nAll kings against each other:")
    for i in range(n):
        print(f"King {i}: beats {[j for j in range(n) if beats[i][j]]}, loses to {[j for j in range(n) if beats[j][i]]}")
    loops = [(i, j, k) for i in range(n) for j in range(n) for k in range(n) if i < j and i < k and beats[i][j] and beats[j][k] and beats[k][i]]
    boss = [i for i in range(n) if n > 1 and not any(beats[j][i] for j in range(n))]
    print(f"Rock-paper-scissors loops: {len(loops)} {loops[:6]}")
    print("Verdict:", f"NOT BALANCED, king {survived} was never beaten" if survived is not None else f"king {boss} lost to no other king, look closer" if boss else "no unbeatable robot found")


if __name__ == "__main__":
    main()
