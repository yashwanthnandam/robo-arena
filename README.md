# Robo Arena

Robot sumo with real physics. A robot is one plain file: its parts, where they sit, and the rules it follows.
Two files go in, one repeatable match comes out, and a web page replays it in 3D.

It runs on your own computer. There is no website and there are no accounts yet.

## Try it

```
uv sync
uv run arena check robots/truck.json
uv run arena fight robots/truck.json robots/doorstop.json --seed 3 --view fight.html
uv run arena fight combat_robots/toad.json combat_robots/buzz.json --view combat.html
uv run pytest
```

Open `fight.html` in a browser. It works offline. Drag to turn the camera, scroll or pinch to zoom, and press Sound for motors, hits and the crowd.
"Auto" speed slows down for big hits and falls, and speeds up when little happens.

## Let an AI agent build robots

The MCP server gives an AI agent six tools:

| Tool | What it does |
|---|---|
| `get_parts` | Parts, costs, limits, how a robot file works, and an example |
| `list_robots` | The starters and your saved robots. Can show a robot's whole file. |
| `check_robot` | Says if a robot is legal and lists what to fix |
| `test_fight` | Plays 1 to 5 matches and returns how each round went |
| `build_robot` | Saves a legal robot in `garage/`. It never changes the starters. |
| `watch_fight` | Saves a 3D replay page in `replays/` and returns its path |

**Claude Code:** start `claude` in this folder. It reads `.mcp.json` and asks if you trust the server. Then ask for something like "build a robot that beats Truck".

**Other MCP apps:** add a stdio server with this command, using the real path:

```
uv run --directory /path/to/robo-arena arena-mcp
```

## How it fits together

| File | Job |
|---|---|
| `arena/parts.json` | Every part: cost, mass, size, power. Change the game here. |
| `arena/rules.json` | Budget, weight and size limits, ring size, round length |
| `arena/spec.py` | Checks a robot file and lists every problem |
| `arena/model.py` | Turns robot files into a MuJoCo physics model |
| `arena/brain.py` | Follows a robot's rules |
| `arena/match.py` | Plays rounds, decides the winner, records the replay |
| `arena/combat.json`, `combat.py` | Robot combat: its rules, weapons, armor and damage |
| `arena/net.py` | Trained brains: the format, the checks, and running them |
| `arena/env.py`, `tools/train.py` | The practice environment and a trainer |
| `arena/judge.py`, `variants.py` | Fair scoring with hidden fights and hidden opponents |
| `arena/view.py`, `viewer.html` | The 3D replay page: buttons, score, timing. It reads only the replay, never the physics. |
| `arena/viewer_scene.js` | The arena, crowd, robots, sparks and camera |
| `arena/viewer_sound.js` | Sounds, made in the browser without audio files |
| `tools/balance.py` | Looks for an unbeatable robot |
| `arena/api.py` | `get_parts`, `check_robot`, `test_fight` as plain Python |
| `arena/mcp_server.py` | The same for AI agents, plus saving robots and replays |

## The robot file

See `robots/` for five examples. Lengths are in mm, angles in degrees. x points forward, y points left, and 0,0 is the middle of the chassis.

- **chassis**: length, width, height
- **motors**: `fast`, `standard` or `strong`
- **wheels**: part, and `axle_x` (how far forward the wheels sit)
- **battery**, **ballast**: part, x, y. They must fit inside and not overlap.
- **front**: `wedge` (height, angle), `skirt` (height), or `null`
- **sensors**: `distance` sees the other robot, `edge` sees the white line. Each has a name you choose.
- **brain**: a list of rules, read from the top. The first rule that matches wins.

```json
{"name": "Turn left to it", "if": [["eye_l.sees", "==", 1]], "do": {"left": 0.2, "right": 1}}
```

A rule can read `time_ms`, and for each sensor `name.sees`, `name.mm`, `name.ago_ms` (distance) or `name.white`, `name.ago_ms` (edge).
`do` can be one step or a list of steps with `ms`. Only a rule higher in the list can interrupt a step that is still running.

