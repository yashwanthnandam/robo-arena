"""arena check robot.json | arena fight a.json b.json [--seed N] [--out replay.json] [--view page.html] | arena view replay.json page.html
arena score robot.json [robot.json ...] [--rounds 30] [--hidden 4] [--secret TEXT] [--out scores.json]"""
import argparse
import json
import os
import sys
from pathlib import Path

from .match import BadRobot, play_match
from .spec import check
from .view import page


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError, RecursionError) as e:
        sys.exit(f"can't read {path}: {e}")


def score(o):
    from .judge import hidden_opponents, judge
    robots = [load(r) for r in o.robots]
    for path, r in zip(o.robots, robots):
        c = check(r)
        if not c["ok"] or r.get("class") != "combat":
            sys.exit(f"{path} is not a legal combat robot: {json.dumps(c['errors'][:5])}")
    known = [load(p) for p in sorted((Path(__file__).parent.parent / "combat_robots").glob("*.json"))]
    table = judge(robots, known + hidden_opponents(known, o.secret, o.hidden), o.secret, o.rounds, o.workers)
    for k, x in enumerate(table, 1):
        print(f"{k}. {x['robot']}: {x['score']} +- {x['plus_minus']}")
        for a in x["against"]:
            print(f"     {a['win']:3d} won {a['loss']:3d} lost {a['draw']:3d} drawn  {a['opponent']}")
    if o.out:
        Path(o.out).write_text(json.dumps(table, indent=1) + "\n")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="arena", description="Robot sumo and robot combat with real physics")
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("check", help="is this robot file legal?")
    c.add_argument("robot")
    f = s.add_parser("fight", help="play one match")
    f.add_argument("a")
    f.add_argument("b")
    f.add_argument("--seed", type=int, default=0)
    f.add_argument("--out", help="save the replay here")
    f.add_argument("--view", help="save a 3D page here")
    v = s.add_parser("view", help="turn a replay into a 3D page")
    v.add_argument("replay")
    v.add_argument("page")
    j = s.add_parser("score", help="rank combat robots on the same fights, some against hidden opponents")
    j.add_argument("robots", nargs="+")
    j.add_argument("--rounds", type=int, default=30, help="rounds against each opponent")
    j.add_argument("--hidden", type=int, default=4, help="how many hidden opponents to add to the four starters")
    j.add_argument("--secret", default=os.environ.get("ARENA_SECRET", "practice"), help="decides the fights. Or set ARENA_SECRET, which keeps it out of your command history")
    j.add_argument("--workers", type=int)
    j.add_argument("--out", help="save the full results here")
    o = p.parse_args(argv)
    if o.cmd == "score":
        return score(o)
    if o.cmd == "check":
        r = check(load(o.robot))
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    if o.cmd == "view":
        Path(o.page).write_text(page(load(o.replay)))
        return 0
    try:
        m = play_match(load(o.a), load(o.b), o.seed)
    except (BadRobot, ValueError) as e:
        sys.exit(str(e))
    names = [r["name"] for r in m["robots"]]
    for i, r in enumerate(m["rounds"], 1):
        print(f"Round {i} ({r['start']}): {'draw' if r['winner'] < 0 else names[r['winner']] + ' wins'}, {r['reason']}, {r['ms'] / 1000:.2f} s")
    print(f"Match: {'draw' if m['winner'] < 0 else names[m['winner']] + ' wins'} {m['won'][0]}-{m['won'][1]}")
    if o.out:
        Path(o.out).write_text(json.dumps(m, separators=(",", ":")))
    if o.view:
        Path(o.view).write_text(page(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
