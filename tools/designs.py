"""Makes random but sensible robots, for checking the balance of the game."""
import copy
import json
from pathlib import Path

from arena import PARTS, RULES
from arena.spec import check, front_reach, plate_length

SENSORS = 14   # two eyes and two line sensors


def step(left, right, ms=None):
    return {"left": round(left, 2), "right": round(right, 2), **({"ms": int(ms)} if ms else {})}


def brain(r):
    """A head-on pusher, a robot that swerves round, or one that dodges a charge."""
    style, turn = r.choice(["push", "push", "swerve", "dodge"]), r.choice([-0.4, 0, 0.2, 0.4])
    calm = ["eye_l.ago_ms", ">", r.choice([60, 120, 200])]
    rules = [{"name": "Back off the line", "if": [["line_l.white", "==", 1], calm], "do": [step(-1, -1, 160), step(1, -1, 200)]},
             {"name": "Back off the line (right)", "if": [["line_r.white", "==", 1], calm], "do": [step(-1, -1, 160), step(-1, 1, 200)]}]
    near = r.choice([60, 90, 120, 160])
    both = [["eye_l.mm", "<", near + r.choice([40, 80, 160])], ["eye_r.mm", "<", 600], ["eye_l.mm", ">", near]]
    if style == "swerve":
        rules.append({"name": "Swerve round", "if": both, "do": [step(1, r.uniform(-1, .5), r.randrange(40, 200, 20)), step(r.uniform(-.4, .8), 1, r.randrange(60, 360, 20))]})
    if style == "dodge":
        rules.append({"name": "Dodge", "if": both, "do": [step(-1, r.uniform(-.6, .4), r.randrange(60, 240, 20)), step(1, r.uniform(-.2, .6), r.randrange(40, 200, 20))]})
    rules += [{"name": "Keep pushing", "if": [["eye_l.sees", "==", 1], ["eye_r.sees", "==", 1]], "do": step(1, 1)},
              {"name": "Turn left to it", "if": [["eye_l.sees", "==", 1]], "do": step(turn, 1)},
              {"name": "Turn right to it", "if": [["eye_r.sees", "==", 1]], "do": step(1, turn)},
              {"name": "Lost it on the left", "if": [["eye_l.ago_ms", "<", 600], ["eye_r.ago_ms", ">", 600]], "do": step(-.6, .6)},
              {"name": "Lost it on the right", "if": [["eye_r.ago_ms", "<", 600]], "do": step(.6, -.6)}]
    return {"rules": rules, "otherwise": {"name": "Look around", "do": step(.5, -.5)}}


def robot(r, motors=None, wheels=None, battery=None, front="any", ballast=None, budget=True):
    """One random robot. Anything you don't fix is chosen at random. budget=False ignores prices.
    Raises ValueError when the fixed choices can't make a legal robot."""
    for _ in range(400):
        mo, wh, ba = motors or r.choice(list(PARTS["motors"])), wheels or r.choice(list(PARTS["wheels"])), battery or r.choice(list(PARTS["battery"]))
        kind = r.choice([None, "wedge", "skirt"]) if front == "any" else front
        nb = r.randrange(RULES["max_ballast"] + 1) if ballast is None else ballast
        w = PARTS["wheels"][wh]
        f = None if kind is None else {"part": kind, "height": r.randrange(10, 25, 2), **({"angle": r.randrange(18, 50, 2)} if kind == "wedge" else {})}
        W = RULES["max_width"] - 2 * (w["width"] + 1) - r.choice([0, 0, 2, 6, 12])
        L = int(RULES["max_length"] - (front_reach(f) if f else 0)) - r.choice([0, 0, 2, 6, 14])
        H = r.randrange(24, 46, 2)
        if L < 50 or (f and f["height"] > H):
            continue
        # battery and ballast go on a simple grid, so they never overlap
        bx, by, _ = PARTS["battery"][ba]["size"]
        batt = {"part": ba, "x": r.choice([-1, 0, 0, 1]) * int((L - bx) / 2), "y": 0}
        slots = [(x, y) for x in range(-(L - 20) // 2 + 1, (L - 20) // 2 + 1, 21) for y in (-int((W - 20) / 2), 0, int((W - 20) / 2))
                 if not (abs(x - batt["x"]) < (bx + 20) / 2 and abs(y) < (by + 20) / 2)]
        r.shuffle(slots)
        bal = []
        for x, y in slots:
            if len(bal) < nb and all(abs(x - b["x"]) >= 20 or abs(y - b["y"]) >= 20 for b in bal):
                bal.append({"part": "steel", "x": x, "y": y})
        if len(bal) < nb:
            continue
        # put the wheels near the centre of weight, where they grip best
        masses = [(PARTS["battery"][ba]["mass"], batt["x"])] + [(50, b["x"]) for b in bal] + [(110, 0)]
        if f:
            masses.append((plate_length(f) * W / 100 * PARTS["front"][f["part"]]["mass_per_cm2"], L / 2))
        com = sum(m * x for m, x in masses) / sum(m for m, _ in masses)
        room = L / 2 - w["radius"]
        axle = max(-room, min(room, round(com + r.choice([-6, -2, 0, 2, 6, 10]))))
        ex, ey = L / 2 - 2, min(22, W / 2 - 4)
        bot = {"schema": 1, "name": f"{kind or 'bare'} {mo} {wh}", "chassis": {"length": L, "width": W, "height": H}, "motors": mo, "wheels": {"part": wh, "axle_x": axle},
               "battery": batt, "front": f, "ballast": bal,
               "sensors": [{"name": n, "part": p, "x": ex, "y": y, **({"yaw": a} if a else {})} for n, p, y, a in
                           (("eye_l", "distance", ey, 14), ("eye_r", "distance", -ey, -14), ("line_l", "edge", W / 2 - 4, 0), ("line_r", "edge", -(W / 2 - 4), 0))],
               "brain": brain(r)}
        bad = {e["code"] for e in check(bot)["errors"]}
        if not bad or (not budget and bad == {"over_budget"}):
            return bot
    raise ValueError(f"no legal robot with {motors}, {wheels}, {battery}, {front}, {ballast} ballast")


def presets():
    return {p.stem: json.loads(p.read_text()) for p in sorted((Path(__file__).parent.parent / "robots").glob("*.json"))}


def clone(bot):
    return copy.deepcopy(bot)
