"""Trains a brain for a combat robot: first it copies the robot's own rules, then it practises and keeps its best version.

Practice uses quick physics. Every check uses the exact physics of real matches. Some of what is learned only works in quick
physics, so finish with a second run:  --start garage/thor-brain.json --exact --steps 1000000 --rate 0.0002

    uv sync --group train
    uv run --group train python tools/train.py combat_robots/thor.json --steps 3000000 --out garage/thor-brain.json

PPO from stable-baselines3 is used as it is. Any other tool that speaks Gymnasium works with arena/env.py too.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.policies import ActorCriticPolicy
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from arena.env import CombatEnv
from arena.judge import judge
from arena.net import input_size, pack, unpack
from arena.spec import check

ROOT = Path(__file__).resolve().parent.parent
EVERY_MS, LOOKS, HIDDEN = 60, 3, [64, 64]


class Split(torch.nn.Module):
    """The brain sees only the robot's own sensors. The coach, which only exists during practice, sees everything."""

    def __init__(self, own, everything):
        super().__init__()
        def net(n, sizes):
            layers = []
            for k in sizes:
                layers += [torch.nn.Linear(n, k), torch.nn.Tanh()]
                n = k
            return torch.nn.Sequential(*layers)
        self.own, self.policy_net, self.value_net = own, net(own, HIDDEN), net(everything, [256, 256])
        self.latent_dim_pi, self.latent_dim_vf = HIDDEN[-1], 256

    def forward_actor(self, x):
        return self.policy_net(x[:, :self.own])

    def forward_critic(self, x):
        return self.value_net(x)

    def forward(self, x):
        return self.forward_actor(x), self.forward_critic(x)


class Coached(ActorCriticPolicy):
    def __init__(self, *args, own, **kw):
        self.own = own
        super().__init__(*args, **kw)

    def _build_mlp_extractor(self):
        self.mlp_extractor = Split(self.own, self.features_dim)


def export(model, robot, name):
    """The robot file with the network's numbers in place of its rules."""
    p = model.policy
    layers = [(x.weight.detach().numpy(), x.bias.detach().numpy()) for x in [*p.mlp_extractor.policy_net, p.action_net] if isinstance(x, torch.nn.Linear)]
    out = robot | {"name": name, "brain": {"model": {"every_ms": EVERY_MS, "looks": LOOKS, "hidden": HIDDEN, "weights": pack(layers)}}}
    c = check(out)
    assert c["ok"], c["errors"]
    return out


def go_on(model, robot, trained):
    """Puts the numbers of a trained robot into the network."""
    b = trained["brain"]["model"]
    if [b["every_ms"], b["looks"], b["hidden"]] != [EVERY_MS, LOOKS, HIDDEN] or trained["sensors"] != robot["sensors"]:
        raise SystemExit("--start needs a brain of the same size, for a robot with the same sensors")
    p = model.policy
    with torch.no_grad():
        for x, (w, bias) in zip([x for x in [*p.mlp_extractor.policy_net, p.action_net] if isinstance(x, torch.nn.Linear)], unpack(trained)):
            x.weight.copy_(torch.as_tensor(w.copy()))
            x.bias.copy_(torch.as_tensor(bias.copy()))


def answer(model, x):
    p = model.policy
    return p.action_net(p.mlp_extractor.forward_actor(x))


