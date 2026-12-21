"""Turns a robot file into what you need to build it for real: a parts list, wiring, a 3D-printable body and the chip's program.

    uv run arena-export robots/my_robot.json build/my_robot

Writes BUILD.md (parts, wiring, steps, test plan), wiring.svg, body.scad (OpenSCAD) and firmware/ (an Arduino sketch for an
ESP32 with this robot's brain in robot.h). Real robots push only: a weapon stays in the simulation.
"""
import json
import math
import shutil
import sys
from pathlib import Path

from . import COMBAT, PARTS
from .brain import rule_names
from .combat import TICK_MS
from .net import OUTPUTS, input_size, reading_names, unpack

HERE = Path(__file__).parent
HARDWARE = json.loads((HERE / "hardware.json").read_text())
FIRMWARE = HERE / "firmware"


class ExportError(ValueError):
    pass


def keys(robot):
    """Everything a brain can read, in the order robot.h numbers it."""
    out = []
    for s in robot.get("sensors", []):
        out += [f"{s['name']}.{k}" for k in (("mm", "sees", "ago_ms") if s["part"] == "distance" else ("white", "ago_ms"))]
    return out + ["me.health", "me.flipped", "me.still_ms", "me.quiet_ms", "time_ms"] + (["weapon.ready"] if robot.get("weapon") else [])


def pins(robot):
    p = HARDWARE["pins"]
    sensors = robot.get("sensors", [])
    dist = [s for s in sensors if s["part"] == "distance"]
    edge = [s for s in sensors if s["part"] == "edge"]
    general, inputs = list(p["general"]), list(p["input_only"])
    if len(dist) > len(general):
        raise ExportError(f"at most {len(general)} distance sensors fit on one ESP32 here")
    xshut = [general.pop(0) for _ in dist]
    spare = inputs + general
    if len(edge) > len(spare):
        raise ExportError("not enough free pins for the edge sensors")
    return {"distance": {s["name"]: xshut[i] for i, s in enumerate(dist)}, "edge": {s["name"]: spare[i] for i, s in enumerate(edge)},
            "motor_left": p["motor_left"], "motor_right": p["motor_right"], "i2c": p["i2c"], "battery_adc": p["battery_adc"]}


def parts_list(robot):
    """[(item, qty, usd each, why)]. Prices are rough guesses."""
    h = HARDWARE
    rows = [(x["item"], x["qty"], x["usd"], x["why"]) for x in h["always"]]
    rows.append((h["motors"][robot["motors"]]["item"], 2, h["motors"][robot["motors"]]["usd"], "wheel motors"))
    rows.append((h["wheels"][robot["wheels"]["part"]]["item"], 2, h["wheels"][robot["wheels"]["part"]]["usd"], "wheels"))
    rows.append((h["battery"][robot["battery"]["part"]]["item"], 1, h["battery"][robot["battery"]["part"]]["usd"], "battery"))
    for kind in ("distance", "edge"):
        n = sum(s["part"] == kind for s in robot.get("sensors", []))
        if n:
            rows.append((h["sensors"][kind]["item"], n, h["sensors"][kind]["usd"], f"{kind} sensors"))
    if robot.get("ballast"):
        rows.append((h["ballast"]["item"], len(robot["ballast"]), h["ballast"]["usd"], "weight where the robot file puts it"))
    return rows


def c_name(text):
    return json.dumps(text)


