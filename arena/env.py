"""The arena as a standard Gymnasium environment, so any training tool can practise in it. Needs `uv sync --group train`.

It plays the same round_steps as real matches, so a brain trained here behaves the same in a match.
One step is one decision of the network (every_ms). The reward is here, the judge (judge.py) never uses it.
"""
import gymnasium
import numpy as np

from . import COMBAT
from .brain import make_brain
from .combat import STEP, TICK_MS, round_steps, verdict
from .net import OUTPUTS, Inputs, clean, input_size
from .variants import variant

PRACTICE_SEEDS = 2**30   # practice uses seeds below this, the judge uses seeds from here up
REWARD = {"damage": 1.0, "win": 1.0, "win_on_time": 0.3, "loss": -1.0, "draw": -0.5, "per_second": -0.02}   # damage: for taking all health


class Hand:
    """Stands in for a brain and does what it is told."""
    weapon = False

    def __init__(self):
        self.move = (0.0, 0.0)

    def act(self, seen):
        return *self.move, 0


COACH = 39
ELECTRIC_COACH = 5   # with rules version 2: my battery volts, charge, both motor temperatures, and whether the chip is restarting


def truth(me, foe, t):
    """Where both robots really are, how they move and how damaged they are, seen from me."""
    d, out = me.d, []
    turn = d.xmat[me.body].reshape(3, 3)
    flat = np.array([turn[0, 0], turn[1, 0]]) / (np.hypot(turn[0, 0], turn[1, 0]) + 1e-6)
    mine = lambda v: [v[0] * flat[0] + v[1] * flat[1], v[1] * flat[0] - v[0] * flat[1], v[2]]
    away = d.qpos[foe.q:foe.q + 3] - d.qpos[me.q:me.q + 3]
    out += mine(away) + mine(-d.qpos[me.q:me.q + 3]) + [np.hypot(away[0], away[1]), t / 30000]
    for x in (me, foe):
        m = d.xmat[x.body].reshape(3, 3)
        out += mine(m[:, 0])[:2] + [m[2, 0], m[2, 2], d.qpos[x.q + 2] * 5]
        out += [v / 2 for v in mine(d.qvel[x.v:x.v + 3])] + [d.qvel[x.v + 5] / 20]
        out += [x.hp["body"] / x.full, x.ready(d, t), "left" in x.gone, "right" in x.gone, "weapon" in x.gone]
        out += [(t - x.moved_at) / 5000]
    out += [x.weapon["kind"] == k if x.weapon else False for x in (foe,) for k in ("flipper", "spinner", "hammer")][:1]
    return np.clip(np.array(out, np.float32), -1, 1)


class CombatEnv(gymnasium.Env):
    metadata = {"render_modes": []}

    def __init__(self, robot, opponents, every_ms=60, looks=3, variants=0.5, quick=False, coach=False, rules=1):
        """robot: the body to train. opponents: robot files to fight. variants: share of rounds against changed copies of them.
        quick: physics steps of 1 ms, over 3 times faster. Fights come out similar but not the same, so always check the result in real matches.
        coach: adds the true state of the fight behind the normal inputs. Only the part of a trainer that is thrown away afterwards may use it.
        rules: 1, or 2 for electronics that behave like real parts. Train for the rules version you will be scored in."""
        self.robot, self.opponents, self.every, self.looks, self.variants = robot, opponents, every_ms, looks, variants
        self.coach, self.rules = coach, rules
        self.observation_space = gymnasium.spaces.Box(-1, 1, (input_size(robot, looks) + (COACH + ELECTRIC_COACH * (rules == 2)) * coach,), np.float32)
        self.action_space = gymnasium.spaces.Box(-1, 1, (OUTPUTS,), np.float32)
        self.step_s = 0.001 if quick else STEP
        self.follow = False   # True: ignore the action and let the robot's own rules drive, for copying them

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        rng = self.np_random
        foe = self.opponents[rng.integers(len(self.opponents))]
        if rng.random() < self.variants:
            foe = variant(foe, rng)
        self.me, self.hand, self.foe = int(rng.integers(2)), Hand(), foe["name"]
        pair, brains = [self.robot, foe][::1 - 2 * self.me], [self.hand, None][::1 - 2 * self.me]
        self.inputs, self.teacher = Inputs(self.robot, self.looks), make_brain(self.robot, TICK_MS)
        self.round = round_steps(pair, COMBAT["starts"][rng.integers(3)], int(rng.integers(PRACTICE_SEEDS)), brains, self.step_s, self.rules)
        self.now = next(self.round)
        self.health = self.healths()
        return self.view(), {}

    def view(self):
        f = self.now[1]
        seen = self.inputs.look(f[self.me].seen)
        if not self.coach:
            return seen
        extra = []
        if self.rules == 2:
            e, room = f[self.me].elec.state(), 25
            extra = [e["volts"] / 8.4, e["charge"], (e["temps"]["left"] - room) / 60, (e["temps"]["right"] - room) / 60, float(self.now[0] < e["restarting"])]
        return np.concatenate([seen, truth(f[self.me], f[1 - self.me], self.now[0]), np.array(extra, np.float32)])

    def healths(self):
        f = self.now[1]
        return [f[i].hp["body"] / f[i].full for i in (self.me, 1 - self.me)]

    def step(self, action):
        act, taught, over = clean(action), [], False
        for _ in range(self.every // TICK_MS):
            left, right, _ = self.teacher.act(self.now[1][self.me].seen)
            taught.append([left, right, 1.0 if self.teacher.weapon else -1.0])
            do = taught[-1] if self.follow else act
            self.hand.move, self.hand.weapon = do[:2], do[2] > 0
            try:
                self.now = next(self.round)
            except StopIteration:
                over = True
                break
            if self.now[2] is not None:
                break
        _, f, winner, reason = self.now
        t = np.array(taught)
        self.inputs.did = clean([*t[:, :2].mean(axis=0), t[:, 2].max()]) if self.follow else act
        info, health = {"taught": clean([*t[:, :2].mean(axis=0), t[:, 2].max()])}, self.healths()
        reward = REWARD["damage"] * ((self.health[1] - health[1]) - (self.health[0] - health[0])) + REWARD["per_second"] * self.every / 1000
        self.health, ended = health, over or winner is not None
        if ended:
            winner, reason = verdict(f, winner, reason)
            self.round.close()
            won = 0 if winner < 0 else 1 if winner == self.me else -1
            reward += REWARD[{0: "draw", 1: "win_on_time" if reason == "decision" else "win", -1: "loss"}[won]]
            info |= {"won": won, "reason": reason, "opponent": self.foe}
            return np.zeros(self.observation_space.shape, np.float32), float(reward), True, False, info
        return self.view(), float(reward), False, False, info
