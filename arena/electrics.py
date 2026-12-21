"""Rules version 2: a robot's electronics behave like cheap real parts. Version 1 never uses this file.

Worked out once per brain tick (TICK_MS), in steady state: a small motor's electrical time constant is far below a tick, and the
physics already slows a motor down as it speeds up (back-EMF, in the actuator's bias). Each tick:

    volts on a motor   = duty x battery volts
    motor current      = (volts - ke x speed) / R(temperature), capped by the driver
    battery volts      = open-circuit volts(charge) - internal ohms x all currents
    torque             = kt x current, given to MuJoCo as an equivalent control value

Sensors read late and sometimes wrongly, commands reach the motors one tick late, and a battery that sags too far
restarts the chip. Electronics have their own random numbers, so nothing here changes what the rest of a round draws.
"""
import json
import math
from collections import deque
from pathlib import Path

import numpy as np

from . import PARTS

SPEC = json.loads((Path(__file__).parent / "electronics.json").read_text())
FAR, NEVER = 9999, 99999   # as in match.py


def open_volts(charge):
    pts = SPEC["battery"]["cell_volts"]
    for (c0, v0), (c1, v1) in zip(pts, pts[1:]):
        if charge <= c1:
            return SPEC["battery"]["cells"] * (v0 + (v1 - v0) * (charge - c0) / (c1 - c0))
    return SPEC["battery"]["cells"] * pts[-1][1]


def start_charge(seed):
    """The same for both robots in a round, so charge decides less than skill."""
    lo, hi = SPEC["battery"]["charge_at_start"]
    return float(np.random.default_rng([seed, 2]).uniform(lo, hi))


class Motor:
    """A DC motor described by the stall torque and no-load rpm it has at the rated volts."""

    def __init__(self, torque, rpm, amps_limit=None):
        v = SPEC["motors"]["rated_volts"]
        self.w0 = rpm * math.tau / 60
        self.ke = v / self.w0                     # volts per rad/s, the same number as kt in N m per amp
        self.ohms = self.ke * v / torque          # so that rated volts at standstill give the stall torque
        self.limit, self.temp = amps_limit, SPEC["motors"]["heat"]["room_c"]
        self.amps = 0.0

    def drive(self, duty, battery_volts, speed):
        """Returns the control value for the MuJoCo actuator (gain = stall torque, bias = -stall torque / w0)."""
        h = SPEC["motors"]["heat"]
        ohms = self.ohms * (1 + h["copper_per_kelvin"] * (self.temp - h["room_c"]))
        volts = duty * battery_volts
        amps = (volts - self.ke * speed) / ohms
        if self.limit is not None:
            amps = max(-self.limit, min(self.limit, amps))
        self.amps = amps
        # the actuator gives stall_torque x (c - speed / w0); this c makes it give kt x amps
        return (amps * self.ohms + self.ke * speed) / SPEC["motors"]["rated_volts"]

    def heat(self, seconds):
        h = SPEC["motors"]["heat"]
        ohms = self.ohms * (1 + h["copper_per_kelvin"] * (self.temp - h["room_c"]))
        self.temp += (self.amps ** 2 * ohms - h["watts_per_kelvin"] * (self.temp - h["room_c"])) * seconds / h["joules_per_kelvin"]