def robot_h(robot):
    """The C++ header with this robot's sensors, pins and brain."""
    k, p = keys(robot), pins(robot)
    at = {n: i for i, n in enumerate(k)}
    sensors = robot.get("sensors", [])
    lines = [f"// Made by `arena export` from the robot file \"{robot['name']}\". Do not edit: export again instead.", "#pragma once", "#include <stdint.h>",
             f"#define ROBOT_NAME {c_name(robot['name'])}", f"#define TICK_MS {TICK_MS}", f"#define ROUND_MS {COMBAT['round_seconds'] * 1000}",
             f"#define RANGE_MM {PARTS['sensors']['distance']['range']}.0f", f"#define N_KEYS {len(k)}", f"#define N_SENSORS {len(sensors)}",
             f"#define N_DISTANCE {len(p['distance'])}", f"#define N_EDGE {len(p['edge'])}"]
    lines += [f"#define K_{n.split('.')[-1].upper().replace('_MS', '')} {at[n]}" for n in ("me.health", "me.flipped", "me.still_ms", "me.quiet_ms", "time_ms")]
    if robot.get("weapon"):
        lines.append(f"#define K_WEAPON_READY {at['weapon.ready']}")
    lines += ["// what each number in Seen is: " + ", ".join(f"{i} {n}" for i, n in enumerate(k)),
              "enum SensorKind { DISTANCE, EDGE };", "struct SensorKeys { SensorKind kind; int mm, sees, white, ago; };",
              "const SensorKeys SENSOR_KEYS[] = {" + ", ".join(
                  f"{{DISTANCE, {at[s['name'] + '.mm']}, {at[s['name'] + '.sees']}, -1, {at[s['name'] + '.ago_ms']}}}" if s["part"] == "distance"
                  else f"{{EDGE, -1, -1, {at[s['name'] + '.white']}, {at[s['name'] + '.ago_ms']}}}" for s in sensors) + ("" if sensors else "{EDGE, -1, -1, -1, -1}") + "};",
              f"const int MOTOR_LEFT[2] = {{{p['motor_left'][0]}, {p['motor_left'][1]}}};", f"const int MOTOR_RIGHT[2] = {{{p['motor_right'][0]}, {p['motor_right'][1]}}};",
              "const int LEFT_SIGN = 1, RIGHT_SIGN = -1;   // the motors face opposite ways. Flip a sign if a wheel turns backwards on the bench",
              f"const int I2C_SDA = {p['i2c']['sda']}, I2C_SCL = {p['i2c']['scl']}, BATTERY_ADC = {p['battery_adc']};",
              "const int DISTANCE_XSHUT[] = {" + (", ".join(str(v) for v in p["distance"].values()) or "-1") + "};",
              "const int EDGE_PINS[] = {" + (", ".join(str(v) for v in p["edge"].values()) or "-1") + "};"]
    b = robot["brain"]
    if "model" in b:
        m, layers = b["model"], unpack(robot)
        sizes = [input_size(robot, m["looks"])] + m["hidden"] + [OUTPUTS]
        flat = [float(v) for a, c in layers for v in list(a.ravel()) + list(c)]
        lines += ["#define MODEL_BRAIN", f"#define EVERY_MS {m['every_ms']}", f"#define LOOKS {m['looks']}", f"#define N_READINGS {len(reading_names(robot))}",
                  f"#define N_LAYERS {len(sizes) - 1}", f"#define MAX_WIDTH {max(sizes)}", "const int SIZES[] = {" + ", ".join(map(str, sizes)) + "};",
                  f"const float WEIGHTS[{len(flat)}] = {{"]
        lines += ["  " + ", ".join(f"{v!r}f" if math.isfinite(v) and v != int(v) else f"{v:.1f}f" for v in flat[i:i + 8]) + "," for i in range(0, len(flat), 8)]
        lines.append("};")
    else:
        listify = lambda d: d if isinstance(d, list) else [d]
        rules = [(r["if"], listify(r["do"])) for r in b["rules"]] + [([], listify(b["otherwise"]["do"]))]
        conds, steps, table = [], [], []
        for c, s in rules:
            table.append(f"{{{len(conds)}, {len(c)}, {len(steps)}, {len(s)}}}")
            conds += [f"{{{at[key]}, '{op[0]}', {float(val)!r}f}}" for key, op, val in c]
            steps += [f"{{{float(x['left'])!r}f, {float(x['right'])!r}f, {int(x.get('ms', 0))}, {int(bool(x.get('weapon', 0)))}}}" for x in s]
        names = rule_names(robot)
        lines += ["struct Cond { int key; char op; float value; };", "struct Step { float left, right; int ms; int weapon; };   // ms 0: one tick",
                  "struct Rule { int first_cond, n_conds, first_step, n_steps; };", f"#define N_RULES {len(rules)}",
                  "// rules, top first: " + " | ".join(names),
                  "const Cond CONDS[] = {" + (", ".join(conds) or "{0, '<', 0}") + "};", "const Step STEPS[] = {" + ", ".join(steps) + "};",
                  "const Rule RULES[] = {" + ", ".join(table) + "};"]
    return "\n".join(lines) + "\n"


