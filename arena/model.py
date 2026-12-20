"""Turns two checked robot files into one MuJoCo model, and into simple shapes the viewer can draw."""
import math

from . import PARTS, RULES
from .spec import PLATE, front_reach, plate_length

MM, G = 1e-3, 1e-3
STEP = 0.0005
EDGE_MARGIN = 0.0005   # steel fronts touch 0.5 mm early. Without it, soft contacts let thin edges slip through each other.
RING_R, RING_H = RULES["ring_diameter"] / 2 * MM, RULES["ring_height"] * MM
CLEAR = PARTS["fixed"]["ground_clearance"]


def shapes(r):
    """List of solid shapes in the robot's own frame (mm, g). on: which body it moves with. solid: can it touch things."""
    c, P, out = r["chassis"], PARTS, []
    L, W, H = c["length"], c["width"], c["height"]
    area = 2 * (L * W + L * H + W * H) / 100

    def add(kind, shape, size, pos, mass, pitch=0.0, grip=0.3, solid=True, on="body"):
        out.append(dict(kind=kind, shape=shape, size=size, pos=pos, mass=mass, pitch=pitch, grip=grip, solid=solid, on=on))

    sensor_mass = sum(P["sensors"][s["part"]]["mass"] for s in r.get("sensors", []))
    add("chassis", "box", (L, W, H), (0, 0, CLEAR + H / 2), area * P["fixed"]["chassis_mass_per_cm2"] + sensor_mass - 2)
    for x in (L / 2 - 6, -L / 2 + 6):
        add("skid", "ball", (4,), (x, 0, 4.3), 1, grip=0.1)
    add("electronics", "box", (30, 20, 4), (0, 0, CLEAR + H - 3), P["fixed"]["electronics_mass"], solid=False)
    for kind, items in (("battery", [r["battery"]]), ("ballast", r.get("ballast", []))):
        for b in items:
            p = P[kind][b["part"]]
            add(kind, "box", p["size"], (b["x"], b["y"], CLEAR + 1 + p["size"][2] / 2), p["mass"], solid=False)
    w, m, ax = P["wheels"][r["wheels"]["part"]], P["motors"][r["motors"]], r["wheels"]["axle_x"]
    for side, name in ((1, "left"), (-1, "right")):
        add("motor", "box", (12, 20, 10), (ax, side * (W / 2 - 11), w["radius"]), m["mass"], solid=False)
        add("wheel", "wheel", (w["radius"], w["width"]), (ax, side * (W / 2 + 1 + w["width"] / 2), w["radius"]), w["mass"], grip=w["grip"], on=name)
    if r.get("front"):
        f, t, per = r["front"], PLATE, P["front"][r["front"]["part"]]["mass_per_cm2"]
        reach, slant = front_reach(f), plate_length(f)
    if r.get("front") and f["part"] == "skirt":
        add("skirt", "box", (t, W, slant), (L / 2 + t / 2, 0, 0.6 + slant / 2), slant * W / 100 * per, grip=0.1)
    elif r.get("front"):
        a = math.radians(f["angle"])
        # plate runs from the tip (low, forward) up to the chassis; moved half its thickness inward so the tip stays above the ring
        cx, cz = L / 2 + reach / 2 - math.sin(a) * t / 2, 0.6 + math.cos(a) * t / 2 + f["height"] / 2
        add("wedge", "box", (slant, W, t), (cx, 0, cz), slant * W / 100 * per, pitch=f["angle"], grip=0.1)
    return out


def num(*v):
    return " ".join(f"{x:.9g}" for x in v)


def geom(s, group, at=(0, 0, 0)):
    """MuJoCo text for one shape: its attributes, and its place in a body whose origin is at `at` (mm)."""
    size = {"box": lambda z: [v / 2 * MM for v in z], "ball": lambda z: [z[0] * MM], "wheel": lambda z: [z[0] * MM, z[1] / 2 * MM]}[s["shape"]](s["size"])
    typ = {"box": "box", "ball": "sphere", "wheel": "cylinder"}[s["shape"]]
    attributes = (f'type="{typ}" size="{num(*size)}" mass="{num(s["mass"] * G)}" friction="{num(s["grip"], 0.0005, 0.00001)}" group="{group}"'
                  + ("" if s["solid"] else ' contype="0" conaffinity="0"') + (f' margin="{EDGE_MARGIN}"' if s["kind"] in ("wedge", "skirt") else ""))
    h = math.radians(s["pitch"]) / 2
    return attributes, f'pos="{num(*[(v - a) * MM for v, a in zip(s["pos"], at)])}" quat="{num(math.cos(h), 0, math.sin(h), 0)}"'


def xml(robots, poses):
    """poses: [(x, y, yaw)] in metres and radians, one per robot."""
    n = num
    bodies, motors = [], []
    for i, (r, (x, y, yaw)) in enumerate(zip(robots, poses)):
        geoms, wheels = [], []
        for s in shapes(r):
            common, place = geom(s, i + 1)
            if s["shape"] == "wheel":
                wheels.append(f'<body name="r{i}_{s["on"]}" pos="{n(*[v * MM for v in s["pos"]])}"><joint name="r{i}_{s["on"]}" type="hinge" axis="0 1 0" armature="0.000004"/>'
                              f'<geom name="r{i}_{s["on"]}" {common} quat="{n(math.sqrt(.5), math.sqrt(.5), 0, 0)}"/></body>')
            else:
                geoms.append(f'<geom {common} {place}/>')
        bodies.append(f'<body name="r{i}" pos="{n(x, y, RING_H)}" quat="{n(math.cos(yaw / 2), 0, 0, math.sin(yaw / 2))}"><freejoint name="r{i}"/>{"".join(geoms)}{"".join(wheels)}</body>')
        m = PARTS["motors"][r["motors"]]
        w0 = m["rpm"] * 2 * math.pi / 60
        for side in ("left", "right"):   # DC motor: full push when stopped, none at top speed
            motors.append(f'<general joint="r{i}_{side}" ctrlrange="-1 1" forcerange="{n(-m["stall_torque"], m["stall_torque"])}" '
                          f'gainprm="{n(m["stall_torque"])}" biastype="affine" biasprm="{n(0, 0, -m["stall_torque"] / w0)}"/>')
    return f'''<mujoco><compiler angle="radian"/><option timestep="{STEP}" integrator="implicitfast" cone="elliptic" impratio="10"/>
<default><geom condim="3" solref="0.004 1" solimp="0.95 0.99 0.0005"/></default>
<worldbody><geom name="floor" type="plane" size="2 2 0.1" friction="0.4 0.001 0.0001"/>
<geom name="ring" type="cylinder" size="{n(RING_R, RING_H / 2)}" pos="0 0 {n(RING_H / 2)}" friction="0.05 0.0001 0.00001"/>
{"".join(bodies)}</worldbody><actuator>{"".join(motors)}</actuator></mujoco>'''
