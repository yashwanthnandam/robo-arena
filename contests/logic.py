"""A chip contest: design a circuit from logic gates that does a job, as small and fast as you can.

An entry is JSON:

    {"task": "adder4", "name": "Ripple", "gates": [{"id": "x0", "op": "XOR", "in": ["a0", "b0"]}, ...],
     "outputs": {"s0": "x0", ...}}

Gates may use the task's inputs and gates listed before them, so there are no loops. Every possible input is tried
(the tasks are small enough), so a design is either right or wrong. Right designs are ranked by size times delay,
counted in transistors and gate delays of plain CMOS gates. verilog() turns an entry into Verilog that real chip
tools (Yosys, OpenLane, Tiny Tapeout) accept.
"""
import re

# transistors, delay. Plain CMOS: NAND and NOR are the cheap ones, AND and OR are a NAND or NOR plus a NOT.
GATES = {"NOT": (2, 1, 1), "NAND": (4, 1, 2), "NOR": (4, 1, 2), "AND": (6, 2, 2), "OR": (6, 2, 2), "XOR": (8, 2, 2), "XNOR": (8, 2, 2)}
MAX_GATES = 2000
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}$")


def _bits(prefix, n):
    return [f"{prefix}{i}" for i in range(n)]


def _num(env, names):
    return sum(env[n] << i for i, n in enumerate(names))


TASKS = {
    "adder4": {"title": "4-bit adder", "about": "s = a + b. a0 and s0 are the lowest bits.",
               "inputs": _bits("a", 4) + _bits("b", 4), "outputs": _bits("s", 5),
               "do": lambda e: {"s": _num(e, _bits("a", 4)) + _num(e, _bits("b", 4))}},
    "mult3": {"title": "3-bit multiplier", "about": "p = a x b. a0 and p0 are the lowest bits.",
              "inputs": _bits("a", 3) + _bits("b", 3), "outputs": _bits("p", 6),
              "do": lambda e: {"p": _num(e, _bits("a", 3)) * _num(e, _bits("b", 3))}},
    "compare8": {"title": "8-bit comparator", "about": "gt = 1 when a > b, eq = 1 when a = b, as unsigned numbers.",
                 "inputs": _bits("a", 8) + _bits("b", 8), "outputs": ["gt", "eq"],
                 "do": lambda e: {"gt": int(_num(e, _bits("a", 8)) > _num(e, _bits("b", 8))), "eq": int(_num(e, _bits("a", 8)) == _num(e, _bits("b", 8)))}},
    "popcount7": {"title": "Count the ones", "about": "c = how many of the 7 inputs x0..x6 are 1.",
                  "inputs": _bits("x", 7), "outputs": _bits("c", 3), "do": lambda e: {"c": sum(e[n] for n in _bits("x", 7))}},
}


def check(entry):
    """[] when the entry can be scored, otherwise every problem found."""
    errs = []
    if not isinstance(entry, dict):
        return ["the entry must be a JSON object"]
    task = TASKS.get(entry.get("task"))
    if task is None:
        return [f"task must be one of {', '.join(TASKS)}"]
    if not isinstance(entry.get("name"), str) or not 1 <= len(entry["name"]) <= 40:
        errs.append("name must be text of 1 to 40 characters")
    gates, outs = entry.get("gates"), entry.get("outputs")
    if not isinstance(gates, list) or len(gates) > MAX_GATES:
        return errs + [f"gates must be a list of at most {MAX_GATES}"]
    known = set(task["inputs"])
    for i, g in enumerate(gates):
        where = f"gates[{i}]"
        if not isinstance(g, dict) or set(g) != {"id", "op", "in"}:
            errs.append(f"{where} must have exactly id, op and in")
            continue
        if not isinstance(g["id"], str) or not NAME.match(g["id"]) or g["id"] in known:
            errs.append(f"{where}.id must be a new name of letters, digits and _")
            continue
        if g["op"] not in GATES:
            errs.append(f"{where}.op must be one of {', '.join(GATES)}")
        elif not isinstance(g["in"], list) or len(g["in"]) != GATES[g["op"]][2]:
            errs.append(f"{where}.in must list {GATES[g['op']][2]} signals")
        else:
            errs += [f"{where}.in: {s!r} is not an input or an earlier gate" for s in g["in"] if s not in known]
        known.add(g["id"])
    if not isinstance(outs, dict) or set(outs) != set(task["outputs"]):
        errs.append(f"outputs must give exactly {', '.join(task['outputs'])}")
    else:
        errs += [f"outputs.{k}: {v!r} is not an input or a gate" for k, v in outs.items() if v not in known]
    return errs


def _inputs(task):
    """Every input combination at once: each signal is one big number with a bit per combination."""
    n = len(task["inputs"])
    rows = 1 << n
    env = {}
    for i, name in enumerate(task["inputs"]):
        block = (1 << (1 << i)) - 1          # 2^i ones, then 2^i zeros, repeated
        pattern, width = block << (1 << i), 1 << (i + 1)
        v = 0
        for start in range(0, rows, width):
            v |= pattern << start
        env[name] = v
    return env, rows, (1 << rows) - 1