def body_scad(robot):
    """A simple printable body: a tray with wheel slots, the front shape, and marks where sensors, battery and weights go."""
    c, w = robot["chassis"], PARTS["wheels"][robot["wheels"]["part"]]
    L, W, H, ax = c["length"], c["width"], c["height"], robot["wheels"]["axle_x"]
    front = robot.get("front") or {}
    marks = [f"  mark({s['x']}, {s['y']}, 6);   // {s['name']} ({s['part']})" for s in robot.get("sensors", [])]
    marks.append(f"  mark({robot['battery']['x']}, {robot['battery']['y']}, 14);   // battery")
    marks += [f"  mark({b['x']}, {b['y']}, 8);   // weight" for b in robot.get("ballast", [])]
    wedge = ""
    if front.get("part") == "wedge":
        run = front["height"] / math.tan(math.radians(front["angle"]))
        wedge = (f"// front wedge, {front['height']} mm high at {front['angle']} degrees\n"
                 f"translate([{L / 2}, {-W / 2}, 0]) rotate([90, 0, 0]) mirror([0, 0, 1]) linear_extrude({W}) polygon([[0, 0], [{run:.1f}, 0], [0, {front['height']}]]);\n")
    return f"""// Body for "{robot['name']}", made by `arena export`. Millimetres. Open in OpenSCAD, render (F6), export STL, print in PLA.
// It is a starting point: check that your parts fit before printing.
wall = 2;
module mark(x, y, d) {{ translate([x, y, wall - 0.6]) cylinder(h = 1, d = d, $fn = 24); }}
difference() {{
  translate([{-L / 2}, {-W / 2}, 0]) cube([{L}, {W}, {H}]);
  translate([{-L / 2} + wall, {-W / 2} + wall, wall]) cube([{L} - 2 * wall, {W} - 2 * wall, {H}]);   // open top
  for (side = [-1, 1]) translate([{ax} - {w['radius'] + 2}, side * {W / 2} - {w['width'] + 2} / 2, -1]) cube([{2 * w['radius'] + 4}, {w['width'] + 2}, {H} + 2]);   // wheel slots
{chr(10).join(marks)}
}}
{wedge}"""


def wiring_svg(robot):
    p = pins(robot)
    boxes = [("Battery 2S LiPo", "BAT+ / BAT-"), ("Switch", "in BAT+ line"), ("5 V regulator", "BAT -> 5V, GND"), ("ESP32", "5V, GND"),
             ("DRV8833", f"IN1 {p['motor_left'][0]}, IN2 {p['motor_left'][1]}, IN3 {p['motor_right'][0]}, IN4 {p['motor_right'][1]}, VM BAT+"),
             ("MPU-6050", f"SDA {p['i2c']['sda']}, SCL {p['i2c']['scl']}, 3V3"), ("Battery sense", f"47k/10k divider -> {p['battery_adc']}")]
    boxes += [(f"VL53L0X {n}", f"SDA/SCL shared, XSHUT {v}, 3V3") for n, v in p["distance"].items()]
    boxes += [(f"TCRT5000 {n}", f"DO -> {v}, 3V3") for n, v in p["edge"].items()]
    h = 40 + 46 * len(boxes)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="620" height="{h}" font-family="sans-serif" font-size="13">',
           f'<rect width="620" height="{h}" fill="#fff"/><text x="20" y="26" font-size="16" font-weight="bold">Wiring: {robot["name"]}</text>']
    for i, (a, b) in enumerate(boxes):
        y = 44 + 46 * i
        out.append(f'<rect x="20" y="{y}" width="170" height="34" rx="6" fill="#eef3ff" stroke="#2f6bff"/><text x="30" y="{y + 22}">{a}</text>')
        out.append(f'<line x1="190" y1="{y + 17}" x2="230" y2="{y + 17}" stroke="#888"/><text x="238" y="{y + 22}">{b}</text>')
    return "\n".join(out) + "\n</svg>\n"


