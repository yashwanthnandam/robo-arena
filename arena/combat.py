"""Robot combat: the sumo physics plus moving weapons, damage and parts that break off. TEST VERSION.

Damage is impact energy (contact force x closing speed), so steady pushing does nothing and hard hits do a lot.
A part that breaks is switched off on the robot, and a loose copy that was parked far away takes its place.
"""
import math

import mujoco
import numpy as np

from . import COMBAT, ENGINE, PARTS
from .brain import make_brain, rule_names
from .electrics import SPEC as ELECTRONICS, Electrics
from .model import CLEAR, G, MM, geom, num, shapes as body_shapes
from .spec import HAMMER_IN

STEP, TICK_MS, APART_MS = 0.00025, 20, 60   # smaller steps than sumo, because blades are fast
RING_R, RING_H = COMBAT["ring_diameter"] / 2 * MM, COMBAT["ring_height"] * MM
DMG, NEVER = COMBAT["damage"], 99999
LOOSE = ("left", "right", "weapon", "lid")
PARKED, HIDDEN = 4, 5   # shape groups: loose parts, and shapes of parts that broke off


def weapon(r):
    """The robot's weapon numbers plus where it turns (hinge in mm, axis, range in radians). None without one."""
    if not r.get("weapon"):
        return None
    kind = r["weapon"]["part"]
    p, c = COMBAT["weapons"][kind], r["chassis"]
    half, top = c["length"] / 2, CLEAR + c["height"]
    if kind == "flipper":
        return {**p, "kind": kind, "hinge": (half + 1, 0, min(top - 3, 20)), "axis": (0, -1, 0), "range": (0, 1.35)}
    if kind == "spinner":
        return {**p, "kind": kind, "hinge": (half + p["radius"] + 4, 0, p["radius"] + 4), "axis": (0, -1, 0), "range": None}
    return {**p, "kind": kind, "hinge": (half - HAMMER_IN, 0, top + 9), "axis": (0, 1, 0), "range": (0, 3.75)}


def shapes(r):
    """Shapes of a combat robot (mm, g). on: body, left, right or weapon."""
    out, w, c = body_shapes(r), weapon(r), r["chassis"]
    out[0]["mass"] += COMBAT["armor"][r["armor"]]["mass"]
    if not w:
        return out
    x, _, z = w["hinge"]

    def add(kind, shape, size, pos, mass, pitch=0.0, on="weapon", solid=True, grip=0.3):
        out.append(dict(kind=kind, shape=shape, size=size, pos=pos, mass=mass, pitch=pitch, grip=grip, solid=solid, on=on))

    if w["kind"] == "flipper":
        drop = z - 1.8
        slant = math.hypot(w["reach"], drop)
        add("flipper", "box", (slant, c["width"] - 6, 2.4), (x + w["reach"] / 2, 0, z - drop / 2), w["mass"], math.degrees(math.atan2(drop, w["reach"])), grip=0.15)
    elif w["kind"] == "spinner":
        R = w["radius"]
        add("blade", "box", (2 * R, 14, 10), (x, 0, z), w["mass"] * 0.55)
        add("disc", "wheel", (R * 0.72, 9), (x, 0, z), w["mass"] * 0.35)
        for side in (1, -1):   # the arms that hold the blade; they don't turn
            add("arm", "box", (w["radius"] + 8, 4, 8), (x - w["radius"] / 2 - 2, side * 13, z), w["mass"] * 0.05, on="body")
    else:
        reach = w["reach"]
        add("shaft", "box", (reach, 7, 5), (x - reach / 2, 0, z), w["mass"] * 0.2, solid=False)
        add("head", "box", (15, 30, 17), (x - reach, 0, z), w["mass"] * 0.8)
    return out


