#!/usr/bin/env python3
"""
Микро-абляция весов 39/40 на базе routing_only (база — propdesk_engine_final.json).
Пишет DRIFTER_ROUTING_WEIGHTS_MICRO_ABLATION.md в корень (локальный артефакт).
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

# Отклонённый DRIFTER-pass (для абляции поверх routing_only baseline)
W39_C_NEW = {
    "RSK": 0,
    "SYS": 0,
    "DPT": 0,
    "LVG": -1,
    "PAT": 1,
    "IMP": -2,
    "INT": 0,
    "NAV": -1,
    "ADP": 0,
    "INN": 0,
    "CTRL": -1,
    "RES": 0,
}
W39_D_NEW = {
    "RSK": 0,
    "SYS": -1,
    "DPT": 0,
    "LVG": -1,
    "PAT": 1,
    "IMP": -2,
    "INT": 0,
    "NAV": -1,
    "ADP": 0,
    "INN": 0,
    "CTRL": -1,
    "RES": 0,
}
W40_C_NEW = {
    "RSK": 0,
    "SYS": -1,
    "DPT": 0,
    "LVG": 0,
    "PAT": 0,
    "IMP": -1,
    "INT": 0,
    "NAV": 0,
    "ADP": 0,
    "INN": 0,
    "CTRL": -1,
    "RES": 0,
}
W40_D_NEW = {
    "RSK": 0,
    "SYS": -1,
    "DPT": 0,
    "LVG": -1,
    "PAT": 1,
    "IMP": -2,
    "INT": 0,
    "NAV": 0,
    "ADP": 0,
    "INN": 0,
    "CTRL": -1,
    "RES": 0,
}


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _scene(cfg: dict, sid: int) -> dict:
    for s in cfg["scenes"]:
        if int(s["id"]) == sid:
            return s
    raise KeyError(sid)


def apply_weight_patch(
    cfg: dict,
    opt_39c: bool,
    opt_39d: bool,
    opt_40c: bool,
    opt_40d: bool,
) -> None:
    if opt_39c:
        _scene(cfg, 39)["weights"]["C"] = copy.deepcopy(W39_C_NEW)
    if opt_39d:
        _scene(cfg, 39)["weights"]["D"] = copy.deepcopy(W39_D_NEW)
    if opt_40c:
        _scene(cfg, 40)["weights"]["C"] = copy.deepcopy(W40_C_NEW)
    if opt_40d:
        _scene(cfg, 40)["weights"]["D"] = copy.deepcopy(W40_D_NEW)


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
    return {"top1": state.get("top1"), "top2": state.get("top2")}


def run_drifter_block(n_seeds: int, base_seed: int) -> Tuple[int, int, str, bool]:
    """clean hits, noisy hits, top2 summary string, UNSINKABLE is dominant top2."""
    top2c: Counter = Counter()
    clean = noisy = 0
    arch = "DRIFTER"
    for i in range(n_seeds):
        s = base_seed + i * 31 + _arch_seed_salt(arch)
        r1 = run_session(s, f"micro_c_{i}", lambda st, rng, aa=arch: greedy_target(st, aa))
        if r1["top1"] == arch:
            clean += 1
        if r1.get("top2"):
            top2c[str(r1["top2"])] += 1
        r2 = run_session(
            s + 99_999,
            f"micro_n_{i}",
            lambda st, rng, aa=arch: noisy_target(st, aa, rng),
        )
        if r2["top1"] == arch:
            noisy += 1
    mc = top2c.most_common(1)
    top2s = f"{mc[0][0]} ({mc[0][1]})" if mc else "—"
    unsink_leads = bool(mc and mc[0][0] == "UNSINKABLE")
    return clean, noisy, top2s, unsink_leads


MICRO_SPECS: List[Tuple[str, bool, bool, bool, bool]] = [
    ("routing_only_baseline", False, False, False, False),
    ("39C_only", True, False, False, False),
    ("39D_only", False, True, False, False),
    ("39C+39D", True, True, False, False),
    ("40D_only", False, False, False, True),
    ("40C_only", False, False, True, False),
    ("40C+40D", False, False, True, True),
    ("all_39_40_weights", True, True, True, True),
]


def main() -> None:
    import propdesk_engine_runtime as pe

    with open(MASTER_PATH, "r", encoding="utf-8") as f:
        master = json.load(f)

    n_seeds = 50
    base_seed = 70_000

    lines: List[str] = []
    lines.append("# Микро-абляция весов 39/40 (база: routing_only)")
    lines.append("")
    lines.append(
        f"- Канон на диске: **routing_only** (drift_pressure + новые стадии; таргеты DRIFTER SYS/LVG/NAV=0; веса 39/40 legacy)."
    )
    lines.append(f"- Сиды: **{n_seeds}**, base_seed={base_seed}, greedy/noisy к **DRIFTER**.")
    lines.append("")
    lines.append(
        "| config | DRIFTER clean | DRIFTER noisy | most common top2 (clean runs) | UNSINKABLE #1 top2? |"
    )
    lines.append("|--------|---------------|---------------|--------------------------------|---------------------|")

    rows_out: List[dict] = []

    for name, o39c, o39d, o40c, o40d in MICRO_SPECS:
        cfg = copy.deepcopy(master)
        apply_weight_patch(cfg, o39c, o39d, o40c, o40d)
        fd, tmp_path = tempfile.mkstemp(suffix=".json", prefix="propdesk_micro_")
        os.close(fd)
        try:
            with open(tmp_path, "w", encoding="utf-8") as out:
                json.dump(cfg, out, ensure_ascii=False)
            pe.set_engine_source(tmp_path)
            c, n, t2, u = run_drifter_block(n_seeds, base_seed)
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

        flag = "**да**" if u else "нет"
        lines.append(f"| {name} | {c}/{n_seeds} | {n}/{n_seeds} | {t2} | {flag} |")
        rows_out.append(
            {"name": name, "clean": c, "noisy": n, "top2": t2, "unsink_top2": u}
        )

    lines.append("")
    lines.append("## Краткий вывод (авто)")
    lines.append("")

    base = next(r for r in rows_out if r["name"] == "routing_only_baseline")
    bc, bn = base["clean"], base["noisy"]

    helps = [r["name"] for r in rows_out if r["name"] != "routing_only_baseline" and r["clean"] > bc]
    hurts = [r["name"] for r in rows_out if r["name"] != "routing_only_baseline" and r["clean"] < bc]
    unsink = [r["name"] for r in rows_out if r["unsink_top2"]]

    lines.append(f"- **Лучше baseline по DRIFTER clean:** {helps or '—'}")
    lines.append(f"- **Хуже baseline по DRIFTER clean:** {hurts or '—'}")
    lines.append(f"- **Главный top2 = UNSINKABLE:** {unsink or '—'}")
    lines.append("")
    lines.append(
        "**Минимальный пакет (эвристика):** оставить только те одиночные патчи, что дают clean > baseline и не ставят UNSINKABLE на первое место top2; "
        "комбинации проверять отдельно, если нужны."
    )

    out_path = os.path.join(_ROOT, "DRIFTER_ROUTING_WEIGHTS_MICRO_ABLATION.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out_path)

    pe.set_engine_source(MASTER_PATH)


if __name__ == "__main__":
    main()
