"""Plays rounds and matches. Same robots + same seed = exactly the same match (on the same MuJoCo version and computer type)."""
import hashlib
import json
import math
import platform

import mujoco
import numpy as np

from . import ENGINE, PARTS, RULES
from .brain import Brain
from .model import CLEAR, MM, RING_H, RING_R, STEP, shapes, xml
from .spec import check

TICK_MS, CHECK_MS, FRAME_MS = 20, 5, 40
APART_MS = 60   # robots that were apart this long make a new hit when they touch
NEVER, FAR = 99999, 9999


class BadRobot(ValueError):
    def __init__(self, who, errors):
        super().__init__(f"{who}: " + "; ".join(f"{e['field']} {e['message']}" for e in errors))
        self.errors = errors


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def start_poses(kind, rng):
    """Both robots get the same start, turned half way round the ring, plus a small random nudge."""
    side = 1 if rng.random() < 0.5 else -1
    gap, yaw = {"front": (0.14, 0.0), "side": (0.12, side * math.pi / 2), "back": (0.10, math.pi)}[kind]
    out = []
    for turn in (math.pi, 0.0):   # robot 0 on the left facing right, robot 1 opposite
        dx, dy, da = rng.uniform(-0.01, 0.01), rng.uniform(-0.01, 0.01), rng.uniform(-0.14, 0.14)
        out.append((gap * math.cos(turn) + dx, gap * math.sin(turn) + dy, turn + math.pi + yaw + da))
    return out


class Senses:
    """Gives a brain only what its own sensors can see."""

    def __init__(self, i, robot, m, d, rng, ring=(RING_R, RING_H), spread=None):
        self.ring, self.spread = ring, spread   # spread: the distance sensors' beam, when the rules version sets its own
        self.i, self.m, self.d, self.rng, self.body = i, m, d, rng, m.body(f"r{i}").id
        self.sensors = robot.get("sensors", [])
        self.last = {s["name"]: None for s in self.sensors}
        self.other = np.array([g == 2 - i for g in range(6)], dtype=np.uint8)   # shapes of the other robot only

    def read(self, t):
        seen, p, R = {"time_ms": t}, self.d.xpos[self.body], self.d.xmat[self.body].reshape(3, 3)
        for s in self.sensors:
            n, hit = s["name"], False
            if s["part"] == "distance":
                part, best = PARTS["sensors"]["distance"], math.inf
                origin = p + R @ np.array([s["x"] * MM, s["y"] * MM, (CLEAR + 10) * MM])
                spread = self.spread or part["spread"]
                for off in (-spread / 2, 0, spread / 2):
                    a = math.radians(s.get("yaw", 0) + off)
                    r = mujoco.mj_ray(self.m, self.d, origin, R @ np.array([math.cos(a), math.sin(a), 0.0]), self.other, 1, -1, np.array([-1], dtype=np.int32))
                    if r >= 0:
                        best = min(best, r / MM)
                noise = self.rng.normal()   # always drawn, so what one robot sees never shifts the other's luck
                hit = best <= part["range"]
                seen[f"{n}.mm"] = max(0.0, best * (1 + 0.01 * noise)) if hit else FAR
                seen[f"{n}.sees"] = int(hit)
            else:
                q = p + R @ np.array([s["x"] * MM, s["y"] * MM, 0.0])
                hit = bool(math.hypot(q[0], q[1]) > self.ring[0] - RULES["ring_border"] * MM and q[2] - self.ring[1] < 0.015)
                seen[f"{n}.white"] = int(hit)
            if hit:
                self.last[n] = t
            seen[f"{n}.ago_ms"] = NEVER if self.last[n] is None else t - self.last[n]
        return seen