def xml(robots, poses, step=STEP, wide=1.0):
    """wide: how far past the rated volts a motor may be driven (rules version 2, where a full battery gives more)."""
    bodies, motors, walls = [], [], []
    for i, (r, (x, y, yaw)) in enumerate(zip(robots, poses)):
        sh, w, parts = shapes(r), weapon(r), []
        fast = ' solref="0.001 1" priority="1"'
        text = lambda s, at, group, name="": f'<geom {name}{" ".join(geom(s, group, at))}{fast if s["on"] == "weapon" else ""}/>'
        for side in ("left", "right"):
            s = next(s for s in sh if s["on"] == side)
            at, q = s["pos"], f'quat="{num(math.sqrt(.5), math.sqrt(.5), 0, 0)}"'
            parts.append(f'<body name="r{i}_{side}" pos="{num(*[v * MM for v in at])}"><joint name="r{i}_{side}" type="hinge" axis="0 1 0" armature="0.000004"/>'
                         f'<geom name="r{i}_{side}" {geom(s, i + 1)[0]} {q}/></body>')
            bodies.append(loose(i, side, f'<geom {geom(s, PARKED)[0]} {q}/>'))
        if w:
            limit = f'range="{num(*w["range"])}" limited="true" damping="0.0004"' if w["range"] else 'damping="0.000001"'
            mine = [s for s in sh if s["on"] == "weapon"]
            turn = lambda s, g: text(s, w["hinge"], g) if s["shape"] != "wheel" else f'<geom {geom(s, g)[0]} quat="{num(math.sqrt(.5), math.sqrt(.5), 0, 0)}"{fast}/>'
            parts.append(f'<body name="r{i}_weapon" pos="{num(*[v * MM for v in w["hinge"]])}"><joint name="r{i}_weapon" type="hinge" axis="{num(*w["axis"])}" {limit} armature="0.000001"/>'
                         + "".join(turn(s, i + 1) for s in mine) + "</body>")
            bodies.append(loose(i, "weapon", "".join(turn(s, PARKED) for s in mine)))
        c = r["chassis"]
        bodies.append(loose(i, "lid", f'<geom type="box" size="{num((c["length"] / 2 - 5) * MM, (c["width"] / 2 - 5) * MM, MM)}" mass="{num(8 * G)}" friction="0.4 0.0005 0.00001" group="{PARKED}"/>'))
        fixed = "".join(text(s, (0, 0, 0), i + 1) for s in sh if s["on"] == "body")
        bodies.append(f'<body name="r{i}" pos="{num(x, y, RING_H)}" quat="{num(math.cos(yaw / 2), 0, 0, math.sin(yaw / 2))}"><freejoint name="r{i}"/>{fixed}{"".join(parts)}</body>')
        m = PARTS["motors"][r["motors"]]
        dc = lambda joint, torque, rpm: (f'<general name="{joint}" joint="{joint}" ctrlrange="{num(-wide, wide)}" forcerange="{num(-torque * wide, torque * wide)}" gainprm="{num(torque)}" '
                                         f'biastype="affine" biasprm="{num(0, 0, -torque / (rpm * math.tau / 60))}"/>')
        motors += [dc(f"r{i}_{side}", m["stall_torque"], m["rpm"]) for side in ("left", "right")]
        if w and w["kind"] == "spinner":
            motors.append(dc(f"r{i}_weapon", w["torque"], w["rpm"]))
        elif w:
            motors.append(f'<general name="r{i}_weapon" joint="r{i}_weapon" ctrlrange="{num(-wide, wide)}" gainprm="{num(w["torque"])}"/>')
    n, rim = 40, COMBAT["rim_height"] * MM
    for k in range(n):   # the low rim: nobody can be pushed over it, only thrown
        a, at = k / n * math.tau, RING_R - 0.006
        walls.append(f'<geom type="box" size="0.006 {num(at * math.tan(math.pi / n) + 0.001)} {num(rim / 2)}" pos="{num(at * math.cos(a), at * math.sin(a), RING_H + rim / 2)}" quat="{num(math.cos(a / 2), 0, 0, math.sin(a / 2))}" friction="0.2 0.0005 0.00001"/>')
    n, wall = 16, COMBAT["wall_radius"] * MM
    for k in range(n):   # a tall clear wall, so nothing leaves the arena
        a = k / n * math.tau
        walls.append(f'<geom type="box" size="0.01 {num(wall * math.tan(math.pi / n) + 0.01)} 0.6" pos="{num(wall * math.cos(a), wall * math.sin(a), 0.6)}" quat="{num(math.cos(a / 2), 0, 0, math.sin(a / 2))}" friction="0.2 0.0005 0.00001"/>')
    return f'''<mujoco><compiler angle="radian"/><option timestep="{step}" integrator="implicitfast" cone="elliptic" impratio="10"/>
<default><geom condim="3" solref="0.004 1" solimp="0.95 0.99 0.0005"/></default>
<worldbody><geom name="floor" type="plane" size="2 2 0.1" friction="0.4 0.001 0.0001"/>
<geom name="ring" type="cylinder" size="{num(RING_R, RING_H / 2)}" pos="0 0 {num(RING_H / 2)}" friction="0.05 0.0001 0.00001"/>
{"".join(walls)}{"".join(bodies)}</worldbody><actuator>{"".join(motors)}</actuator></mujoco>'''


