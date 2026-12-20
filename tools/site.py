"""Builds the public website: pick two robots and watch their fight. Every fight is made here, so the web server only sends files.

uv run python tools/site.py OUT_FOLDER [--workers 6]
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

from arena.match import play_match
from arena.view import page

ROOT = Path(__file__).resolve().parent.parent
SPORTS = {"combat": ["combat_robots"], "sumo": ["robots", "garage"]}


def about(r):
    if r.get("class") == "combat":
        return f"{(r.get('weapon') or {'part': 'no weapon'})['part'].capitalize()}, {r['armor']} armor"
    return f"{(r.get('front') or {'part': 'no front'})['part'].capitalize()}, {r['motors']} motors"


def fight(job):
    out, sport, a, b, ra, rb = job
    m = play_match(ra, rb, 0)
    (out / "fights" / f"{a}-{b}.html").write_text(page(m))
    return sport, f"{a}-{b}", m["won"]


def build(out, workers):
    (out / "fights").mkdir(parents=True, exist_ok=True)
    robots = {sport: {p.stem: json.loads(p.read_text()) for folder in folders for p in sorted((ROOT / folder).glob("*.json"))} for sport, folders in SPORTS.items()}
    # sumo robots must be in PUBLIC, so unfinished ones in garage/ never end up on the website
    robots = {sport: {k: r for k, r in rs.items() if r.get("class", "sumo") == sport and (sport == "combat" or k in PUBLIC)} for sport, rs in robots.items()}
    jobs = [(out, sport, a, b, rs[a], rs[b]) for sport, rs in robots.items() for a, b in combinations(sorted(rs), 2)]
    data = {sport: {"robots": {k: {"name": r["name"], "color": r["color"], "about": about(r)} for k, r in sorted(rs.items())}, "fights": {}} for sport, rs in robots.items()}
    with ProcessPoolExecutor(workers) as pool:
        for sport, key, won in pool.map(fight, jobs):
            data[sport]["fights"][key] = won
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    (out / "index.html").write_text((ROOT / "tools" / "site.html").read_text().replace("ARENA_DATA_HERE", text, 1))
    return len(jobs)


PUBLIC = {"brick", "doorstop", "shovel", "truck", "wasp", "anvil"}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=6)
    o = p.parse_args()
    print(build(o.out, o.workers), "fights")