A robot file contains no code to run, so it is safe to load a stranger's file. Running people's own code would need a sandbox first.

## Match rules

Sizes follow the mini sumo class: 10 x 10 cm, 500 g, 77 cm ring. A match has three rounds: facing each other, side by side, and back to back.
A robot loses the round when any part of it touches the floor. A round is a draw after 30 seconds, or after 5 seconds with no movement.

## Combat (test version)

Robots with weapons, breakable parts and health. It is a separate class: combat and sumo robots can't fight each other, and sumo works as before.
`combat_robots/` has four to try: Toad (flipper), Buzz (spinner), Thor (hammer) and Rhino (no weapon, a wedge and heavy armor).

- **In the robot file:** `"class": "combat"`, `armor` (`light`, `medium`, `heavy`), and `weapon` (`{"part": "flipper"}`, `spinner`, `hammer`) or `null`. A step in the brain can have `"weapon": 1`.
- **Damage** comes from the energy of a hit in the physics. Steady pushing does none. Wheels, the weapon and the lid can break off.
- **You lose** when you are thrown out over the rim, reach health 0, or can't move for 5 seconds. After 30 seconds the robot with more health wins.

After 10 seconds every hit does 5 times the damage, so rounds don't drag on.

In 90 test rounds (20 Dec 2026): 61 knockouts, 18 thrown out, 8 could not move, 3 ran out of time. Half were over within about 9 seconds.
Buzz beats Rhino and Thor, Toad beats Buzz, Rhino beats Toad, Thor beats Rhino and Toad. Known weak spot: Rhino won all 15 rounds against Toad.

After changing `combat.json`, run `uv run python tools/balance_combat.py`. It looks for a combat robot that nothing can beat.

## Trained brains (combat)

A robot can have a small neural network instead of rules. The file holds only its numbers, so it is still safe to load a stranger's robot.

```json
"brain": {"model": {"every_ms": 60, "looks": 3, "hidden": [64, 64], "weights": "<base64 float32>"}}
```

It reads the same sensors a rule brain can read, and answers left wheel, right wheel and weapon. `arena/net.py` explains the format.

**Train one** (the training packages are large, so they are a separate install):

```
uv sync --group train
uv run --group train python tools/train.py combat_robots/thor.json --steps 3000000 --out garage/thor-ai.json
```

It first copies the robot's own rules, then practises against the starters and changed copies of them, and keeps its best version.

**Use your own tools:** `arena.env.CombatEnv` is a standard Gymnasium environment. It runs the same code as real matches, and a test checks that both give the same fight. `arena.net.pack` writes the weights.

**Score robots fairly:**

```
uv run arena score garage/thor-ai.json combat_robots/thor.json --rounds 30 --hidden 4
```

Every robot plays exactly the same fights. A secret (`ARENA_SECRET`) decides the fights and makes hidden opponents that nobody could practise against. Practice never uses the judge's random seeds.

**Score it like the website's quick score**, on your own computer, before you upload:

```
uv run python tools/score.py my-robot.json
```

It plays 12 rounds against each house robot in `combat_robots/`, with practice seeds only, and prints a score from 0 to 100 with its range. The website's official score uses other seeds and hidden opponents, so a robot tuned only to these four scores lower there.

**Examples:** `examples/toad-ai.json` and `examples/buzz-ai.json` are trained brains on the starters' own bodies. On a fresh secret (8 opponents, 60 rounds each), Toad AI scored 70.6 ±4.1 against 51.1 ±4.5 for Toad's rules, and Buzz AI 71.2 ±4.0 against 56.4 ±4.4. They were made like this (training is random, so a rerun gives a similar robot, not the same file):

```
uv run --group train python tools/train.py combat_robots/toad.json --name "Toad AI" --steps 3000000 --workers 8 --out toad1.json
uv run --group train python tools/train.py combat_robots/toad.json --name "Toad AI" --start toad1.json --exact --steps 2000000 --rate 0.0002 --check-every 250000 --workers 8 --out toad-ai.json
uv run --group train python tools/train.py combat_robots/buzz.json --name "Buzz AI" --steps 2500000 --workers 8 --out buzz-ai.json
```

