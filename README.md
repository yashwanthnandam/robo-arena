# Robo Arena

Robot sumo with real physics. A robot is one plain file: its parts, where they sit, and the rules it follows.
Two files go in, one repeatable match comes out, and a web page replays it in 3D.

This is the core only. There is no website, no accounts and no MCP server yet.

## Try it

```
uv sync
uv run arena check robots/truck.json
uv run arena fight robots/truck.json robots/doorstop.json --seed 3 --view fight.html
uv run pytest
```

Open `fight.html` in a browser. It works offline.

## How it fits together

| File | Job |
|---|---|
| `arena/parts.json` | Every part: cost, mass, size, power. Change the game here. |
| `arena/rules.json` | Budget, weight and size limits, ring size, round length |
| `arena/spec.py` | Checks a robot file and lists every problem |
| `arena/model.py` | Turns robot files into a MuJoCo physics model |
| `arena/brain.py` | Follows a robot's rules |
| `arena/match.py` | Plays rounds, decides the winner, records the replay |
| `arena/viewer.html`, `view.py` | The 3D replay page. It reads only the replay, never the physics. |
| `tools/balance.py` | Looks for an unbeatable robot |
| `arena/api.py` | `get_parts`, `check_robot`, `test_fight`: what an AI agent will call |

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

## Good to know

- **Repeatable:** the same files and seed give the same match on the same MuJoCo version and computer type. The replay records both. Another computer type may differ slightly, so one server should decide official results.
- **Part numbers are typical values, not measurements.** Check them against real parts before building a physical robot.
- **Step size:** steel fronts make contact 0.5 mm early (`EDGE_MARGIN`). Without that, wedges slipped through skirts. A test guards it.

## Balance

The fronts work like rock-paper-scissors: a **wedge** almost always beats a robot with no front, a well-built **skirt** robot beats a wedge, and a robot with **no front** can spend its points on pushing power and beat a skirt.
The starters show it: Brick beats Truck, Truck beats Doorstop, Doorstop beats Brick. A test guards this loop.

After changing `parts.json` or `rules.json`, run `uv run python tools/balance.py`. It takes several minutes and looks for a robot that nothing can beat.

What we know (20 Dec 2026, from three tournaments of 108 to 148 random robots each):

- No robot won every match in any of them.
- The strongest ones still beat most random robots and lose only to the right counter.
- Prices made little difference. A price list tuned on one tournament scored about the same as the old one on new robots, so check any change on robots it wasn't tuned on.
- Going round the opponent is still weak, because robots turn very fast. Swerving and dodging brains win mostly when the body is strong too.
- About 8% of rounds are stalemates.