def build_md(robot):
    p, rows = pins(robot), parts_list(robot)
    total = sum(q * u for _, q, u, _ in rows)
    t = [f"# Build {robot['name']}", "", "Made by `arena export`. A starting point for building this robot for real, not a tested kit.", "",
         "## Parts", "", "| Part | How many | About (USD each) | What for |", "|---|---|---|---|"]
    t += [f"| {a} | {q} | {u:g} | {why} |" for a, q, u, why in rows]
    t += ["", f"About **${total:.0f}** in parts, plus a charger bought once (about ${HARDWARE['once'][0]['usd']}). Prices are rough guesses.", ""]
    if robot.get("weapon"):
        t += [f"**Weapon:** this robot's {robot['weapon']['part']} stays in the simulation. {HARDWARE['weapons']}", ""]
    t += ["## Wiring", "", "See wiring.svg. Pins are on an ESP32 DevKit.", "", "| From | To |", "|---|---|",
          "| Battery + | switch, then DRV8833 VM and the 5 V regulator input |", "| Battery - | GND everywhere (one common ground) |",
          "| Regulator 5 V out | ESP32 5V (VIN) |",
          f"| DRV8833 IN1, IN2 | ESP32 {p['motor_left'][0]}, {p['motor_left'][1]} (left motor on OUT1/OUT2) |",
          f"| DRV8833 IN3, IN4 | ESP32 {p['motor_right'][0]}, {p['motor_right'][1]} (right motor on OUT3/OUT4) |",
          f"| I2C SDA, SCL | ESP32 {p['i2c']['sda']}, {p['i2c']['scl']} (motion sensor and every distance sensor) |",
          f"| Battery + through 47 kΩ, 10 kΩ to GND | the middle point to ESP32 {p['battery_adc']} |"]
    t += [f"| VL53L0X {n} XSHUT | ESP32 {v} |" for n, v in p["distance"].items()]
    t += [f"| TCRT5000 {n} DO | ESP32 {v} |" for n, v in p["edge"].items()]
    t += ["", "## Body", "", "body.scad is a simple tray with wheel slots and marks for sensors, battery and weights, sized from the robot file. "
          "Open it in OpenSCAD, export an STL and print it in PLA.", "",
          "## Program", "", "1. Install the Arduino IDE, the ESP32 boards (core 3.x) and the library **VL53L0X by Pololu**.",
          "2. Open firmware/arena_bot.ino. robot.h next to it holds this robot's brain.", "3. Board: ESP32 Dev Module. Upload.", "",
          "## Test plan", "", "1. **Wheels off the ground.** Press BOOT. After 5 s both wheels should turn the way the brain says (watch the serial monitor at 115200). "
          "If a wheel turns backwards, flip LEFT_SIGN or RIGHT_SIGN in robot.h.",
          "2. **Sensors.** Hold a box in front of each distance sensor; its `mm` in the serial lines should match a ruler within about 5%. Move each edge sensor over the white line.",
          "3. **Upside down.** Turn it over: me.flipped (in the serial lines) should be 1 and the wheels reverse.",
          "4. **In the ring, alone.** It must never drive out on its own in 10 starts.",
          "5. **Against another robot.** Play 20 rounds and write down who wins and why. Compare with the arena's numbers for the same pair, then film it.", "",
          "## Safety", "", "- Charge LiPo batteries only with a balance charger, never unattended, and stop using a puffy battery.",
          "- The program stops the motors below 6.4 V, at the end of a round, and when it is not fighting. Unplugging the battery always stops it."]
    return "\n".join(t) + "\n"


def export(robot, folder):
    from .spec import check
    result = check(robot)
    if not result["ok"]:
        raise ExportError("the robot file has problems: " + "; ".join(str(e) for e in result["errors"][:5]))
    if robot.get("class") != "combat":
        raise ExportError("only combat robots can be exported for now")
    folder = Path(folder)
    (folder / "firmware").mkdir(parents=True, exist_ok=True)
    (folder / "BUILD.md").write_text(build_md(robot))
    (folder / "wiring.svg").write_text(wiring_svg(robot))
    (folder / "body.scad").write_text(body_scad(robot))
    (folder / "firmware" / "robot.h").write_text(robot_h(robot))
    for f in ("arena_bot.ino", "brain.h"):
        shutil.copy(FIRMWARE / f, folder / "firmware" / f)
    return folder


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        out = export(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2])
    except (ExportError, OSError, json.JSONDecodeError) as e:
        sys.exit(f"Can't export: {e}")
    print(f"Wrote {out}/BUILD.md, wiring.svg, body.scad and firmware/")


if __name__ == "__main__":
    main()