class Electrics:
    """One robot's battery, motors, chip and sensors during a round."""

    def __init__(self, robot, weapon, seed, i, tick_ms):
        b = SPEC["battery"]["parts"][robot["battery"]["part"]]
        m = PARTS["motors"][robot["motors"]]
        self.rng = np.random.default_rng([seed, i, 7])   # its own stream: version 1 draws exactly what it drew before
        self.tick, self.ohms, self.mah = tick_ms, b["ohms"], b["mah"]
        self.sensors = [(x["name"], x["part"]) for x in robot.get("sensors", [])]
        self.charge = start_charge(seed)
        self.volts = open_volts(self.charge)
        limit = SPEC["driver"]["amps_per_motor"]
        self.motors = {"left": Motor(m["stall_torque"], m["rpm"], limit), "right": Motor(m["stall_torque"], m["rpm"], limit)}
        self.weapon = weapon
        if weapon and weapon["kind"] == "spinner":
            self.motors["weapon"] = Motor(weapon["torque"], weapon["rpm"])
        self.waiting = deque()                    # commands on their way to the motors
        self.heard = deque()                      # sensor readings on their way to the brain
        self.down_until = -1                      # the chip is restarting until then
        self.log = {"lowest_volts": round(self.volts, 2), "start_charge": round(self.charge, 3), "hottest_c": SPEC["motors"]["heat"]["room_c"],
                    "limited_ms": 0, "restarts": 0}

    # what the brain is told
    def sense(self, t, seen):
        """seen: this tick's true sensor readings. Returns what the brain gets: late, a little noisy, sometimes wrong."""
        spec = SPEC["sensors"]
        fresh = dict(seen)
        for n, kind in self.sensors:
            if kind == "distance" and fresh[f"{n}.sees"]:
                if self.rng.random() < spec["distance"]["dropout"]:
                    fresh[f"{n}.mm"], fresh[f"{n}.sees"] = FAR, 0
                else:
                    fresh[f"{n}.mm"] = max(0.0, fresh[f"{n}.mm"] * (1 + spec["distance"]["noise"] * self.rng.normal()))
            elif kind == "edge" and fresh[f"{n}.white"] and self.rng.random() < spec["edge"]["miss"]:
                fresh[f"{n}.white"] = 0
        self.heard.append((t, fresh))
        while len(self.heard) > 1 and self.heard[1][0] <= t - 100:
            self.heard.popleft()
        out = dict(seen)
        for n, kind in self.sensors:
            wait = spec[kind]["delay_ms"]
            when, late = self.at(t - wait)
            for k in ((f"{n}.mm", f"{n}.sees") if kind == "distance" else (f"{n}.white",)):
                out[k] = late[k]
            out[f"{n}.ago_ms"] = min(NEVER, late[f"{n}.ago_ms"] + (t - when))
        return out

    def at(self, t):
        """The newest reading taken at or before t (the first one, early in a round)."""
        best = self.heard[0]
        for when, r in self.heard:
            if when <= t:
                best = (when, r)
        return best

    # what the motors get
    def command(self, t, wanted):
        """wanted: {part: duty -1..1} from the brain this tick. Returns the duty that reaches the motors now."""
        self.waiting.append((t, wanted))
        now = {}
        while self.waiting and self.waiting[0][0] <= t - SPEC["chip"]["command_delay_ms"]:
            now = self.waiting.popleft()[1]
        if not now:
            now = getattr(self, "last", {k: 0.0 for k in wanted})
        self.last = now
        if t < self.down_until:
            return {k: 0.0 for k in now}
        return now

    def drive(self, t, duty, speeds):
        """duty: {part: -1..1} reaching the motors, speeds: {part: rad/s}. Returns {part: control value} and updates the battery."""
        ctrl, amps = {}, SPEC["chip"]["amps"]
        for part, mot in self.motors.items():
            if part in duty:
                ctrl[part] = mot.drive(duty[part], self.volts, speeds.get(part, 0.0))
                amps += abs(duty[part] * mot.amps)            # the battery sees the motor current only while the driver is on
                if mot.limit is not None and abs(mot.amps) >= mot.limit - 1e-9:
                    self.log["limited_ms"] += self.tick
        if self.weapon and self.weapon["kind"] != "spinner" and "weapon" in duty:   # hammer and flipper: geared servos
            amps += abs(duty["weapon"]) * SPEC["weapon"][self.weapon["kind"]]["amps_at_full"]
            ctrl["weapon"] = duty["weapon"] * min(1.25, self.volts / SPEC["motors"]["rated_volts"])
        seconds = self.tick / 1000
        for mot in self.motors.values():
            mot.heat(seconds)
        self.charge = max(0.0, self.charge - amps * seconds / 3.6 / self.mah)
        self.volts = max(0.0, open_volts(self.charge) - amps * self.ohms)
        if self.volts < SPEC["chip"]["brownout_volts"] and t >= self.down_until:
            self.down_until = t + SPEC["chip"]["reboot_ms"]
            self.log["restarts"] += 1
        self.log["lowest_volts"] = round(min(self.log["lowest_volts"], self.volts), 2)
        self.log["hottest_c"] = round(max(self.log["hottest_c"], *(m.temp for m in self.motors.values())), 1)
        return ctrl

    def state(self):
        """For a training coach only, never for a brain."""
        return {"volts": self.volts, "charge": self.charge, "temps": {k: m.temp for k, m in self.motors.items()},
                "amps": {k: m.amps for k, m in self.motors.items()}, "restarting": self.down_until}