They are kept out of `combat_robots/` because everything there is a house robot and an opponent in training and balance runs.

## Real electronics (rules version 2, in progress)

Version 2 makes a robot's electronics behave like cheap real parts. Everything is in `arena/electronics.json`, with the real
part each number comes from:

- **Battery:** a 2-cell LiPo with a real voltage curve and internal resistance. It sags under load and drains over a round.
  Both robots start a round with the same charge (85 to 100%).
- **Motors:** N20 gear motors with resistance, back-EMF and copper that heats up. A DRV8833 driver caps the current at 1.2 A a motor.
- **Chip:** an ESP32. Commands reach the motors one tick late, and if the battery sags below 5.6 V the chip restarts for 300 ms.
- **Sensors:** VL53L0X distance sensors (wider beam, 3% noise, 2% missed readings, 30 ms late) and TCRT5000 edge sensors
  (3% missed, 10 ms late).

Use it with `play_round(robots, start, seed, rules=2)` or `judge(..., rules=2)`. Each round then also reports the lowest
volts, the hottest motor and how long the current limit was on. Version 1 is unchanged: its fights are byte for byte the same.

## Build a robot for real

    uv run arena-export robots/my_robot.json build/my_robot

This writes a parts list with rough prices, the wiring, a 3D-printable body (`body.scad`, OpenSCAD) and an Arduino program
for an ESP32 with the robot's brain built in (`firmware/`). Rule brains and trained brains both work. The chip's brain is
plain C++ (`arena/firmware/brain.h`), and the tests check that it gives the same answers as the arena's brain on readings
from real simulated fights. Real robots push only: a weapon stays in the simulation. The part numbers are typical
datasheet values, not yet measured on real parts.

## Other contests

`contests/` holds every kind of problem behind one interface (`rules`, `check`, `quick`, `official`): the robot league,
version 1 and 2, and a first chip contest. In the chip contest you design a circuit from logic gates (a 4-bit adder,
a 3-bit multiplier, an 8-bit comparator or a counter of ones). Every input combination is tried, and right designs are
ranked by transistors times delay. `contests.logic.verilog()` turns a design into Verilog for real chip tools.

## Good to know

- **Repeatable:** the same files and seed give the same match on the same MuJoCo version and computer type. The replay records both. Another computer type may differ slightly, so one server should decide official results.
- **Part numbers are typical values, not measurements.** Check them against real parts before building a physical robot.
- **The viewer shows what was built:** the parts sit under a glass lid, and a robot has one eye for each distance sensor. Sparks on a hit come from the physics. The small sparks while pushing, the crowd and the confetti are only for show.
- **Step size:** steel fronts make contact 0.5 mm early (`EDGE_MARGIN`). Without that, wedges slipped through skirts. A test guards it.

## Balance

The fronts work like rock-paper-scissors: a **wedge** almost always beats a robot with no front, a well-built **skirt** robot beats a wedge, and a robot with **no front** can spend its points on pushing power and beat a skirt.
The starters show it: Brick beats Truck, Truck beats Doorstop, Doorstop beats Brick. A test guards this loop.

After changing `parts.json` or `rules.json`, run `uv run python tools/balance.py`. It takes several minutes and looks for a robot that nothing can beat.

What we know (20 Dec 2026, from three tournaments of 108 to 148 random robots each):

- No robot won every match in any of them.
- Anvil (`garage/anvil.json`), designed by Claude through the MCP tools, won 24 of 25 matches against the starters. It is not unbeatable: 13 of 240 random robots beat it at first try, and a strong robot with no front and a big battery won every re-check match. That robot loses to Doorstop.
- The strongest ones still beat most random robots and lose only to the right counter.
- Prices made little difference. A price list tuned on one tournament scored about the same as the old one on new robots, so check any change on robots it wasn't tuned on.
- Going round the opponent is still weak, because robots turn very fast. Swerving and dodging brains win mostly when the body is strong too.
- About 8% of rounds are stalemates.
