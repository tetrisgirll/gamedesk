#!/usr/bin/env python3
"""Полный регресс baseline-пакета; опционально пишет REGRESSION_REPORT_POST_31A_38A.md в корень (не храним в репо)."""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from collections import Counter
from typing import Any, Callable, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))
os.environ.pop("PROPDESK_CLASSIFIER_RESEARCH", None)
os.environ.pop("PROPDESK_CLASSIFIER_MODE", None)

from propdesk_engine_runtime import EngineState, initSession, load_engine, processAnswer  # noqa: E402

from run_propdesk_engine_checks import simulate  # noqa: E402


def make_policy_chooser(eng, policy_key: str):
    pol = eng.scenario_policies[policy_key]
    explicit = {int(k): v for k, v in pol.get("explicit_choices", {}).items()}

    def score_from_idx(idx: dict) -> float:
        if policy_key == "hard_micromanager_v2":
            return (
                2.2 * idx["CTRL"]
                + 1.0 * idx["SYS"]
                - 1.4 * idx["LVG"]
                - 1.3 * idx["NAV"]
                - 0.8 * idx["ADP"]
                - 0.4 * idx["INN"]
                - 0.4 * idx["DPT"]
                + 0.3 * idx["IMP"]
            )
        if policy_key == "protective_controller":
            return (
                1.5 * idx["INT"]
                + 1.1 * idx["RES"]
                + 0.9 * idx["SYS"]
                + 0.5 * idx["LVG"]
                + 0.3 * idx["PAT"]
                - 0.6 * idx["RSK"]
                - 0.4 * idx["CTRL"]
                + 0.2 * idx["NAV"]
            )
        if policy_key == "power_controller":
            return (
                1.4 * idx["IMP"]
                + 1.2 * idx["NAV"]
                + 0.9 * idx["CTRL"]
                + 0.7 * idx["RSK"]
                + 0.4 * idx["SYS"]
                - 0.8 * idx["LVG"]
                - 0.2 * idx["PAT"]
            )
        raise ValueError(policy_key)

    def choose(scene_ui: dict, state: dict) -> str:
        sid = int(scene_ui["id"])
        if sid in explicit:
            return explicit[sid]
        scene = eng.scenes_by_id[sid]
        opts = ["A", "B", "C", "D"]
        best_opt = "A"
        best_score = None
        for o in opts:
            weights = scene["weights"].get(o, {})
            projected_scores = {
                t: state["traitScores"][t] + float(weights.get(t, 0.0)) for t in eng.trait_codes
            }
            cap_add = eng.scene_cap_contrib[sid]
            projected_caps = {
                t: state["traitCaps"][t] + float(cap_add.get(t, 0.0)) for t in eng.trait_codes
            }
            projected_idx = {}
            for t in eng.trait_codes:
                cap = projected_caps[t]
                raw = 0.0 if cap <= 0 else projected_scores[t] / cap
                projected_idx[t] = max(-1.0, min(1.0, raw))
            sc = score_from_idx(projected_idx)
            if best_score is None or sc > best_score:
                best_score = sc
                best_opt = o
        return best_opt

    return choose


def _clone(state: EngineState) -> EngineState:
    return json.loads(json.dumps(state, ensure_ascii=False))


def greedy_target(state: EngineState, target: str) -> str:
    eng = load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    best_o, best_sim = opts[0], -1.0
    for o in opts:
        st = _clone(state)
        st = processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        if sims.get(target, 0.0) > best_sim:
            best_sim = sims.get(target, 0.0)
            best_o = o
    return best_o


def noisy_target(state: EngineState, target: str, rng: random.Random, noise: float = 0.17) -> str:
    eng = load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    scored = []
    for o in opts:
        st = _clone(state)
        st = processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        scored.append((o, sims.get(target, 0.0)))
    scored.sort(key=lambda x: -x[1])
    if rng.random() >= noise:
        return scored[0][0]
    if len(scored) >= 2 and rng.random() < 0.7:
        return scored[1][0]
    return rng.choice([x[0] for x in scored[1:]]) if len(scored) > 1 else scored[0][0]


def run_session(
    seed: int,
    pid: str,
    choose: Callable[[EngineState, random.Random], str],
) -> Dict[str, Any]:
    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(pid, seed)
    while not state.get("finished"):
        opt = choose(state, rng)
        state = processAnswer(state, opt)
    return {
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidence": float(state.get("confidence") or 0.0),
        "finish_turn": int(state.get("turn", 0)),
        "final_scene_id": state.get("finalSceneId"),
    }