def copy_rules(model, env, laps, steps, say):
    """Learns to do what the robot's own rules do. First the rules drive, then the network drives and the rules only correct it."""
    seen, right = [], []
    adam = torch.optim.Adam([*model.policy.mlp_extractor.policy_net.parameters(), *model.policy.action_net.parameters()], 1e-3)
    for lap in range(laps):
        env.set_attr("follow", lap == 0)
        x = env.reset()
        for _ in range(steps):
            with torch.no_grad():
                act = answer(model, torch.as_tensor(x)).numpy()
            seen.append(x)
            x, _, _, info = env.step(act)
            right.append(np.array([i["taught"] for i in info], np.float32))
        X, Y = torch.as_tensor(np.concatenate(seen)), torch.as_tensor(np.concatenate(right))
        for _ in range(15):
            for k in torch.randperm(len(X)).split(512):
                loss = ((answer(model, X[k]).clamp(-1.2, 1.2) - Y[k]) ** 2).mean()
                adam.zero_grad()
                loss.backward()
                adam.step()
        say(f"copying, lap {lap + 1} of {laps}: {len(X)} examples, error {loss.item():.3f}")
    env.set_attr("follow", False)


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("robot")
    a.add_argument("--out", required=True)
    a.add_argument("--name")
    a.add_argument("--steps", type=int, default=3_000_000, help="decisions to practise")
    a.add_argument("--check-every", type=int, default=500_000)
    a.add_argument("--check-rounds", type=int, default=24, help="rounds per opponent in each check")
    a.add_argument("--copy-steps", type=int, default=1200, help="per worker and lap")
    a.add_argument("--start", help="go on from this trained robot and skip the copying")
    a.add_argument("--exact", action="store_true", help="practise in the physics of real matches, over 3 times slower")
    a.add_argument("--rate", type=float, default=3e-4, help="learning rate at the start")
    a.add_argument("--workers", type=int, default=8)
    a.add_argument("--seed", type=int, default=0)
    o = a.parse_args()
    torch.set_num_threads(1)
    t0, log = time.time(), Path(o.out).with_suffix(".log.jsonl")
    say = lambda *x: print(f"[{(time.time() - t0) / 60:5.1f} min]", *x, flush=True)
    robot, name = json.loads(Path(o.robot).read_text()), o.name or json.loads(Path(o.robot).read_text())["name"] + " AI"
    foes = [json.loads(p.read_text()) for p in sorted((ROOT / "combat_robots").glob("*.json"))]
    env = VecMonitor(SubprocVecEnv([lambda: CombatEnv(robot, foes, EVERY_MS, LOOKS, quick=not o.exact, coach=True)] * o.workers, start_method="spawn"))
    env.seed(o.seed)
    model = PPO(Coached, env, seed=o.seed, device="cpu", n_steps=16384 // o.workers, batch_size=2048, n_epochs=8, gamma=0.99, gae_lambda=0.95, learning_rate=lambda left: o.rate * (0.15 + 0.85 * left), ent_coef=0.001, clip_range=0.15, target_kl=0.03,
                stats_window_size=400, policy_kwargs={"own": input_size(robot, LOOKS), "log_std_init": -1.0})
    tried = []

    def look(stage, steps):
        r = export(model, robot, name)
        s = judge([r], foes, "practice-check", o.check_rounds, o.workers)[0]   # not the secret of the final exam
        with log.open("a") as f:
            f.write(json.dumps({"stage": stage, "steps": steps, "minutes": round((time.time() - t0) / 60, 1), **s}) + "\n")
        reward = np.mean([e["r"] for e in model.ep_info_buffer]) if model.ep_info_buffer else float("nan")
        say(f"{stage}, {steps} decisions: practice reward {reward:.2f}, score {s['score']} +- {s['plus_minus']} |", ", ".join(f"{x['opponent']} {x['win']}-{x['loss']}" for x in s["against"]))
        tried.append((s["score"], steps, r))
        tried.sort(key=lambda x: -x[0])
        Path(o.out).write_text(json.dumps(tried[0][2], indent=1) + "\n")   # so there is always something to use

    log.unlink(missing_ok=True)
    if o.start:
        go_on(model, robot, json.loads(Path(o.start).read_text()))
        look("started from a trained brain", 0)
    else:
        copy_rules(model, env, 4, o.copy_steps, say)
        look("copied", 0)
    mover = [*model.policy.mlp_extractor.policy_net.parameters(), *model.policy.action_net.parameters(), model.policy.log_std]
    for p in mover:   # first only learn to judge positions, or the copied skill is lost in the first minutes
        p.requires_grad_(False)
    model.learn(5 * 16384)
    for p in mover:
        p.requires_grad_(True)

    class Checks(BaseCallback):
        due = o.check_every

        def _on_step(self):
            return True

        def _on_rollout_start(self):   # the network has just learned from the last batch
            if self.num_timesteps >= self.due:
                look("practised", self.num_timesteps)
                self.due += o.check_every
    model.learn(o.steps, callback=Checks())
    look("practised", model.num_timesteps)
    env.close()
    # The best check was partly luck, so the top versions and the rules play again on new fights
    top = [x[2] | {"name": f"after {x[1]}"} for x in tried[:3]]
    for s in (final := judge(top + [robot | {"name": "rules"}], foes, "practice-final", 60, o.workers)):
        say(f"final check, {s['robot']}: {s['score']} +- {s['plus_minus']}")
    won = next(s["robot"] for s in final if s["robot"] != "rules")
    Path(o.out).write_text(json.dumps(next(r for r in top if r["name"] == won) | {"name": name}, indent=1) + "\n")
    say(f"kept the version {won} decisions, in {o.out}")


if __name__ == "__main__":
    main()
