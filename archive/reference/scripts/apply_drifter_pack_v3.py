#!/usr/bin/env python3
"""Влить DRIFTER pack v3 в propdesk_engine_final.json (источник сцен — packs/drifter/drifter_scene_pack_v3_final.json)."""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
FINAL = _ROOT / "propdesk_engine_final.json"
PACK_OUT = _ROOT / "packs" / "drifter" / "drifter_scene_pack_v3_final.json"

# Сцены 43–46 в PACK_OUT; 41–42 уже в propdesk_engine_final.json. Для только сцен без маршрута: sync_engine_scenes_from_pack.py


def _load_pack_scenes_by_id() -> dict[int, dict]:
    doc = json.loads(PACK_OUT.read_text(encoding="utf-8"))
    scenes = doc.get("new_scenes") or []
    out = {}
    for s in scenes:
        if isinstance(s, dict) and "id" in s:
            out[int(s["id"])] = s
    for sid in (43, 44, 45, 46):
        if sid not in out:
            raise SystemExit(f"pack missing scene id {sid} in {PACK_OUT}")
    return out



def main() -> None:
    data = json.loads(FINAL.read_text(encoding="utf-8"))
    scenes = data["scenes"]
    by_id = {s["id"]: i for i, s in enumerate(scenes)}

    pack_scenes = _load_pack_scenes_by_id()
    for sid in (43, 44, 45, 46):
        new_sc = pack_scenes[sid]
        if sid in by_id:
            scenes[by_id[sid]] = deepcopy(new_sc)
        else:
            scenes.append(deepcopy(new_sc))
    scenes.sort(key=lambda s: s["id"])

    # Drift package
    drift = data["branching"]["packages"]["definitions"]["drift"]
    drift["scene_ids"] = [12, 15, 24, 28, 29, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46]
    drift["must_show_by"] = 11
    drift["stages"] = [
        {"stage": "core", "must_show_by": 7, "scene_ids": [39, 40, 12, 15, 41, 43, 44, 45]},
        {"stage": "mid", "must_show_by": 9, "scene_ids": [28, 29, 42, 46]},
        {"stage": "late", "must_show_by": 11, "scene_ids": [37, 38]},
    ]

    gov = data["branching"]["packages"]["definitions"]["governance"]
    gov["scene_ids"] = sorted(set(gov["scene_ids"] + [41, 43, 44, 45, 46]))

    # Anchors
    anchors = data["branching"]["anchors"]
    for a in anchors:
        if a["id"] == "control_ownership":
            a["scene_ids"] = sorted(set(a["scene_ids"] + [41, 43, 44, 45, 46]))
    integrity_nav = {"id": "integrity_navigation", "deadline": 9, "scene_ids": [43]}
    if not any(x["id"] == "integrity_navigation" for x in anchors):
        anchors.append(integrity_nav)
    else:
        for a in anchors:
            if a["id"] == "integrity_navigation":
                a["scene_ids"] = sorted(set(a.get("scene_ids", []) + [43]))

    # Phases
    for ph in data["branching"]["phases"]:
        name = ph["name"]
        pool = ph.get("base_pool")
        if not isinstance(pool, list):
            continue
        if name == "SEPARATION" or name == "CONFIRMATION":
            for sid in (44, 45, 46):
                if sid not in pool:
                    pool.append(sid)
            pool.sort()
        # EARLY_PROFILE: только 41 по ТЗ; 41 уже есть

    # Cooldown groups
    cg = data["branching"]["routing"]["bonuses_and_penalties"]["cooldown_groups"]
    cg["ownership_vacuum"] = {"scene_ids": [41, 44], "lookback": 5, "penalty": 0.55}
    cg["backlog_escape"] = {"scene_ids": [40], "lookback": 5, "penalty": 0.55}
    cg["reporting_methodology"] = {"scene_ids": [43], "lookback": 5, "penalty": 0.55}
    cg["workaround_limbo"] = {"scene_ids": [45], "lookback": 5, "penalty": 0.55}
    cg["exception_registry"] = {"scene_ids": [46], "lookback": 5, "penalty": 0.55}

    # scene_membership: replace 43 row, add 44–46
    sm = data["branching"]["packages"]["scene_membership"]
    sm = [x for x in sm if x["scene_id"] not in (43, 44, 45, 46)]
    sm.extend(
        [
            {
                "scene_id": 43,
                "title": pack_scenes[43]["title"],
                "bucket": "integrity_navigation",
                "packages": ["governance", "drift"],
                "min_turn": 7,
            },
            {
                "scene_id": 44,
                "title": pack_scenes[44]["title"],
                "bucket": "control_ownership",
                "packages": ["governance", "drift"],
                "min_turn": 6,
            },
            {
                "scene_id": 45,
                "title": pack_scenes[45]["title"],
                "bucket": "control_ownership",
                "packages": ["governance", "drift"],
                "min_turn": 7,
            },
            {
                "scene_id": 46,
                "title": pack_scenes[46]["title"],
                "bucket": "integrity_navigation",
                "packages": ["governance", "drift"],
                "min_turn": 7,
            },
        ]
    )
    sm.sort(key=lambda x: x["scene_id"])
    data["branching"]["packages"]["scene_membership"] = sm

    mo = data["branching"].setdefault("scene_overrides", {}).setdefault("min_turn", {})
    mo["44"] = 6
    mo["45"] = 7
    mo["46"] = 7
    mo["43"] = 7

    FINAL.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("OK:", FINAL, "(scenes from", PACK_OUT, ")")


if __name__ == "__main__":
    main()
