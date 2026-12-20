"""Puts a replay and the 3D viewer into one web page that works on its own, even offline."""
import json

from . import HERE


def page(replay):
    """replay: one match, or a list of matches to choose from."""
    data = json.dumps(replay, separators=(",", ":")).replace("<", "\\u003c")   # names can't close the script tag
    html = (HERE / "viewer.html").read_text()
    # The replay goes in last, so a robot's name can never be mistaken for a slot
    for slot, text in (("ARENA_THREE_HERE", (HERE / "vendor" / "three.min.js").read_text()), ("ARENA_SCENE_HERE", (HERE / "viewer_scene.js").read_text()),
                       ("ARENA_SOUND_HERE", (HERE / "viewer_sound.js").read_text()), ("ARENA_REPLAY_HERE", data)):
        html = html.replace(slot, text, 1)
    return html