def _expected(task, rows):
    want = {o: 0 for o in task["outputs"]}
    for r in range(rows):
        e = {n: (r >> i) & 1 for i, n in enumerate(task["inputs"])}
        for prefix, value in task["do"](e).items():
            names = [o for o in task["outputs"] if o == prefix or (o.startswith(prefix) and o[len(prefix):].isdigit())]
            for o in names:
                bit = (value >> int(o[len(prefix):])) & 1 if o != prefix else value
                want[o] |= bit << r
    return want


def score(entry):
    """{"ok", "correct" (share of input combinations right), "transistors", "delay", "score"}. Lower score is better; only right designs get one."""
    errs = check(entry)
    if errs:
        return {"ok": False, "errors": errs}
    task = TASKS[entry["task"]]
    env, rows, ones = _inputs(task)
    depth = {n: 0 for n in task["inputs"]}
    for g in entry["gates"]:
        a = [env[s] for s in g["in"]]
        v = {"NOT": lambda: ~a[0], "NAND": lambda: ~(a[0] & a[1]), "NOR": lambda: ~(a[0] | a[1]), "AND": lambda: a[0] & a[1],
             "OR": lambda: a[0] | a[1], "XOR": lambda: a[0] ^ a[1], "XNOR": lambda: ~(a[0] ^ a[1])}[g["op"]]()
        env[g["id"]] = v & ones
        depth[g["id"]] = GATES[g["op"]][1] + max(depth[s] for s in g["in"])
    want = _expected(task, rows)
    wrong = 0
    for o in task["outputs"]:
        wrong |= env[entry["outputs"][o]] ^ want[o]
    correct = 1 - bin(wrong).count("1") / rows
    used = _used(entry)
    transistors = sum(GATES[g["op"]][0] for g in entry["gates"] if g["id"] in used)
    delay = max(depth[entry["outputs"][o]] for o in task["outputs"])
    out = {"ok": True, "task": entry["task"], "correct": round(correct, 6), "gates": len(used), "transistors": transistors, "delay": delay}
    if correct == 1:
        out["score"] = transistors * delay
    return out


def _used(entry):
    """Gates an output depends on. Unused gates cost nothing, as a chip tool would remove them."""
    by = {g["id"]: g for g in entry["gates"]}
    todo, seen = list(entry["outputs"].values()), set()
    while todo:
        s = todo.pop()
        if s in by and s not in seen:
            seen.add(s)
            todo += by[s]["in"]
    return seen


def verilog(entry):
    """The design as a Verilog module, for real chip tools."""
    errs = check(entry)
    if errs:
        raise ValueError("; ".join(errs))
    task = TASKS[entry["task"]]
    ops = {"NOT": "~{0}", "NAND": "~({0} & {1})", "NOR": "~({0} | {1})", "AND": "{0} & {1}", "OR": "{0} | {1}", "XOR": "{0} ^ {1}", "XNOR": "~({0} ^ {1})"}
    mod = re.sub(r"\W", "_", entry["name"]).lower() or "design"
    lines = [f"// {entry['name']}: {task['title']}. Made by Robo Arena from a gate list.",
             f"module {entry['task']}_{mod} (", "  input wire " + ", ".join(task["inputs"]) + ",", "  output wire " + ", ".join(task["outputs"]), ");"]
    used = _used(entry)
    for g in entry["gates"]:
        if g["id"] in used:
            lines.append(f"  wire g_{g['id']} = {ops[g['op']].format(*(s if s in task['inputs'] else 'g_' + s for s in g['in']))};")
    lines += [f"  assign {o} = {(lambda s: s if s in task['inputs'] else 'g_' + s)(entry['outputs'][o])};" for o in task["outputs"]]
    return "\n".join(lines + ["endmodule", ""])


def ripple_adder():
    """A plain answer to adder4, as an example and for the tests."""
    gates, carry = [], None
    for i in range(4):
        a, b = f"a{i}", f"b{i}"
        if carry is None:
            gates += [{"id": "s_0", "op": "XOR", "in": [a, b]}, {"id": "c_0", "op": "AND", "in": [a, b]}]
        else:
            gates += [{"id": f"p_{i}", "op": "XOR", "in": [a, b]}, {"id": f"s_{i}", "op": "XOR", "in": [f"p_{i}", carry]},
                      {"id": f"g_{i}", "op": "AND", "in": [a, b]}, {"id": f"t_{i}", "op": "AND", "in": [f"p_{i}", carry]},
                      {"id": f"c_{i}", "op": "OR", "in": [f"g_{i}", f"t_{i}"]}]
        carry = f"c_{i}"
    return {"task": "adder4", "name": "Ripple carry", "gates": gates, "outputs": {**{f"s{i}": f"s_{i}" for i in range(4)}, "s4": "c_3"}}
