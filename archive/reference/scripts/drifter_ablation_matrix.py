#!/usr/bin/env python3
"""
Ablation matrix for DRIFTER-pass layers (does not modify propdesk_engine_final.json).
Writes DRIFTER_ABLATION_REPORT.md in repo root (local artifact; canonical state is propdesk_engine_final.json).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from typing import Any, Callable, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)

MASTER_PATH = os.path.join(_ROOT, "propdesk_engine_final.json")

# --- Pre-DRIFTER-pass drift package (stages were in JSON; flat must_show_by used by old runtime) ---
STAGES_OLD: List[dict] = [
    {"stage": "core", "must_show_by": 7, "scene_ids": [12, 15, 24, 39]},
    {"stage": "mid", "must_show_by": 9, "scene_ids": [28, 29, 40]},
    {"stage": "late", "must_show_by": 11, "scene_ids": [37, 38]},
]

# Pre-pass scene weights (39 / 40 options only)
W39_C_OLD = {
    "RSK": 0,
    "SYS": 1,
    "DPT": 0,
    "LVG": 0,
    "PAT": 1,
    "IMP": 0,
    "INT": 0,
    "NAV": 0,
    "ADP": 0,
    "INN": 0,
    "CTRL": 0,
    "RES": 0,
}
W39_D_OLD = {
    "RSK": -1,
    "SYS": -1,
    "DPT": 0,
    "LVG": 0,
    "PAT": 1,
    "IMP": -1,
    "INT": 0,
    "NAV": 0,
    "ADP": -1,
    "INN": 0,
    "CTRL": 0,
    "RES": 0,
}
W40_C_OLD = {
    "RSK": 0,
    "SYS": 0,
    "DPT": 0,
    "LVG": 0,
    "PAT": 0,
    "IMP": 0,
    "INT": 0,
    "NAV": 0,
    "ADP": -1,
    "INN": -1,
    "CTRL": 0,
    "RES": 0,
}
W40_D_OLD = {
    "RSK": 0,
    "SYS": 0,
    "DPT": 0,
    "LVG": 0,
    "PAT": 1,
    "IMP": -1,
    "INT": 0,
    "NAV": 0,
    "ADP": 0,
    "INN": 0,
    "CTRL": 0,
    "RES": 0,
}

DRIFTER_TARGETS_OLD = {"SYS": 0.0, "LVG": 0.0, "NAV": 0.0}


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _scene(cfg: dict, sid: int) -> dict:
    for s in cfg["scenes"]:
        if int(s["id"]) == sid:
            return s
    raise KeyError(sid)


def apply_routing_old(cfg: dict) -> None:
    act = cfg["branching"]["packages"]["activation"]
    act.pop("drift_pressure", None)
    drift = cfg["branching"]["packages"]["definitions"]["drift"]
    drift["must_show_by"] = 9
    drift["stages"] = copy.deepcopy(STAGES_OLD)


def apply_weights_old(cfg: dict) -> None:
    s39 = _scene(cfg, 39)
    s40 = _scene(cfg, 40)
    s39["weights"]["C"] = copy.deepcopy(W39_C_OLD)
    s39["weights"]["D"] = copy.deepcopy(W39_D_OLD)
    s40["weights"]["C"] = copy.deepcopy(W40_C_OLD)
    s40["weights"]["D"] = copy.deepcopy(W40_D_OLD)


def apply_targets_old(cfg: dict) -> None:
    for a in cfg["archetypes"]:
        if a["code"] == "DRIFTER":
            for k, v in DRIFTER_TARGETS_OLD.items():
                a["targets"][k] = v
            break


def build_config(master: dict, routing: bool, weights: bool, targets: bool) -> dict:
    cfg = copy.deepcopy(master)
    if not routing:
        apply_routing_old(cfg)
    if not weights:
        apply_weights_old(cfg)
    if not targets:
        apply_targets_old(cfg)
    return cfg


# --- regression helpers (aligned with full_regression_post_31a_38a) ---
def _clone(state: dict) -> dict:
    return json.loads(json.dumps(state, ensure_ascii=False))


def greedy_target(state: dict, target: str) -> str:
    import propdesk_engine_runtime as pe

    eng = pe.load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    best_o, best_sim = opts[0], -1.0
    for o in opts:
        st = _clone(state)
        st = pe.processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        if sims.get(target, 0.0) > best_sim:
            best_sim = sims.get(target, 0.0)
            best_o = o
    return best_o


def noisy_target(state: dict, target: str, rng) -> str:
    import propdesk_engine_runtime as pe

    eng = pe.load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    scored = []
    for o in opts:
        st = _clone(state)
        st = pe.processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        scored.append((o, sims.get(target, 0.0)))
    scored.sort(key=lambda x: -x[1])
    if rng.random() >= 0.17:
        return scored[0][0]
    if len(scored) >= 2 and rng.random() < 0.7:
        return scored[1][0]
    return rng.choice([x[0] for x in scored[1:]]) if len(scored) > 1 else scored[0][0]


def run_session(seed: int, pid: str, choose: Callable) -> Dict[str, Any]:
    import random

    import propdesk_engine_runtime as pe

    rng = random.Random(seed ^ 0xABCDEF)
    state = pe.initSession(pid, seed)
    while not state.get("finished"):
        opt = choose(state, rng)
        state = pe.processAnswer(state, opt)
    return {
        "top1": state.get("top1"),
        "top2": state.get("top2"),
    }


def run_matrix_for_config(archetypes: List[str], n_seeds: int, base_seed: int) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Returns (summary dict, per-arch rows)."""
    total = len(archetypes) * n_seeds
    clean_hits = noisy_hits = 0
    drifter_confusion = Counter()
    drifter_clean = drifter_noisy = 0
    rows = []

    for arch in archetypes:
        c_arch = n_arch = 0
        conf_arch = Counter()
        for i in range(n_seeds):
            s = base_seed + i * 31 + _arch_seed_salt(arch)
            r1 = run_session(s, f"ab_c_{arch}_{i}", lambda st, rng, aa=arch: greedy_target(st, aa))
            if r1["top1"] == arch:
                clean_hits += 1
                c_arch += 1
            if arch == "DRIFTER" and r1.get("top2"):
                drifter_confusion[str(r1["top2"])] += 1
            if r1.get("top2"):
                conf_arch[str(r1["top2"])] += 1
            r2 = run_session(
                s + 99_999,
                f"ab_n_{arch}_{i}",
                lambda st, rng, aa=arch: noisy_target(st, aa, rng),
            )
            if r2["top1"] == arch:
                noisy_hits += 1
                n_arch += 1
        if arch == "DRIFTER":
            drifter_clean = c_arch
            drifter_noisy = n_arch
        mc = conf_arch.most_common(1)
        conf_s = f"{mc[0][0]} ({mc[0][1]})" if mc else "—"
        rows.append((arch, c_arch, n_arch, conf_s))

    d_mc = drifter_confusion.most_common(1)
    d_conf = f"{d_mc[0][0]} ({d_mc[0][1]})" if d_mc else "—"

    summary = {
        "clean_acc": clean_hits / total,
        "noisy_acc": noisy_hits / total,
        "clean_hits": clean_hits,
        "noisy_hits": noisy_hits,
        "total": total,
        "drifter_clean": drifter_clean,
        "drifter_noisy": drifter_noisy,
        "drifter_confusion": d_conf,
        "n_seeds": n_seeds,
    }
    return summary, dict(rows=rows)