def loose(i, part, geoms):
    """A spare copy of a part. It floats outside the arena, costing almost nothing, until the real one breaks off."""
    return f'<body name="loose{i}_{part}" pos="{num(3 + i, LOOSE.index(part) * 0.4, 0.5)}" gravcomp="1"><freejoint name="loose{i}_{part}"/>{geoms}</body>'


def start_poses(kind, rng):
    side = 1 if rng.random() < 0.5 else -1
    gap, yaw = {"front": (0.27, 0.0), "side": (0.24, side * math.pi / 2), "back": (0.2, math.pi)}[kind]
    return [(gap * math.cos(a) + rng.uniform(-0.02, 0.02), gap * math.sin(a) + rng.uniform(-0.02, 0.02), a + math.pi + yaw + rng.uniform(-0.2, 0.2)) for a in (math.pi, 0.0)]


class Fighter:
    """One robot during a round: its brain, its health and its weapon."""

    def __init__(self, i, robot, m, brain=None, elec=None):
        self.i, self.robot, self.m, self.brain, self.seen = i, robot, m, brain or make_brain(robot, TICK_MS), None
        self.elec = elec   # rules version 2: battery, motors, chip and sensors behave like real parts
        self.full = COMBAT["armor"][robot["armor"]]["health"]
        self.weapon = weapon(robot)
        self.hp = {"body": self.full, "left": DMG["wheel_health"], "right": DMG["wheel_health"], **({"weapon": self.weapon["health"]} if self.weapon else {})}
        self.gone, self.fired, self.rule, self.power = set(), -NEVER, 0, PARTS["battery"][robot["battery"]["part"]]["power"]
        self.joint = {p: m.joint(f"r{i}_{p}") for p in self.hp if p != "body"}
        self.motor = {p: m.actuator(f"r{i}_{p}").id for p in self.joint}
        self.body, self.q, self.v = m.body(f"r{i}").id, m.joint(f"r{i}").qposadr[0], m.joint(f"r{i}").dofadr[0]
        self.moved_at, self.place, self.last_hit, self.used = 0, None, 0, {}

    def flipped(self, d):
        return d.xmat[self.body][8] < 0

    def ready(self, d, t):
        w = self.weapon
        if not w or "weapon" in self.gone:
            return False
        if w["kind"] == "spinner":
            return d.qvel[self.joint["weapon"].dofadr[0]] > 0.7 * w["rpm"] * math.tau / 60
        return t - self.fired >= w["recharge_ms"] and self.home(d)

    def home(self, d):
        return abs(d.qpos[self.joint["weapon"].qposadr[0]]) < 0.3

    def look(self, d, t, seen):
        """seen: from the sensors. Adds what a robot knows about itself."""
        self.seen = seen | {"me.health": 100 * self.hp["body"] / self.full, "me.flipped": int(self.flipped(d)), "me.still_ms": t - self.moved_at, "me.quiet_ms": t - self.last_hit, "weapon.ready": int(self.ready(d, t))}

    def act(self, d, t):
        seen = self.seen
        left, right, self.rule = self.brain.act(seen)
        self.used[self.rule] = self.used.get(self.rule, 0) + TICK_MS
        k = -self.power if seen["me.flipped"] else self.power   # upside down, the wheels must turn the other way
        if self.elec:
            k = -1 if seen["me.flipped"] else 1   # the battery decides the power now
        want = {}
        for side, v in (("left", left), ("right", right)):
            want[side] = 0 if side in self.gone else v * k
        if self.weapon and "weapon" not in self.gone:
            if self.weapon["kind"] == "spinner":
                want["weapon"] = float(self.brain.weapon)
            else:
                if self.brain.weapon and seen["weapon.ready"]:
                    self.fired = t
                want["weapon"] = 1 if t - self.fired < self.weapon["fire_ms"] else -self.weapon["hold" if self.home(d) else "return"]   # hold gently: pushing hard would lift its own wheels
        if self.elec:
            duty = self.elec.command(t, want)
            want = self.elec.drive(t, duty, {p: float(d.qvel[self.joint[p].dofadr[0]]) for p in duty if p in self.joint})
            want = {p: 0.0 if p in self.gone else v for p, v in want.items()}
        for part, v in want.items():
            d.ctrl[self.motor[part]] = v

    def stop(self, d):
        for part, motor in self.motor.items():
            d.ctrl[motor] = 0

    def angle(self, d, part):
        return round(float(d.qpos[self.joint[part].qposadr[0]]), 2) if part in self.joint else 0


