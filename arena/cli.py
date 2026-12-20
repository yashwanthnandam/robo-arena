"""arena check robot.json | arena fight a.json b.json [--seed N] [--out replay.json] [--view page.html] | arena view replay.json page.html"""
import argparse
import json
import sys
from pathlib import Path

from .match import BadRobot, play_match
from .spec import check
from .view import page


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        sys.exit(f"can't read {path}: {e}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="arena", description="Robot sumo with real physics")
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
    o = p.parse_args(argv)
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