CONFIG_SPECS: List[Tuple[str, bool, bool, bool]] = [
    ("baseline_before_drifter_pass", False, False, False),
    ("routing_only", True, False, False),
    ("weights_only", False, True, False),
    ("targets_only", False, False, True),
    ("routing+weights", True, True, False),
    ("routing+targets", True, False, True),
    ("all_changes", True, True, True),
]


def main() -> None:
    with open(MASTER_PATH, "r", encoding="utf-8") as f:
        master = json.load(f)
    archetypes = [a["code"] for a in master["archetypes"]]
    n_seeds = 50
    base_seed = 70_000

    import propdesk_engine_runtime as pe

    lines: List[str] = []
    lines.append("# DRIFTER-pass ablation matrix")
    lines.append("")
    lines.append(f"- Сиды: **{n_seeds}** на архетип (как в full regression), base_seed={base_seed}.")
    lines.append("- **baseline** = routing+weights+targets откатаны к состоянию до DRIFTER-pass (см. константы в `archive/reference/scripts/drifter_ablation_matrix.py`).")
    lines.append("- **all_changes** = текущий `propdesk_engine_final.json` без патчей.")
    lines.append("")
    lines.append("## Сводка по конфигурациям")
    lines.append("")
    lines.append(
        "| config | 10-arch clean | 10-arch noisy | DRIFTER clean | DRIFTER noisy | DRIFTER top2 confusion (clean) |"
    )
    lines.append("|--------|---------------|---------------|---------------|---------------|--------------------------------|")

    all_rows_detail: List[str] = []

    for name, r, w, t in CONFIG_SPECS:
        cfg = build_config(master, r, w, t)
        tmp_path: str | None = None
        if name == "all_changes":
            pe.set_engine_source(MASTER_PATH)
        else:
            fd, tmp_path = tempfile.mkstemp(suffix=".json", prefix="propdesk_ablation_")
            os.close(fd)
            with open(tmp_path, "w", encoding="utf-8") as out:
                json.dump(cfg, out, ensure_ascii=False)
            pe.set_engine_source(tmp_path)

        summ, detail = run_matrix_for_config(archetypes, n_seeds, base_seed)

        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

        lines.append(
            f"| {name} | {summ['clean_hits']}/{summ['total']} ({summ['clean_acc']:.1%}) | "
            f"{summ['noisy_hits']}/{summ['total']} ({summ['noisy_acc']:.1%}) | "
            f"{summ['drifter_clean']}/{n_seeds} | {summ['drifter_noisy']}/{n_seeds} | {summ['drifter_confusion']} |"
        )
        all_rows_detail.append(f"\n### {name}\n")
        for row in detail["rows"]:
            a, c, n, conf = row
            all_rows_detail.append(f"- **{a}**: clean {c}/{n_seeds}, noisy {n}/{n_seeds}, top2 clean: {conf}\n")

    lines.append("")
    lines.append("## Детализация: clean/noisy по архетипам")
    lines.append("".join(all_rows_detail))

    lines.append("\n## Fallback-план (не применён)\n")
    lines.append(
        "- Оставить **drift_pressure** + **staged must_show**.\n"
        "- **DRIFTER** targets SYS/LVG/NAV → **0**.\n"
        "- Смягчить **39C/39D/40D**: убрать **LVG− / NAV−**.\n"
        "- **40C** откатить полностью.\n"
    )

    out_path = os.path.join(_ROOT, "DRIFTER_ABLATION_REPORT.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out_path)

    # Вернуть исходный JSON в кэш движка
    pe.set_engine_source(MASTER_PATH)


if __name__ == "__main__":
    main()