def play_round(robots, start, seed, rules=1):
    steps = round_steps(robots, start, seed, rules=rules)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def verdict(f, winner, reason):
    """Who won. winner is None when time ran out."""
    if winner is None or (winner < 0 and reason == "counted_out"):   # nobody finished it: the healthier robot wins
        left = [x.hp["body"] / x.full for x in f]
        return (-1 if abs(left[0] - left[1]) < 0.03 else int(left[1] > left[0])), "decision"
    return winner, reason


def round_steps(robots, start, seed, brains=(None, None), step=STEP, rules=1):
    """One round, pausing every TICK_MS after the robots have looked and before they act, so a training tool can step in.

    Yields (ms, [Fighter, Fighter], winner or None, reason) and returns the finished round.
    brains: an object to use in place of a robot's own brain. step: bigger physics steps are faster and less exact, for practice only.
    rules: 1, or 2 for electronics that behave like real parts (electrics.py).
    """
    if rules not in (1, 2):
        raise ValueError("rules must be 1 or 2")
    from .match import Senses   # match imports this file, so this waits until it is needed
    rng = np.random.default_rng(seed)
    v2 = rules == 2
    m = mujoco.MjModel.from_xml_string(xml(robots, start_poses(start, rng), step, 1.6 if v2 else 1.0))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    f = [Fighter(i, r, m, b, Electrics(r, weapon(r), seed, i, TICK_MS) if v2 else None) for i, (r, b) in enumerate(zip(robots, brains))]
    for x in f:
        x.d = d   # for a training coach, never for a brain
    senses = [Senses(i, robots[i], m, d, np.random.default_rng([seed, i]), (RING_R, RING_H), ELECTRONICS["sensors"]["distance"]["spread"] if v2 else None) for i in (0, 1)]
    floor, ring = m.geom("floor").id, m.geom("ring").id
    group = np.array(m.geom_group)
    owner = np.where((group == 1) | (group == 2), group - 1, -1)
    names = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "" for b in m.geom_bodyid]
    kinds = [{"left": "wheel", "right": "wheel", "weapon": "weapon"}.get(n.split("_")[-1], "body") for n in names]
    part = [n.split("_")[-1] if k != "body" else "body" for n, k in zip(names, kinds)]
    for i, r in enumerate(robots):   # steel fronts shrug off most of a hit
        fixed = [g for g in range(m.ngeom) if m.geom_bodyid[g] == f[i].body]
        for g, s in zip(fixed, (s for s in shapes(r) if s["on"] == "body")):
            if s["kind"] in ("wedge", "skirt"):
                kinds[g] = "front"
    takes = {"body": 1, "wheel": 1, "front": DMG["steel_front_takes"], "weapon": DMG["weapon_takes"]}
    gives = [{"weapon": f[o].weapon["bite"] if o >= 0 and f[o].weapon else 0}.get(k, DMG["ram"]) if k != "wheel" else 0.1 for k, o in zip(kinds, owner)]
    frames, hits, breaks, health, open_hit, last_bump = [], [], [], [[0, 100, 100]], None, -NEVER
    touch, winner, reason, stop_at, t, sub = None, None, None, None, 0, round(0.001 / step)
    hurt_by = [{}, {}]   # what cost each robot its health
    force, vel = np.zeros(6), [np.zeros(6), np.zeros(6)]
    end, top = COMBAT["round_seconds"] * 1000, [0.0, 0.0]   # top: highest speed and height seen, for checking the physics

    def speed_at(g, p, v):
        b = m.geom_bodyid[g]
        if b == 0:
            return np.zeros(3)
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, b, v, 0)
        w, r = v[:3], p - d.xpos[b]
        return np.array([v[3] + w[1] * r[2] - w[2] * r[1], v[4] + w[2] * r[0] - w[0] * r[2], v[5] + w[0] * r[1] - w[1] * r[0]])

    def snap():
        # one line per robot: x y z, quaternion, left, right, rule, weapon angle. Then the loose parts.
        pose = lambda q: [round(float(v), 4) for v in d.qpos[q:q + 7]]
        frames.append([t] + [pose(x.q) + [x.angle(d, "left"), x.angle(d, "right"), x.rule, x.angle(d, "weapon")] for x in f]
                      + [[[i, LOOSE.index(p)] + pose(m.joint(f"loose{i}_{p}").qposadr[0]) for _, i, p in breaks]])

    def break_off(i, p):
        x = f[i]
        breaks.append([t, i, p])
        src, joint = (x.body if p == "lid" else m.body(f"r{i}_{p}").id), m.joint(f"loose{i}_{p}")
        q, v = joint.qposadr[0], joint.dofadr[0]
        pos, up = d.xpos[src].copy(), d.xmat[src].reshape(3, 3)[:, 2]
        if p == "lid":
            pos += up * (CLEAR + robots[i]["chassis"]["height"] + 2) * MM
        else:
            for g in range(m.ngeom):
                if m.geom_bodyid[g] == src:
                    m.geom_contype[g] = m.geom_conaffinity[g] = 0
                    m.geom_group[g], owner[g] = HIDDEN, -1
        m.body_gravcomp[m.body(f"loose{i}_{p}").id] = 0   # now it can fall
        d.qpos[q:q + 3], d.qpos[q + 3:q + 7] = pos, d.xquat[src]
        a = rng.uniform(0, math.tau)
        d.qvel[v:v + 3] = d.qvel[x.v:x.v + 3] + [0.5 * math.cos(a), 0.5 * math.sin(a), rng.uniform(1.0, 1.8)]
        d.qvel[v + 3:v + 6] = rng.uniform(-18, 18, 3)

    def hurt(i, p, amount, why):
        x = f[i]
        if p in x.gone:
            return
        if t >= DMG["late_after_ms"]:   # sudden death, so rounds don't drag on
            amount *= DMG["late_times"]
        hurt_by[i][why] = hurt_by[i].get(why, 0) + amount
        x.hp[p] = max(0.0, x.hp[p] - amount)
        if p in ("left", "right"):
            x.hp["body"] = max(0.0, x.hp["body"] - amount * DMG["wheel_to_body"])
        if p != "body" and x.hp[p] == 0:
            x.gone.add(p)   # at once, so it can only break one time
            broken.append((i, p))
        if "lid" not in x.gone and x.hp["body"] < DMG["lid_off_below"] * x.full:
            x.gone.add("lid")
            broken.append((i, "lid"))

    while t < end:
        if t % TICK_MS == 0:
            for x, s in zip(f, senses):
                x.seen = None
                if stop_at is None or winner == x.i:
                    x.look(d, t, x.elec.sense(t, s.read(t)) if x.elec else s.read(t))
            yield t, f, winner, reason
            for x in f:
                x.stop(d) if x.seen is None else x.act(d, t)
            # a frame every 40 ms, or every 20 ms when something fast is going on
            quick = last_bump > t - 250 or any(t - x.fired < 300 or d.qpos[x.q + 2] > 0.06 for x in f) or (breaks and t - breaks[-1][0] < 900)
            if t % 40 == 0 or quick:
                snap()
        broken = []
        for _ in range(sub):
            mujoco.mj_step(m, d)
            if not d.ncon:
                continue
            pairs = d.contact.geom
            who = owner[pairs]
            for k in np.nonzero((who[:, 0] != who[:, 1]) & (who.max(axis=1) >= 0))[0]:
                (g1, g2), (a, b) = pairs[k].tolist(), who[k].tolist()
                clash = a >= 0 and b >= 0
                if not clash and kinds[g1 if a >= 0 else g2] != "body":
                    continue   # wheels and weapons touching the ring are normal
                con = d.contact[k]
                normal, p = con.frame[:3], con.pos
                closing = float(np.dot(speed_at(g1, p, vel[0]) - speed_at(g2, p, vel[1]), normal))
                if closing < 0.15:
                    continue
                mujoco.mj_contactForce(m, d, k, force)
                joules = force[0] * closing * step
                if clash:
                    for g, o, other in ((g1, a, g2), (g2, b, g1)):
                        hurt(o, part[g], joules * DMG["per_joule"] * gives[other] * takes[kinds[g]], "weapon" if kinds[other] == "weapon" else "ram")
                    if open_hit is None or t - last_bump > APART_MS:
                        open_hit = [t] + [round(float(v), 4) for v in p] + [0.0]
                        hits.append(open_hit)
                    open_hit[4] += joules
                    if open_hit[4] > 0.01:
                        f[0].last_hit = f[1].last_hit = t
                    last_bump = t
                elif joules > 0:
                    o = max(a, b)
                    hurt(o, "body", joules * DMG["per_joule"] * DMG["landing"], "landing")
        t += 1
        for i, p in broken:
            break_off(i, p)
        if t % 5 == 0:
            now = [round(100 * x.hp["body"] / x.full) for x in f]
            if now != health[-1][1:]:
                health.append([t] + now)
            out = [False, False]
            for (g1, g2), (a, b) in zip(d.contact.geom, owner[d.contact.geom]) if d.ncon else ():
                if a >= 0 and b >= 0:
                    touch = t if touch is None else touch
                for o, g, other in ((a, g1, g2), (b, g2, g1)):
                    if o >= 0 and other == floor and kinds[g] != "weapon":
                        out[o] = True
            for x in f:
                at, quat = d.qpos[x.q:x.q + 2].copy(), d.xmat[x.body][:2].copy()
                top = [max(top[0], float(np.linalg.norm(d.qvel[x.v:x.v + 3]))), max(top[1], float(d.qpos[x.q + 2]))]
                if x.place is None or np.abs(at - x.place[0]).max() > 0.012 or np.abs(quat - x.place[1]).max() > 0.3:
                    x.place, x.moved_at = (at, quat), t
            if stop_at is None:
                dead, still = [x.hp["body"] <= 0 for x in f], [t - x.moved_at >= COMBAT["count_out_seconds"] * 1000 for x in f]
                for lost, why in ((dead, "knocked_out"), (out, "thrown_out" if touch is not None else "drove_out"), (still, "counted_out")):
                    if any(lost) and winner is None:
                        winner, reason = (-1, why) if all(lost) else (int(lost[0]), why)
                if winner is not None:
                    stop_at, end = t, t + COMBAT["after_ms"]
            if not np.isfinite(d.qpos).all() or d.warning.number.any():
                raise RuntimeError(f"physics became unstable at {t} ms (seed {seed}, start {start})")
    snap()
    winner, reason = verdict(f, winner, reason)
    for h in hits:
        h[4] = round(min(1.6, 1.3 * math.sqrt(h[4])), 2)   # same scale as sumo, where it is the closing speed
    title = lambda x, k: rule_names(x.robot)[k]
    return {"start": start, "seed": seed, "rule_ms": [{title(x, k): v for k, v in sorted(x.used.items())} for x in f], "winner": winner, "reason": reason, "ms": t, "decided_ms": stop_at or t, "first_touch_ms": touch,
            "health": health, "hurt_by": [{k: round(v, 1) for k, v in h.items()} for h in hurt_by], "breaks": breaks, "top": [round(v, 2) for v in top], "hits": [h for h in hits if h[4] > 0.12], "frames": frames,
            **({"rules": 2, "electrics": [x.elec.log for x in f]} if v2 else {})}


