#!/usr/bin/env python3
import json
from pathlib import Path

p = Path(__file__).resolve().parent / "propdesk_engine_final.json"
data = json.loads(p.read_text(encoding="utf-8"))

assert data["game_rules"]["start_scene_id"] == 6, "start scene must be 6"
assert data["game_rules"]["max_turns"] == 16, "max turns must be 16"
assert sorted(data["game_rules"]["final_scene_ids"]) == [33, 34], "final scenes must be 33 and 34"

scenes = data["scenes"]
scene_ids = {s["id"] for s in scenes}
assert 6 in scene_ids and 33 in scene_ids and 34 in scene_ids, "key scenes missing"

# Archived scene 5
scene5 = next(s for s in scenes if s["id"] == 5)
assert scene5["active"] is False, "scene 5 should be archived/inactive"

# Forbidden same-run pairs
pairs = {tuple(pair) for pair in data["game_rules"]["forbidden_same_run_pairs"]}
assert (4, 35) in pairs and (16, 25) in pairs, "forbidden pairs missing"

# Package names
pkg_names = set(data["branching"]["packages"]["definitions"].keys())
expected = {"tech", "governance", "power", "risk", "drift"}
assert expected.issubset(pkg_names), f"missing packages: {expected - pkg_names}"

# CONTROL_FREAK sanity in the simplified final map
cf = next(a for a in data["archetypes"] if a["code"] == "CONTROL_FREAK")
targets = cf["targets"]
assert targets["CTRL"] > 0, "CONTROL_FREAK must have positive CTRL target"
assert targets["LVG"] < 0, "CONTROL_FREAK must have negative LVG target"
assert targets["NAV"] < 0, "CONTROL_FREAK must have negative NAV target"
assert targets["ADP"] <= 0, "CONTROL_FREAK should not be ADP-positive in final map"
assert targets["DPT"] <= 0.2, "CONTROL_FREAK should not be tech-heavy in final map"

# Basic branching sanity
phases = data["branching"]["phases"]
assert phases[0]["base_pool"] == [6], "first phase should start at scene 6"

print("propdesk_engine_final.json: basic verification passed")