def main() -> None:
    lines: List[str] = []
    lines.append("# Регресс после 31A / 38A")
    lines.append("")

    sync_py = os.path.join(_SCRIPTS_DIR, "sync_scoring_weights_from_json.py")
    sr = subprocess.run([sys.executable, sync_py], cwd=_ROOT, capture_output=True, text=True, timeout=120)
    sync_ok = sr.returncode == 0
    lines.append("## A. Синхронизация source of truth")
    lines.append("")
    lines.append("- **JSON:** `propdesk_engine_final.json` (основной файл движка).")
    lines.append(
        "- **Excel:** `scenes_engine_v4_simple.xlsx` → **Scoring_Weights** (числа из JSON; тексты колонок без изменений)."
    )
    lines.append(f"- `python3 archive/reference/scripts/sync_scoring_weights_from_json.py` → **{'OK' if sync_ok else 'FAIL'}**")
    lines.append("")
    lines.append("```")
    lines.append((sr.stdout or sr.stderr or "").strip() or "(no output)")
    lines.append("```")
    lines.append("")

    vr = subprocess.run(
        [sys.executable, os.path.join(_ROOT, "propdesk_engine_final_verify.py")],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    static_ok = vr.returncode == 0

    eng = load_engine()
    seed = 12345

    def choose_always_A(scene_ui: dict, state: dict) -> str:
        return "A"

    baseline_snap, baseline_route, _ = simulate("baseline", seed, choose_always_A)
    used = baseline_snap.get("usedSceneIds") or []
    start_ok = baseline_route[0] == int(eng.game_rules["start_scene_id"])
    scene5_ok = 5 not in baseline_route
    final_turn = int(baseline_snap["turn"])
    final_not_early = final_turn >= 12
    final_by_16 = final_turn <= int(eng.game_rules["max_turns"])
    forbidden_4_35 = not (4 in baseline_route and 35 in baseline_route)
    forbidden_16_25 = not (16 in baseline_route and 25 in baseline_route)
    no_repeats = len(used) == len(set(used)) and len(baseline_route) == len(set(baseline_route))
    bucket_info = baseline_snap.get("bucket_check_result_turn4")
    bucket_3diff_ok = bool(bucket_info and bucket_info["bucketCount"] >= 3)
    snap2, route2, _ = simulate("baseline2", seed, choose_always_A)
    determinism_ok = baseline_route == route2 and baseline_snap["final"]["finalSceneId"] == snap2["final"][
        "finalSceneId"
    ]

    lines.append("## B. Базовые проверки")
    lines.append("")
    base_rows = [
        ("start = 6", start_ok),
        ("scene 5 не в маршруте (always A)", scene5_ok),
        ("финал не раньше хода 12", final_not_early),
        ("финал не позже хода 16", final_by_16),
        ("нет повторных сцен (usedSceneIds и route уникальны)", no_repeats),
        ("нет пары 4+35 в одном run", forbidden_4_35),
        ("нет пары 16+25 в одном run", forbidden_16_25),
        ("к ходу 4 ≥ 3 разных bucket", bucket_3diff_ok),
        ("детерминизм: тот же seed + ответы → тот же маршрут и финал", determinism_ok),
        ("propdesk_engine_final_verify.py", static_ok),
    ]
    for name, ok in base_rows:
        lines.append(f"- {name}: **{'PASS' if ok else 'FAIL'}**")
    lines.append("")
    if not static_ok:
        lines.append("```")
        lines.append((vr.stdout + vr.stderr)[:2000])
        lines.append("```")
        lines.append("")

    base_all = all(ok for _, ok in base_rows)

    lines.append("## C. Три сценария (seed 12345) + power_controller 30 сидов")
    lines.append("")
    lines.append("| Сценарий | top1 | top2 | confidence | ход финала | finalScene |")
    lines.append("|----------|------|------|------------|------------|------------|")

    pol_results = []
    for pol in ("hard_micromanager_v2", "protective_controller", "power_controller"):
        chooser = make_policy_chooser(eng, pol)
        snap, route, _ = simulate(pol, seed, chooser)
        fs = snap["final"]["finalSceneId"]
        pol_results.append((pol, snap, fs))
        lines.append(
            f"| {pol} | {snap.get('top1')} | {snap.get('top2')} | "
            f"{float(snap.get('confidence') or 0):.4f} | {snap.get('turn')} | {fs} |"
        )
    lines.append("")

    hm_ok = pol_results[0][1].get("top1") == "CONTROL_FREAK"
    prot_ok = pol_results[1][1].get("top1") != "CONTROL_FREAK"
    pc_counter: Counter = Counter()
    SEED_BASE = 50_000
    for i in range(30):
        chooser = make_policy_chooser(eng, "power_controller")
        snap, _, _ = simulate(f"pc_{i}", SEED_BASE + i, chooser)
        pc_counter[str(snap.get("top1") or "?")] += 1
    shark_n = pc_counter.get("SHARK", 0)
    power_majority_shark = shark_n > 15
    lines.append(
        f"**Ожидания:** hard_micromanager_v2 → CONTROL_FREAK: **{'PASS' if hm_ok else 'FAIL'}**; "
        f"protective_controller → не CONTROL_FREAK: **{'PASS' if prot_ok else 'FAIL'}**; "
        f"power_controller → SHARK большинство на 30 сидах (**{shark_n}/30**): **{'PASS' if power_majority_shark else 'FAIL'}**."
    )
    lines.append("")
    lines.append(f"- Полный счётчик power_controller (30 сидов): `{dict(pc_counter)}`")
    lines.append("")

    archetypes = [a["code"] for a in eng.archetypes]
    n_seeds = 50
    base_seed = 70_000
    confusion_clean: Dict[str, Counter] = {a: Counter() for a in archetypes}
    clean_per: Dict[str, int] = {a: 0 for a in archetypes}
    noisy_per: Dict[str, int] = {a: 0 for a in archetypes}
    clean_hits = noisy_hits = 0
    for arch in archetypes:
        for i in range(n_seeds):
            s = base_seed + i * 31 + hash(arch) % 997
            r1 = run_session(s, f"c_{arch}_{i}", lambda st, rng, aa=arch: greedy_target(st, aa))
            if r1["top1"] == arch:
                clean_hits += 1
                clean_per[arch] += 1
            if r1.get("top2"):
                confusion_clean[arch][str(r1["top2"])] += 1
            r2 = run_session(
                s + 99_999,
                f"n_{arch}_{i}",
                lambda st, rng, aa=arch: noisy_target(st, aa, rng, 0.17),
            )
            if r2["top1"] == arch:
                noisy_hits += 1
                noisy_per[arch] += 1

    total_a = len(archetypes) * n_seeds
    lines.append("## D. 10 архетипов: clean / noisy (50 сидов на архетип)")
    lines.append("")
    lines.append(
        f"Сводный accuracy: clean **{clean_hits}/{total_a}** ({clean_hits/total_a:.1%}), "
        f"noisy **{noisy_hits}/{total_a}** ({noisy_hits/total_a:.1%})."
    )
    lines.append("")
    lines.append("| archetype | clean | noisy | most common confusion (top2 при clean) |")
    lines.append("|-----------|-------|-------|----------------------------------------|")
    for arch in archetypes:
        conf = confusion_clean[arch].most_common(1)
        conf_s = f"{conf[0][0]} ({conf[0][1]})" if conf else "—"
        lines.append(f"| {arch} | {clean_per[arch]}/{n_seeds} | {noisy_per[arch]}/{n_seeds} | {conf_s} |")
    lines.append("")

    spotlight = ["SHARK", "GAMBLER", "CONTROL_FREAK", "GUARDIAN"]
    lines.append("## E. Фокус: SHARK / GAMBLER / CONTROL_FREAK / GUARDIAN (greedy clean, 50 сидов)")
    lines.append("")
    for code in spotlight:
        if code not in archetypes:
            continue
        hits = 0
        for i in range(50):
            s = 91_000 + i * 17 + hash(code) % 999
            r = run_session(s, f"sp_{code}_{i}", lambda st, rng, cc=code: greedy_target(st, cc))
            if r["top1"] == code:
                hits += 1
        lines.append(f"- **{code}:** top1==target **{hits}/50** ({hits/50:.0%})")
    lines.append("")

    scenarios_ok = hm_ok and prot_ok and power_majority_shark
    final_ok = base_all and scenarios_ok and sync_ok

    lines.append("## Итог (одна строка)")
    lines.append("")
    if final_ok:
        lines.append(
            "**Пакет можно фиксировать:** базовые проверки и сценарии в норме, power_controller тянет SHARK большинством, "
            "`propdesk_engine_final_verify.py` пройден, Excel **Scoring_Weights** синхронизирован с JSON."
        )
    else:
        parts = []
        if not sync_ok:
            parts.append("синхронизация xlsx не выполнена")
        if not base_all:
            parts.append("есть FAIL в базовых проверках или verify")
        if not scenarios_ok:
            parts.append("сценарии/ожидания не сходятся")
        lines.append("**Ещё проверить / не фиксировать:** " + "; ".join(parts) + ".")
    lines.append("")

    out_path = os.path.join(_ROOT, "REGRESSION_REPORT_POST_31A_38A.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out_path)


if __name__ == "__main__":
    main()
