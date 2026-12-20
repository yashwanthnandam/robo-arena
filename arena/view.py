"""Puts a replay and the 3D viewer into one web page that works on its own, even offline."""
import json

from . import HERE


def page(replay):
    data = json.dumps(replay, separators=(",", ":")).replace("<", "\\u003c")   # names can't close the script tag
    three = (HERE / "vendor" / "three.min.js").read_text()
    html = (HERE / "viewer.html").read_text()
    for slot, text in (("ARENA_THREE_HERE", three), ("ARENA_REPLAY_HERE", data)):
        html = html.replace(slot, text, 1)
    return html
