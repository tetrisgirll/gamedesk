#!/usr/bin/env python3
"""
Подставить в propdesk_engine_final.json только сцены из packs/drifter/drifter_scene_pack_v3_final.json (new_scenes).
Маршрутизацию, drift/governance, архетипы не трогает — только замена/добавление записей scenes по id.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
PACK = _ROOT / "packs" / "drifter" / "drifter_scene_pack_v3_final.json"
FINAL = _ROOT / "propdesk_engine_final.json"


def main() -> int:
    if not PACK.is_file():
        print("missing", PACK, file=sys.stderr)
        return 1
    if not FINAL.is_file():
        print("missing", FINAL, file=sys.stderr)
        return 1
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    new_scenes = pack.get("new_scenes")
    if not isinstance(new_scenes, list) or not new_scenes:
        print("pack.new_scenes empty", file=sys.stderr)
        return 1
    data = json.loads(FINAL.read_text(encoding="utf-8"))
    scenes = data.get("scenes")
    if not isinstance(scenes, list):
        print("engine.scenes not a list", file=sys.stderr)
        return 1
    by_id = {int(s["id"]): i for i, s in enumerate(scenes) if "id" in s}
    for sc in new_scenes:
        if not isinstance(sc, dict) or "id" not in sc:
            continue
        sid = int(sc["id"])
        if sid in by_id:
            scenes[by_id[sid]] = sc
        else:
            scenes.append(sc)
            by_id[sid] = len(scenes) - 1
    scenes.sort(key=lambda s: int(s["id"]))
    data["scenes"] = scenes
    FINAL.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("OK:", FINAL, "scenes from", PACK)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
