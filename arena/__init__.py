"""Robo Arena core. See README.md for how the pieces fit."""
import json
from pathlib import Path

ENGINE = "0.1.0"
HERE = Path(__file__).parent
PARTS = json.loads((HERE / "parts.json").read_text())
RULES = json.loads((HERE / "rules.json").read_text())       # sumo
COMBAT = json.loads((HERE / "combat.json").read_text())     # robots with "class": "combat"