def play(robots, seed):
    from .match import digest
    rounds = [play_round(robots, s, seed * 10 + k) for k, s in enumerate(COMBAT["starts"])]
    won = [sum(r["winner"] == i for r in rounds) for i in (0, 1)]
    draw = lambda r: [{k: s[k] for k in ("kind", "shape", "size", "pos", "pitch", "on")} for s in shapes(r)]
    return {
        "replay": 2, "class": "combat", "engine": ENGINE, "mujoco": mujoco.__version__, "combat_hash": digest(COMBAT), "parts_hash": digest(PARTS), "seed": seed,
        "ring": {**{k: COMBAT[f"ring_{k}"] for k in ("diameter", "border", "height")}, "rim": COMBAT["rim_height"]},
        "robots": [{"name": r["name"], "color": r.get("color", c), "hash": digest(r), "shapes": draw(r), "weapon": weapon(r), "armor": r["armor"], "wheels": r["wheels"]["part"],
                    "eyes": [[s["x"], s["y"], s.get("yaw", 0)] for s in r.get("sensors", []) if s["part"] == "distance"],
                    "rules": rule_names(r)} for r, c in zip(robots, ("#2f6bff", "#ffc800"))],
        "won": won, "winner": -1 if won[0] == won[1] else int(won[1] > won[0]), "rounds": rounds,
    }
