#!/usr/bin/env python3
import json
import os
from typing import Callable, Dict, List, Tuple

from propdesk_engine_runtime import (
    exportDebugSnapshot,
    getCurrentScene,
    initSession,
    load_engine,
    processAnswer,
)


def simulate(
    user_id: str,
    seed: int,
    choose_option: Callable[[dict, dict], str],
) -> Tuple[dict, List[int], List[str]]:
    """
    Returns: finalState, routeSceneIds (including start and final), optionsHistory
    """
    state = initSession(user_id, seed)
    route = [int(state["currentSceneId"])]
    options_hist: List[str] = []
    final_state = None

    # record bucket diversity at turn 4 (among scenes shown up to current)
    bucket_check_done = False
    bucket_check_result = None

    while not state.get("finished"):
        scene_ui = getCurrentScene(state)
        option = choose_option(scene_ui, state)
        options_hist.append(option)
        state = processAnswer(state, option)
        if not state.get("finished"):
            route.append(int(state["currentSceneId"]))
        else:
            # final scene is currentSceneId
            route.append(int(state["currentSceneId"]))
            final_state = state
            break

        if int(state["turn"]) == 4 and not bucket_check_done:
            eng = load_engine()
            buckets = {eng.bucket_by_scene_id[sid] for sid in route}
            bucket_check_result = {
                "bucketCount": len(buckets),
                "buckets": sorted(list(buckets)),
            }
            bucket_check_done = True

    snap = exportDebugSnapshot(state)
    snap["bucket_check_result_turn4"] = bucket_check_result
    return snap, route, options_hist


def check_pass(label: str, cond: bool) -> Dict[str, bool]:
    return {label: bool(cond)}


def main():
    eng = load_engine()

    seed = 12345

    # baseline strategy: always pick "A"
    def choose_always_A(scene_ui: dict, state: dict) -> str:
        return "A"

    baseline_snap, baseline_route, _ = simulate(
        user_id="baseline",
        seed=seed,
        choose_option=choose_always_A,
    )

    used = [sid for sid in baseline_route]
    start_ok = baseline_route[0] == int(eng.game_rules["start_scene_id"])
    scene5_ok = 5 not in used

    final_turn = baseline_snap["turn"]
    final_not_early = final_turn >= 12
    final_by_16 = final_turn <= int(eng.game_rules["max_turns"])
    forbidden_4_35 = not (4 in used and 35 in used)
    forbidden_16_25 = not (16 in used and 25 in used)

    # bucket variety by turn4: in our simulation we measured bucket count when state.turn == 4
    bucket_info = baseline_snap.get("bucket_check_result_turn4")
    bucket_3diff_ok = False
    if bucket_info:
        bucket_3diff_ok = bucket_info["bucketCount"] >= 3

    # determinism: same seed + same answers => same route
    snap2, route2, _ = simulate(
        user_id="baseline2",
        seed=seed,
        choose_option=choose_always_A,
    )
    determinism_ok = baseline_route == route2 and baseline_snap["final"]["finalSceneId"] == snap2["final"]["finalSceneId"]

    # scenario policies
    def make_policy_chooser(policy_key: str):
        pol = eng.scenario_policies[policy_key]
        explicit = {int(k): v for k, v in pol.get("explicit_choices", {}).items()}
        fallback = pol.get("fallback", "")

        def score_from_idx(idx: dict) -> float:
            # best-effort parsing for known formulas
            # We'll implement the expressions from JSON exactly (hardcoded mapping).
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
            raise ValueError(f"Unknown policy {policy_key}")

        # compute projected idx after choosing option for this scene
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
                # projected traitScores and traitCaps
                projected_scores = {t: state["traitScores"][t] + float(weights.get(t, 0.0)) for t in eng.trait_codes}
                cap_add = eng.scene_cap_contrib[sid]
                projected_caps = {t: state["traitCaps"][t] + float(cap_add.get(t, 0.0)) for t in eng.trait_codes}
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

    policies = [
        "hard_micromanager_v2",
        "protective_controller",
        "power_controller",
    ]

    policy_results = []
    for i, pol in enumerate(policies):
        chooser = make_policy_chooser(pol)
        snap, route, _ = simulate(user_id=pol, seed=seed, choose_option=chooser)
        policy_results.append((pol, snap, route))

    # persona assertions
    def get_top1(snap):
        return snap.get("top1")

    def get_final_scene(snap):
        return snap["final"]["finalSceneId"]

    persona_ok = {
        "hard_micromanager_v2": get_top1(policy_results[0][1]) == "CONTROL_FREAK",
        "protective_controller": get_top1(policy_results[1][1]) != "CONTROL_FREAK",
        "power_controller": get_top1(policy_results[2][1]) in ("CONTROL_FREAK", "SHARK"),
    }

    # Build exact causes for failed checks
    failures = []
    if not start_ok:
        failures.append("start=6: fail")
    if not scene5_ok:
        failures.append("scene 5 in route: fail")
    if not final_not_early:
        failures.append(f"final turn <12: fail (turn={final_turn})")
    if not final_by_16:
        failures.append(f"final turn >16: fail (turn={final_turn})")
    if not forbidden_4_35:
        failures.append("forbidden pair 4+35 present: fail")
    if not forbidden_16_25:
        failures.append("forbidden pair 16+25 present: fail")
    if not bucket_3diff_ok:
        failures.append(f"bucket diversity by turn4: fail (info={bucket_info})")
    if not determinism_ok:
        failures.append("determinism (same seed+answers) mismatch: fail")

    # Output
    print("A. Базовые проверки:")
    base_checks = [
        ("start = 6", start_ok),
        ("scene 5 не попадает в обычный маршрут", scene5_ok),
        ("финал не раньше 12", final_not_early),
        ("финал обязателен на 16 (не позже)", final_by_16),
        ("нет пары 4+35 в одном run", forbidden_4_35),
        ("нет пары 16+25 в одном run", forbidden_16_25),
        ("к 4 ходу есть минимум 3 разных bucket", bucket_3diff_ok),
        ("одинаковый seed + одинаковые ответы дают тот же маршрут", determinism_ok),
    ]
    for name, ok in base_checks:
        print(f"- {name}: {'PASS' if ok else 'FAIL'}")
    if failures:
        print("\nТочная причина(ы) неуспеха:")
        for f in failures:
            print(f"- {f}")

    print("\nB. Результаты 3 сценариев:")
    for pol, snap, route in policy_results:
        print(f"\n== {pol} ==")
        print(f"top1: {snap.get('top1')}")
        print(f"top2: {snap.get('top2')}")
        print(f"confidence: {snap.get('confidence')}")
        print(f"на каком ходу финал: {snap.get('turn')}")
        print(f"финальная сцена: {snap.get('final', {}).get('finalSceneId')}")

        # scenario-specific assertion
        verdict = "PASS" if persona_ok[pol] else "FAIL"
        print(f"policy expectation: {verdict}")

    # Extra: show full baseline route if something failed
    if failures:
        print("\nBaseline route sceneIds:", baseline_route)


if __name__ == "__main__":
    main()