def play_round(robots, start, seed):
    rng = np.random.default_rng(seed)
    m = mujoco.MjModel.from_xml_string(xml(robots, start_poses(start, rng)))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    floor = m.geom("floor").id
    owner = np.array([int(g) - 1 for g in m.geom_group])           # -1 for floor and ring
    wheels = np.array([[m.geom(f"r{i}_{s}").id for s in ("left", "right")] for i in (0, 1)])
    rest_z = d.geom_xpos[wheels, 2].min(axis=1)
    senses = [Senses(i, robots[i], m, d, np.random.default_rng([seed, i])) for i in (0, 1)]
    brains = [Brain(r["brain"], TICK_MS) for r in robots]
    qa = [[m.joint(f"r{i}").qposadr[0]] + [m.joint(f"r{i}_{s}").qposadr[0] for s in ("left", "right")] for i in (0, 1)]
    va = [m.joint(f"r{i}").dofadr[0] for i in (0, 1)]
    frames, air, checks, touch, used, hits, last_contact = [], [0, 0], 0, None, [{}, {}], [], -NEVER
    still_since, still_at, winner, reason, t = 0, None, None, "time", 0
    sub = round(CHECK_MS / 1000 / STEP)

    while winner is None and t < RULES["round_seconds"] * 1000:
        ruling = []
        for i in (0, 1):
            left, right, rule = brains[i].act(senses[i].read(t))
            power = PARTS["battery"][robots[i]["battery"]["part"]]["power"]
            d.ctrl[2 * i], d.ctrl[2 * i + 1] = left * power, right * power
            used[i][rule] = used[i].get(rule, 0) + TICK_MS
            ruling.append(rule)
        if t % FRAME_MS == 0:
            frames.append([t] + [[round(float(v), 5) for v in d.qpos[a:a + 7]] + [round(float(d.qpos[l]), 2), round(float(d.qpos[r]), 2), ruling[i]] for i, (a, l, r) in enumerate(qa)])
        for _ in range(TICK_MS // CHECK_MS):
            speed = float(np.linalg.norm(d.qvel[va[0]:va[0] + 3] - d.qvel[va[1]:va[1] + 3]))   # how fast they close in, before this step
            mujoco.mj_step(m, d, sub)
            t += CHECK_MS
            checks += 1
            out = [False, False]
            for k, (g1, g2) in enumerate(d.contact.geom):
                a, b = owner[g1], owner[g2]
                if a >= 0 and b >= 0:
                    touch = t if touch is None else touch
                    if t - last_contact > APART_MS and speed > 0.2:   # a new bump, for sparks and sound in the viewer
                        hits.append([t] + [round(float(v), 4) for v in d.contact.pos[k]] + [round(speed, 2)])
                    last_contact = t
                for g, o in ((g1, g2), (g2, g1)):
                    if owner[g] >= 0 and o == floor:
                        out[owner[g]] = True
            up = d.geom_xpos[wheels, 2].min(axis=1) - rest_z > 0.001   # both wheels more than 1 mm off the ring
            air = [air[0] + int(up[0]), air[1] + int(up[1])]
            if any(out):
                winner, reason = (-1, "both_out") if all(out) else (1 if out[0] else 0, "pushed_out" if touch is not None else "drove_out")
                break
        if not np.isfinite(d.qpos).all() or d.warning.number.any():
            raise RuntimeError(f"physics became unstable at {t} ms (seed {seed}, start {start})")
        at = np.concatenate([d.qpos[a:a + 2] for a, _, _ in qa])
        if still_at is None or np.abs(at - still_at).max() > 0.01:
            still_at, still_since = at, t
        elif t - still_since >= RULES["stuck_seconds"] * 1000 and winner is None:
            winner, reason = -1, "stuck"
    frames.append([t] + [[round(float(v), 5) for v in d.qpos[a:a + 7]] + [round(float(d.qpos[l]), 2), round(float(d.qpos[r]), 2), ruling[i]] for i, (a, l, r) in enumerate(qa)])
    names = [[x["name"] for x in r["brain"]["rules"]] + [r["brain"]["otherwise"]["name"]] for r in robots]
    return {
        "start": start, "seed": seed, "winner": -1 if winner is None else winner, "reason": reason, "ms": t, "first_touch_ms": touch,
        "lifted": [round(a / checks, 3) for a in air],
        "rule_ms": [{names[i][k]: v for k, v in sorted(u.items())} for i, u in enumerate(used)],
        "hits": hits,   # [ms, x, y, z, closing speed in m/s]
        "frames": frames,   # [ms, robot, robot], robot = x, y, z, quaternion w x y z, left and right wheel angle, brain rule
    }


def play_match(a, b, seed=0):
    """One round from each start position. Most rounds won takes the match."""
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31:
        raise ValueError("seed must be a whole number from 0 to 2147483647")
    robots = [a, b]
    for who, r in zip(("first robot", "second robot"), robots):
        c = check(r)
        if not c["ok"]:
            raise BadRobot(who, c["errors"])
    classes = [r.get("class", "sumo") for r in robots]
    if classes[0] != classes[1]:
        raise ValueError(f"a {classes[0]} robot can't fight a {classes[1]} robot")
    if classes[0] == "combat":
        from .combat import play   # imported here because combat builds on this file
        return play(robots, seed)
    rounds = [play_round(robots, s, seed * 10 + k) for k, s in enumerate(RULES["starts"])]
    won = [sum(r["winner"] == i for r in rounds) for i in (0, 1)]
    drawable = lambda r: [{k: s[k] for k in ("kind", "shape", "size", "pos", "pitch", "on")} for s in shapes(r)]
    return {
        "replay": 2, "engine": ENGINE, "mujoco": mujoco.__version__, "platform": f"{platform.system()}-{platform.machine()}",
        "parts_hash": digest(PARTS), "rules_hash": digest(RULES), "seed": seed,
        "ring": {k: RULES[f"ring_{k}"] for k in ("diameter", "border", "height")},
        "robots": [{"name": r["name"], "color": r.get("color", c), "hash": digest(r), "shapes": drawable(r),
                    "wheels": r["wheels"]["part"], "eyes": [[s["x"], s["y"], s.get("yaw", 0)] for s in r.get("sensors", []) if s["part"] == "distance"],
                    "rules": [x["name"] for x in r["brain"]["rules"]] + [r["brain"]["otherwise"]["name"]]} for r, c in zip(robots, ("#2f6bff", "#ffc800"))],
        "won": won, "winner": -1 if won[0] == won[1] else int(won[1] > won[0]), "rounds": rounds,
    }
