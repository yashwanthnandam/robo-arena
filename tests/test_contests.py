"""Problem packs, and the chip contest."""
import copy
import shutil
import subprocess

import pytest

from contests import packs
from contests.logic import TASKS, check, ripple_adder, score, verilog


def test_every_pack_describes_itself():
    p = packs()
    assert {"robots-v1", "robots-v2", "logic-adder4"} <= set(p)
    for pack in p.values():
        r = pack.rules()
        assert r["id"] == pack.id and r["title"]


def test_ripple_adder_is_right():
    s = score(ripple_adder())
    assert s["ok"] and s["correct"] == 1
    assert s["score"] == s["transistors"] * s["delay"]
    assert s["gates"] == 17


def test_wrong_design_gets_no_score():
    e = ripple_adder()
    e["gates"][0]["op"] = "OR"   # s0 = a0 or b0: wrong when both are 1
    s = score(e)
    assert s["ok"] and s["correct"] == pytest.approx(0.75)
    assert "score" not in s


def test_unused_gates_cost_nothing():
    e = ripple_adder()
    base = score(e)["transistors"]
    e["gates"].append({"id": "spare", "op": "NAND", "in": ["a0", "b0"]})
    assert score(e)["transistors"] == base


@pytest.mark.parametrize("bad,why", [
    (lambda e: e["gates"].insert(0, {"id": "z", "op": "AND", "in": ["s_0", "a1"]}), "earlier gate"),   # a loop or a later gate
    (lambda e: e["gates"].append({"id": "a0", "op": "NOT", "in": ["b0"]}), "new name"),
    (lambda e: e["gates"].append({"id": "q", "op": "MUX", "in": ["a0", "b0"]}), "op must be"),
    (lambda e: e["gates"].append({"id": "q", "op": "NOT", "in": ["a0", "b0"]}), "must list 1"),
    (lambda e: e["outputs"].pop("s4"), "outputs must give"),
    (lambda e: e.update(task="nope"), "task must be"),
])
def test_bad_entries_are_explained(bad, why):
    e = copy.deepcopy(ripple_adder())
    bad(e)
    errs = check(e)
    assert errs and any(why in x for x in errs), errs


def test_every_task_has_a_working_answer_checker():
    # a design that wires every output to a constant 0 is right exactly as often as the answer bit is 0
    for name, t in TASKS.items():
        zero = [{"id": "nz", "op": "NOT", "in": [t["inputs"][0]]}, {"id": "z", "op": "AND", "in": [t["inputs"][0], "nz"]}]
        s = score({"task": name, "name": "zero", "gates": zero, "outputs": {o: "z" for o in t["outputs"]}})
        assert s["ok"] and 0 < s["correct"] < 1


def test_verilog_export():
    v = verilog(ripple_adder())
    assert v.startswith("// Ripple carry") and "module adder4_ripple_carry" in v and v.strip().endswith("endmodule")
    assert v.count("wire g_") == 17


@pytest.mark.skipif(not shutil.which("iverilog"), reason="needs Icarus Verilog")
def test_verilog_compiles(tmp_path):
    f = tmp_path / "d.v"
    f.write_text(verilog(ripple_adder()))
    subprocess.run(["iverilog", "-o", str(tmp_path / "d"), str(f)], check=True)
