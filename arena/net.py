"""A trained brain: a small neural network kept in the robot file as plain numbers, never as code.

    "brain": {"model": {"every_ms": 60, "looks": 3, "hidden": [64, 64], "weights": "<base64>"}}

It reads only what a rule brain can read. Every every_ms it gets its last `looks` readings plus its last action,
and answers three numbers from -1 to 1: left wheel, right wheel, weapon (above 0 means use it).
weights: little-endian float32 in base64, layer by layer, each layer's matrix (outputs x inputs, row by row) and then its
biases. Hidden layers use tanh. Any training tool can write this.
"""
import base64
import binascii
import math

import numpy as np

from . import COMBAT, PARTS

LIMITS = COMBAT["model_brain"]
OUTPUTS = 3
MOVES = ("Model: forward", "Model: back up", "Model: turn left", "Model: turn right", "Model: wait", "Model: fire")


def reading_names(robot):
    """What one look is made of, in order."""
    out = []
    for s in robot.get("sensors", []):
        out += [f"{s['name']}.{k}" for k in (("sees", "near", "recent") if s["part"] == "distance" else ("white", "recent"))]
    return out + ["me.health", "me.flipped", "me.still", "me.quiet", "time"] + (["weapon.ready"] if robot.get("weapon") else [])


def input_size(robot, looks):
    return looks * len(reading_names(robot)) + OUTPUTS


def clean(action):
    """The exact action the robot gets: inside -1..1 and rounded, so tiny number differences between tools don't matter."""
    return [round(min(1.0, max(-1.0, float(a))), 2) + 0.0 for a in action]


class Inputs:
    """Turns what a robot sees into the network's inputs. Training and matches both use this, so they can't drift apart."""

    def __init__(self, robot, looks):
        self.sensors = [(s["name"], s["part"]) for s in robot.get("sensors", [])]
        self.armed, self.size = bool(robot.get("weapon")), len(reading_names(robot))
        self.range, self.end = PARTS["sensors"]["distance"]["range"], COMBAT["round_seconds"] * 1000
        self.seen, self.did = np.zeros((looks, self.size), np.float32), [0.0] * OUTPUTS

    def look(self, seen):
        now = []
        for n, part in self.sensors:
            recent = math.exp(-seen[f"{n}.ago_ms"] / 500)
            now += [seen[f"{n}.sees"], 1 - min(seen[f"{n}.mm"], self.range) / self.range, recent] if part == "distance" else [seen[f"{n}.white"], recent]
        now += [seen["me.health"] / 100, seen["me.flipped"], min(seen["me.still_ms"], 3000) / 3000, min(seen["me.quiet_ms"], 5000) / 5000, seen["time_ms"] / self.end]
        self.seen = np.vstack([np.array(now + ([seen["weapon.ready"]] if self.armed else []), np.float32), self.seen[:-1]])   # newest first
        return np.concatenate([self.seen.ravel(), np.array(self.did, np.float32)])


def unpack(robot):
    """[(matrix, biases), ...] from a checked robot file."""
    b = robot["brain"]["model"]
    sizes, flat, out, at = [input_size(robot, b["looks"])] + b["hidden"] + [OUTPUTS], np.frombuffer(base64.b64decode(b["weights"]), "<f4"), [], 0
    for n, k in zip(sizes, sizes[1:]):
        out.append((flat[at:at + n * k].reshape(k, n).astype(np.float32), flat[at + n * k:at + n * k + k].astype(np.float32)))
        at += n * k + k
    return out


def pack(layers):
    """The other way round, for training tools: text for "weights"."""
    return base64.b64encode(b"".join(np.asarray(a, "<f4").tobytes() for layer in layers for a in layer)).decode()


def weight_count(robot, looks, hidden):
    sizes = [input_size(robot, looks)] + hidden + [OUTPUTS]
    return sum((n + 1) * k for n, k in zip(sizes, sizes[1:]))


class Net:
    """Same job as Brain in brain.py, but the answer comes from the network."""

    def __init__(self, robot, tick_ms):
        b = robot["brain"]["model"]
        self.layers, self.inputs = unpack(robot), Inputs(robot, b["looks"])
        self.every, self.tick, self.wait_ms, self.weapon, self.fires = b["every_ms"], tick_ms, 0, False, (robot.get("weapon") or {}).get("part") in ("flipper", "hammer")

    def answer(self, x):
        for a, b in self.layers[:-1]:
            x = np.tanh(a @ x + b)
        a, b = self.layers[-1]
        return a @ x + b

    def act(self, seen):
        if self.wait_ms <= 0:
            self.inputs.did = clean(self.answer(self.inputs.look(seen)))
            self.wait_ms = self.every
        self.wait_ms -= self.tick
        left, right, weapon = self.inputs.did
        self.weapon = weapon > 0
        return left, right, move_name(left, right, self.weapon and self.fires and seen["weapon.ready"])


def move_name(left, right, fire):
    """Which of MOVES this is, for the viewer and the reports."""
    if fire:
        return 5
    if max(abs(left), abs(right)) < 0.15:
        return 4
    if abs(left - right) > 0.5:
        return 2 if right > left else 3
    return 0 if left + right > 0 else 1


def check_model(ck, b, robot):
    """Adds every problem of a model brain to ck (see spec.py). robot has already passed the other checks."""
    f = "brain.model"
    if not ck.obj(b, f, ("every_ms", "looks", "hidden", "weights")):
        return
    whole = lambda v, g, lo, hi: ck.num(v, g, lo, hi) and (v == int(v) and isinstance(v, int) or ck.add("wrong_type", g, "must be a whole number") or False)
    ok = whole(b["every_ms"], f + ".every_ms", *LIMITS["every_ms"])
    if ok and b["every_ms"] % 20:
        ck.add("out_of_range", f + ".every_ms", "must be a multiple of 20")
    ok = whole(b["looks"], f + ".looks", *LIMITS["looks"])
    if not ck.array(b["hidden"], f + ".hidden", LIMITS["max_layers"]):
        return
    ok = all([whole(n, f"{f}.hidden[{i}]", 1, LIMITS["max_width"]) for i, n in enumerate(b["hidden"])]) and ok
    if not isinstance(b["weights"], str):
        ck.add("wrong_type", f + ".weights", "must be base64 text")
    elif ok:
        need = weight_count(robot, b["looks"], b["hidden"])
        if len(b["weights"]) != (need * 4 + 2) // 3 * 4:   # checked first, so a huge text is never decoded
            ck.add("wrong_size", f + ".weights", f"must hold {need} numbers for this robot's sensors, looks and hidden layers")
            return
        try:
            flat = np.frombuffer(base64.b64decode(b["weights"], validate=True), "<f4")
        except (binascii.Error, ValueError):
            ck.add("wrong_type", f + ".weights", "must be base64 text of float32 numbers")
            return
        if len(flat) != need or not np.isfinite(flat).all() or np.abs(flat).max() > 1000:
            ck.add("out_of_range", f + ".weights", f"must be {need} numbers between -1000 and 1000")
