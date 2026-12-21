"""Scores a combat robot on your own computer, the way the website's quick score does: the same rounds, starts and judging.

    uv run python tools/score.py my-robot.json
    uv run python tools/score.py my-robot.json --rounds 24 --practice 7 --workers 4

It fights the four house robots in combat_robots/, half of the rounds from each side, and gives a score from 0 to 100 with
its 95% range. A draw counts half and every opponent weighs the same.

This uses practice seeds only (below 2**30). The website's official score uses other seeds and opponents nobody has seen,
so a robot tuned only to beat these four will score lower there.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from arena import COMBAT                 # noqa: E402
from arena.combat import play_round      # noqa: E402
from arena.judge import margin, number   # noqa: E402
from arena.spec import check             # noqa: E402

HOUSE = ROOT / "combat_robots"


def fight(job):
    """One round, as arena.judge.fight plays it, but with a practice seed."""
    robot, foe, practice, k = job
    flip = k // 3 % 2
    try:
        r = play_round([foe, robot] if flip else [robot, foe], COMBAT["starts"][k % 3], number(f"practice-{practice}", foe["name"], k) % 2**30)
    except Exception:
        return -1, "broke_the_physics"
    return (0 if r["winner"] < 0 else 1 if r["winner"] == flip else -1), r["reason"]


def score(robot, rounds=12, practice=0, workers=None):
    foes = [json.loads(p.read_text()) for p in sorted(HOUSE.glob("*.json"))]
    jobs = [(robot, f, practice, k) for f in foes for k in range(rounds)]
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 2)) as pool:
        games = list(pool.map(fight, jobs, chunksize=2))
    rows = []
    for i, f in enumerate(foes):
        g = [x[0] for x in games[i * rounds:(i + 1) * rounds]]
        rows.append({"opponent": f["name"], "win": g.count(1), "draw": g.count(0), "loss": g.count(-1)})
    share = sum(x["win"] + x["draw"] / 2 for x in rows) / len(games)
    return {"robot": robot.get("name"), "score": round(100 * share, 1), "plus_minus": round(100 * margin(share, len(games)), 1),
            "rounds": len(games), "against": rows, "practice": practice, "rules_version": COMBAT["version"]}


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("robot", help="robot JSON file")
    a.add_argument("--rounds", type=int, default=12, help="rounds against each house robot (default 12, as the quick score)")
    a.add_argument("--practice", type=int, default=0, help="practice number: another number gives other fights")
    a.add_argument("--workers", type=int, default=None)
    a.add_argument("--json", action="store_true", help="print the result as JSON")
    o = a.parse_args()
    robot = json.loads(Path(o.robot).read_text())
    c = check(robot)
    if c["errors"]:
        for e in c["errors"]:
            print(f"{e['code']}  {e['field'] or 'file'}: {e['message']}", file=sys.stderr)
        sys.exit(1)
    r = score(robot, o.rounds, o.practice, o.workers)
    if o.json:
        return print(json.dumps(r, indent=1))
    print(f"{r['robot']}: {r['score']} +-{r['plus_minus']} over {r['rounds']} rounds (practice {o.practice}, rules version {r['rules_version']})")
    for x in r["against"]:
        print(f"  {x['opponent']:<12} won {x['win']}, drew {x['draw']}, lost {x['loss']}")


if __name__ == "__main__":
    main()
