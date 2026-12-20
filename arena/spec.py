"""The robot file: checks one and reports every problem as {code, field, message}.

A robot file is data only. It never contains code to run, so a stranger's file is safe to load.
Coordinates: x forward, y left, origin at the middle of the chassis. Lengths in mm, angles in degrees.
"""
import math
import re

from . import COMBAT, PARTS, RULES
from .net import check_model

SCHEMA = 1
OPS = ("<", ">", "==")
KEYS = {"schema", "class", "name", "color", "chassis", "motors", "wheels", "battery", "front", "ballast", "sensors", "brain"}
CHANNELS = {"distance": ("sees", "mm", "ago_ms"), "edge": ("white", "ago_ms")}


class Check:
    def __init__(self):
        self.errors = []

    def add(self, code, field, message):
        self.errors.append({"code": code, "field": field, "message": message})

    def obj(self, v, field, required, optional=()):
        """True when v is an object with exactly the allowed keys."""
        if not isinstance(v, dict):
            self.add("wrong_type", field, "must be an object")
            return False
        for k in required:
            if k not in v:
                self.add("missing", f"{field}.{k}".lstrip("."), "is required")
        for k in v:
            if k not in required and k not in optional:
                self.add("unknown_field", f"{field}.{k}".lstrip(".")[:80], "is not a known field")
        return all(k in v for k in required)

    def num(self, v, field, lo, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not -1e300 < v < 1e300:   # also refuses nan, inf and huge whole numbers
            self.add("wrong_type", field, "must be a number")
            return False
        if not lo <= v <= hi:
            self.add("out_of_range", field, f"must be between {lo:g} and {hi:g}, got {v:g}")
            return False
        return True

    def part(self, v, field, kind):
        if not isinstance(v, str) or v not in PARTS[kind]:
            self.add("unknown_part", field, f"must be one of: {', '.join(PARTS[kind])}")
            return False
        return True

    def array(self, v, field, most):
        if not isinstance(v, list):
            self.add("wrong_type", field, "must be a list")
            return False
        if len(v) > most:
            self.add("too_many", field, f"can have at most {most}, got {len(v)}")
            return False
        return True


PLATE = 1.6   # thickness of steel fronts, mm


def front_reach(front):
    """How far the front part sticks out past the chassis."""
    return front["height"] / math.tan(math.radians(front["angle"])) if front["part"] == "wedge" else PLATE


def plate_length(front):
    return math.hypot(front["height"], front_reach(front)) if front["part"] == "wedge" else front["height"]


def weapon_reach(r):
    """How far a resting weapon sticks out past the chassis: (front, back)."""
    w, half = r["weapon"], r["chassis"]["length"] / 2
    p = COMBAT["weapons"][w["part"]]
    if w["part"] == "flipper":
        return p["reach"] + 1, 0
    if w["part"] == "spinner":
        return 2 * p["radius"] + 4, 0
    return 0, max(0, p["reach"] + 8 - (half - HAMMER_IN) - half)


HAMMER_IN = 24   # the hammer's axle sits this far behind the front edge, mm


def totals(r):
    """Cost, mass (g) and outside size (mm) of a robot file that has already passed the shape checks."""
    P, fx, c = PARTS, PARTS["fixed"], r["chassis"]
    area = 2 * (c["length"] * c["width"] + c["length"] * c["height"] + c["width"] * c["height"]) / 100
    mo, wh, ba = P["motors"][r["motors"]], P["wheels"][r["wheels"]["part"]], P["battery"][r["battery"]["part"]]
    cost = mo["cost"] + wh["cost"] + ba["cost"]
    mass = area * fx["chassis_mass_per_cm2"] + fx["electronics_mass"] + 2 * mo["mass"] + 2 * wh["mass"] + ba["mass"]
    length = c["length"]
    if r.get("front"):
        f = r["front"]
        cost += P["front"][f["part"]]["cost"]
        mass += plate_length(f) * c["width"] / 100 * P["front"][f["part"]]["mass_per_cm2"]
        length += front_reach(f)
    for b in r.get("ballast", []):
        cost += P["ballast"][b["part"]]["cost"]
        mass += P["ballast"][b["part"]]["mass"]
    for s in r.get("sensors", []):
        cost += P["sensors"][s["part"]]["cost"]
        mass += P["sensors"][s["part"]]["mass"]
    if r.get("class") == "combat":
        armor = COMBAT["armor"][r["armor"]]
        cost, mass = cost + armor["cost"], mass + armor["mass"]
        if r.get("weapon"):
            w = COMBAT["weapons"][r["weapon"]["part"]]
            cost, mass, length = cost + w["cost"], mass + w["mass"], length + sum(weapon_reach(r))
    return {"cost": cost, "mass": round(mass, 1), "length": round(length, 1), "width": round(c["width"] + 2 * (wh["width"] + 1), 1)}


def _brain(ck, brain, sensors, rules, weapon):
    if not ck.obj(brain, "brain", ("rules", "otherwise")):
        return
    fighter = rules is COMBAT
    known = {"time_ms"} | ({"me.health", "me.flipped", "me.still_ms", "me.quiet_ms"} if fighter else set()) | ({"weapon.ready"} if weapon else set()) | {f"{n}.{ch}" for n, p in sensors.items() for ch in CHANNELS[p]}

    def steps(v, field):
        v = v if isinstance(v, list) else [v]
        if not v:
            ck.add("missing", field, "needs at least one step")
        if ck.array(v, field, rules["max_steps_per_rule"]):
            for i, s in enumerate(v):
                f = f"{field}[{i}]"
                if ck.obj(s, f, ("left", "right"), ("ms", "weapon") if weapon else ("ms",)):
                    ck.num(s["left"], f + ".left", -1, 1)
                    ck.num(s["right"], f + ".right", -1, 1)
                    if "ms" in s:
                        ck.num(s["ms"], f + ".ms", 20, 5000)
                    if "weapon" in s:
                        ck.num(s["weapon"], f + ".weapon", 0, 1)

    if ck.array(brain["rules"], "brain.rules", rules["max_brain_rules"]):
        for i, rule in enumerate(brain["rules"]):
            f = f"brain.rules[{i}]"
            if not ck.obj(rule, f, ("name", "if", "do")):
                continue
            _name(ck, rule["name"], f + ".name")
            if ck.array(rule["if"], f + ".if", rules["max_conditions"]):
                for j, c in enumerate(rule["if"]):
                    g = f"{f}.if[{j}]"
                    if not (isinstance(c, list) and len(c) == 3):
                        ck.add("wrong_type", g, 'must look like ["eye.mm", "<", 200]')
                        continue
                    if not isinstance(c[0], str) or c[0] not in known:
                        ck.add("unknown_sensor", g, f"must read one of: {', '.join(sorted(known))}")
                    if c[1] not in OPS:
                        ck.add("wrong_type", g, f"comparison must be one of: {' '.join(OPS)}")
                    ck.num(c[2], g, -1e6, 1e6)
            steps(rule["do"], f + ".do")
    if ck.obj(brain["otherwise"], "brain.otherwise", ("name", "do")):
        _name(ck, brain["otherwise"]["name"], "brain.otherwise.name")
        steps(brain["otherwise"]["do"], "brain.otherwise.do")


def _name(ck, v, field):
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= 40 or not v.isprintable():
        ck.add("bad_name", field, "must be 1 to 40 printable characters")


def check(r):
    """Returns {"ok", "errors", "totals"}. totals is None until the file's shape is right."""
    ck = Check()
    fighter = isinstance(r, dict) and r.get("class") == "combat"
    rules, needs = COMBAT if fighter else RULES, ("schema", "name", "chassis", "motors", "wheels", "battery", "brain")
    if not ck.obj(r, "", needs + (("armor",) if fighter else ()), KEYS | ({"weapon"} if fighter else set())):
        return {"ok": False, "errors": ck.errors, "totals": None}
    if r["schema"] != SCHEMA or isinstance(r["schema"], bool):
        ck.add("bad_schema", "schema", f"must be {SCHEMA}")
    if r.get("class", "sumo") not in ("sumo", "combat"):
        ck.add("unknown_class", "class", "must be sumo or combat")
    _name(ck, r["name"], "name")
    if "color" in r and not (isinstance(r["color"], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", r["color"])):
        ck.add("bad_color", "color", "must look like #2f6bff")

    c, size_ok = r["chassis"], False
    if ck.obj(c, "chassis", ("length", "width", "height")):
        size_ok = all([ck.num(c[k], f"chassis.{k}", *rules["chassis"][k]) for k in ("length", "width", "height")])
    ck.part(r["motors"], "motors", "motors")
    w = r["wheels"]
    if ck.obj(w, "wheels", ("part", "axle_x")) and ck.part(w["part"], "wheels.part", "wheels") and size_ok:
        room = c["length"] / 2 - PARTS["wheels"][w["part"]]["radius"]
        ck.num(w["axle_x"], "wheels.axle_x", -room, room)
    boxes = []

    def inside(v, field, kind):
        if ck.obj(v, field, ("part", "x", "y")) and ck.part(v["part"], field + ".part", kind) and size_ok:
            sx, sy, _ = PARTS[kind][v["part"]]["size"]
            if all([ck.num(v[k], f"{field}.{k}", -(c[d] - s) / 2, (c[d] - s) / 2) if c[d] >= s else ck.add("does_not_fit", field, "is bigger than the chassis")
                    for k, d, s in (("x", "length", sx), ("y", "width", sy))]):
                for f2, x, y, ax, ay in boxes:
                    if abs(x - v["x"]) < (sx + ax) / 2 - 1e-6 and abs(y - v["y"]) < (sy + ay) / 2 - 1e-6:
                        ck.add("overlap", field, f"overlaps {f2}")
                boxes.append((field, v["x"], v["y"], sx, sy))

    inside(r["battery"], "battery", "battery")
    if ck.array(r.get("ballast", []), "ballast", rules["max_ballast"]):
        for i, b in enumerate(r.get("ballast", [])):
            inside(b, f"ballast[{i}]", "ballast")
    f = r.get("front")
    wedge = isinstance(f, dict) and f.get("part") == "wedge"
    if f is not None and ck.obj(f, "front", ("part", "height", "angle") if wedge else ("part", "height")):
        ck.part(f["part"], "front.part", "front")
        if wedge:
            ck.num(f["angle"], "front.angle", *rules["front"]["angle"])
        if ck.num(f["height"], "front.height", *rules["front"]["height"]) and size_ok and f["height"] > c["height"]:
            ck.add("out_of_range", "front.height", "can't be taller than the chassis")

    w = r.get("weapon")
    if fighter:
        if not isinstance(r["armor"], str) or r["armor"] not in COMBAT["armor"]:
            ck.add("unknown_part", "armor", f"must be one of: {', '.join(COMBAT['armor'])}")
        if w is not None and ck.obj(w, "weapon", ("part",)):
            if not isinstance(w["part"], str) or w["part"] not in COMBAT["weapons"]:
                ck.add("unknown_part", "weapon.part", f"must be one of: {', '.join(COMBAT['weapons'])}")
            elif w["part"] != "hammer" and f is not None:
                ck.add("overlap", "front", f"must be null, because the {w['part']} sits there")

    sensors = {}
    if ck.array(r.get("sensors", []), "sensors", rules["max_sensors"]):
        for i, s in enumerate(r.get("sensors", [])):
            g = f"sensors[{i}]"
            if not ck.obj(s, g, ("name", "part", "x", "y"), ("yaw",)) or not ck.part(s["part"], g + ".part", "sensors"):
                continue
            if not isinstance(s["name"], str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,19}", s["name"]):
                ck.add("bad_name", g + ".name", "must be lower-case letters, digits and _, at most 20")
            elif fighter and s["name"] in ("me", "weapon"):
                ck.add("bad_name", g + ".name", "me and weapon are taken in combat")
            elif s["name"] in sensors:
                ck.add("duplicate", g + ".name", f"{s['name']} is used twice")
            else:
                sensors[s["name"]] = s["part"]
            if size_ok:
                ck.num(s["x"], g + ".x", -c["length"] / 2, c["length"] / 2)
                ck.num(s["y"], g + ".y", -c["width"] / 2, c["width"] / 2)
            if "yaw" in s:
                ck.num(s["yaw"], g + ".yaw", -180, 180)
    if fighter and isinstance(r["brain"], dict) and "model" in r["brain"]:
        if ck.obj(r["brain"], "brain", ("model",)) and not ck.errors:   # the right size depends on the sensors, so those must be fine first
            check_model(ck, r["brain"]["model"], r)
    else:
        _brain(ck, r["brain"], sensors, rules, bool(w))
    if ck.errors:
        return {"ok": False, "errors": ck.errors, "totals": None}

    t = totals(r)
    for key, limit, code, unit in (("cost", "budget", "over_budget", "points"), ("mass", "max_mass", "too_heavy", "g"),
                                   ("length", "max_length", "too_long", "mm"), ("width", "max_width", "too_wide", "mm")):
        if t[key] > rules[limit]:
            ck.add(code, key, f"is {t[key]:g} {unit}, the limit is {rules[limit]}")
    return {"ok": not ck.errors, "errors": ck.errors, "totals": t}
