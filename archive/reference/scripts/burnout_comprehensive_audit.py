#!/usr/bin/env python3
"""
BURNOUT: аудит без правок движка.
Режимы:
  - fixed_route_oracle: та же последовательность сцен, что у первого успешного clean→BURNOUT;
    между сценами — forced_next; опции — greedy по sim(BURNOUT).
  - full_engine clean / noisy: как в burnout_audit.py

Печать: markdown в stdout; при BURNOUT_AUDIT_OUT — также в файл.
"""
from __future__ import annotations

import hashlib
import os
import random
import sys
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import (  # noqa: E402
    EngineState,
    _activation_packages,
    _scene_bucket,
    initSession,
    load_engine,
    processAnswer,
)

TARGET = "BURNOUT"
N_SEEDS = 100
BASE_SEED = 420_000
NOISE = 0.17
DRIFT_SCENES = {43, 44, 45, 46}


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _clone(state: dict) -> dict:
    import json as _j

    return _j.loads(_j.dumps(state, ensure_ascii=False))


def greedy_target(state: EngineState, arch: str) -> str:
    eng = load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    best_o, best_sim = opts[0], -1.0
    for o in opts:
        st = _clone(state)
        st = processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        v = sims.get(arch, 0.0)
        if v > best_sim:
            best_sim = v
            best_o = o
    return best_o


def noisy_target(state: EngineState, arch: str, rng: random.Random, noise: float = NOISE) -> str:
    eng = load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    scored = []
    for o in opts:
        st = _clone(state)
        st = processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        scored.append((o, sims.get(arch, 0.0)))
    scored.sort(key=lambda x: -x[1])
    if rng.random() >= noise:
        return scored[0][0]
    if len(scored) >= 2 and rng.random() < 0.7:
        return scored[1][0]
    return rng.choice([x[0] for x in scored[1:]]) if len(scored) > 1 else scored[0][0]


def run_full_engine(
    seed: int,
    pid: str,
    choose: Callable[[EngineState, random.Random], str],
    record_packages: bool = False,
) -> Dict[str, Any]:
    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(pid, seed)
    trace: List[Tuple[int, str]] = []
    drift_primary_turns: List[int] = []
    eng = load_engine()
    while not state.get("finished"):
        sid = int(state["currentSceneId"])
        if record_packages and 4 <= int(state["turn"]) <= 12:
            primary, _ = _activation_packages(eng, state, int(state["turn"]))
            if primary == "drift":
                drift_primary_turns.append(int(state["turn"]))
        opt = choose(state, rng)
        trace.append((sid, opt))
        state = processAnswer(state, opt)
    out: Dict[str, Any] = {
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidence": float(state.get("confidence") or 0.0),
        "finish_turn": int(state.get("turn", 0)),
        "final_scene_id": state.get("finalSceneId"),
        "trace": trace,
    }
    if record_packages:
        out["drift_primary_turns"] = drift_primary_turns
    return out


def find_canonical_trace_clean_burnout(
    calib_seeds: int = 250,
    calib_base: int = 10_000,
) -> Optional[List[Tuple[int, str]]]:
    """Первый прогон clean→BURNOUT: возвращаем trace (для fixed-route oracle)."""
    for i in range(calib_seeds):
        s = calib_base + i * 31 + _arch_seed_salt("bu_canon")
        r = run_full_engine(s, f"cal_{i}", lambda st, rng: greedy_target(st, TARGET))
        if r["top1"] == TARGET:
            return list(r["trace"])
    return None


def run_fixed_route_oracle(
    seed: int,
    pid: str,
    trace_template: List[Tuple[int, str]],
) -> Dict[str, Any]:
    """Жёсткая последовательность сцен как в trace_template; опции — greedy BURNOUT."""
    state = initSession(pid, seed)
    out_trace: List[Tuple[int, str]] = []
    for i in range(len(trace_template)):
        sid = int(state["currentSceneId"])
        exp = trace_template[i][0]
        if sid != exp:
            return {
                "top1": None,
                "top2": None,
                "confidence": 0.0,
                "finish_turn": int(state.get("turn", 0)),
                "final_scene_id": None,
                "trace": out_trace,
                "aborted": True,
                "abort_reason": f"scene_mismatch step {i}: got {sid} expected {exp}",
            }
        opt = greedy_target(state, TARGET)
        out_trace.append((sid, opt))
        if i < len(trace_template) - 1:
            nxt = trace_template[i + 1][0]
            state = processAnswer(state, opt, forced_next_scene_id=nxt)
        else:
            state = processAnswer(state, opt)
    return {
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidence": float(state.get("confidence") or 0.0),
        "finish_turn": int(state.get("turn", 0)),
        "final_scene_id": state.get("finalSceneId"),
        "trace": out_trace,
        "aborted": False,
    }


def scene_stress_tags(eng, sid: int) -> Set[str]:
    m = (eng.scenes_by_id.get(sid) or {}).get("map") or {}
    tags = set(m.get("actor_tags") or [])
    b = m.get("bucket") or ""
    if b == "incident_stress":
        tags.add("bucket:incident_stress")
    return tags


def route_buckets_until_turn(
    eng,
    trace: List[Tuple[int, str]],
    max_turn_index: int,
) -> Counter:
    """turn 1 = first row in trace."""
    c: Counter = Counter()
    for i, (sid, _) in enumerate(trace):
        if i + 1 > max_turn_index:
            break
        c[_scene_bucket(eng, sid)] += 1
    return c


def has_stress_incident_before(
    eng,
    trace: List[Tuple[int, str]],
    after_step: int,
    before_step: int,
) -> bool:
    """after_step / before_step — номера хода (1-based), exclusive end."""
    for i, (sid, _) in enumerate(trace):
        turn = i + 1
        if turn <= after_step or turn >= before_step:
            continue
        t = scene_stress_tags(eng, sid)
        if "stress_incident" in t or "bucket:incident_stress" in t:
            return True
    return False


def burnout_like_after_turn6(state_snapshot_trait_idx: Dict[str, float], eng) -> bool:
    """Эвристика: BURNOUT ближе по L1 к targets, чем DRIFTER и GAMBLER."""
    bu = eng.archetype_by_code.get(TARGET, {}).get("targets") or {}
    dr = eng.archetype_by_code.get("DRIFTER", {}).get("targets") or {}
    ga = eng.archetype_by_code.get("GAMBLER", {}).get("targets") or {}
    idx = state_snapshot_trait_idx

    def dist(tg: dict) -> float:
        return sum(abs(float(idx.get(t, 0.0)) - float(tg.get(t, 0.0))) for t in eng.trait_codes) / len(
            eng.trait_codes
        )

    return dist(bu) < dist(dr) and dist(bu) < dist(ga)


def simulate_trait_idx_at_turn(
    seed: int,
    target_turn: int,
    choose: Callable[[EngineState, random.Random], str],
) -> Optional[Dict[str, float]]:
    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(f"idx_{seed}", seed)
    while not state.get("finished") and int(state["turn"]) < target_turn:
        opt = choose(state, rng)
        state = processAnswer(state, opt)
    if int(state["turn"]) < target_turn:
        return None
    return dict(state.get("traitIdx") or {})


def main() -> None:
    eng = load_engine()
    canon = find_canonical_trace_clean_burnout()
    if not canon:
        print("ERROR: no clean BURNOUT hit in calibration; cannot build fixed-route oracle.", file=sys.stderr)
        sys.exit(1)

    modes: List[Tuple[str, Any]] = [
        ("fixed_route_oracle", None),
        ("full_engine_clean", lambda st, rng: greedy_target(st, TARGET)),
        ("full_engine_noisy", lambda st, rng: noisy_target(st, TARGET, rng, NOISE)),
    ]

    all_runs: Dict[str, List[Dict[str, Any]]] = {}
    oracle_aborts = 0

    for mode_name, chooser in modes:
        runs: List[Dict[str, Any]] = []
        for i in range(N_SEEDS):
            s = BASE_SEED + i * 31 + _arch_seed_salt(TARGET + mode_name)
            if mode_name == "fixed_route_oracle":
                r = run_fixed_route_oracle(s, f"ora_{i}", canon)
                if r.get("aborted"):
                    oracle_aborts += 1
                runs.append(r)
            else:
                r = run_full_engine(s, f"{mode_name}_{i}", chooser, record_packages=(mode_name == "full_engine_noisy"))
                runs.append(r)
        all_runs[mode_name] = runs

    lines: List[str] = []
    lines.append("# BURNOUT comprehensive audit (no engine edits)")
    lines.append("")
    lines.append(f"- Seeds per mode: **{N_SEEDS}**, base_seed={BASE_SEED}")
    lines.append(f"- Canonical route for oracle: **{len(canon)}** steps (from first clean BURNOUT in calibration)")
    lines.append(f"- Oracle aborts (scene mismatch vs canonical): **{oracle_aborts}** / {N_SEEDS}")
    lines.append("")

    lines.append("## A. Diagnosis — accuracy top1==BURNOUT")
    lines.append("")
    lines.append("| mode | hits | rate | median conf |")
    lines.append("|------|------|------|-------------|")
    for mode_name in ("fixed_route_oracle", "full_engine_clean", "full_engine_noisy"):
        runs = all_runs[mode_name]
        hits = sum(1 for r in runs if r.get("top1") == TARGET)
        confs = sorted(float(r.get("confidence") or 0) for r in runs)
        med = confs[len(confs) // 2] if confs else 0.0
        lines.append(f"| {mode_name} | {hits}/{N_SEEDS} | {hits/N_SEEDS:.0%} | {med:.4f} |")
    lines.append("")

    lines.append("### Where BURNOUT goes when wrong (full_engine_noisy)")
    lines.append("")
    miss = [r for r in all_runs["full_engine_noisy"] if r.get("top1") != TARGET]
    c_miss = Counter(str(r.get("top1") or "?") for r in miss)
    for name, cnt in c_miss.most_common():
        lines.append(f"- **{name}**: {cnt}/{len(miss)} промахов")
    lines.append("")

    lines.append("### Top (scene_id, option) on noisy misses (weighted by visits)")
    lines.append("")
    edge_miss = Counter()
    for r in miss:
        for sid, opt in r.get("trace") or []:
            edge_miss[(sid, opt)] += 1
    for (sid, opt), cnt in edge_miss.most_common(18):
        sc = eng.scenes_by_id.get(sid) or {}
        title = (sc.get("title") or "?")[:44]
        lines.append(f"- **{sid}:{opt}** ({title}) — ×{cnt}")
    lines.append("")

    lines.append("### Top edges when noisy top1==BURNOUT (for contrast)")
    lines.append("")
    hit = [r for r in all_runs["full_engine_noisy"] if r.get("top1") == TARGET]
    edge_hit = Counter()
    for r in hit:
        for sid, opt in r.get("trace") or []:
            edge_hit[(sid, opt)] += 1
    for (sid, opt), cnt in edge_hit.most_common(12):
        sc = eng.scenes_by_id.get(sid) or {}
        title = (sc.get("title") or "?")[:44]
        lines.append(f"- **{sid}:{opt}** ({title}) — ×{cnt}")
    lines.append("")

    lines.append("## Buckets & stress/incident before turn 10 (full_engine_noisy)")
    lines.append("")
    bucket_agg: Counter = Counter()
    stress_paths = 0
    for r in all_runs["full_engine_noisy"]:
        tr = r.get("trace") or []
        bucket_agg += route_buckets_until_turn(eng, tr, 9)
        if has_stress_incident_before(eng, tr, after_step=0, before_step=10):
            stress_paths += 1
    lines.append(f"- Прогонов с ≥1 stress/incident сценой на ходах 1–9: **{stress_paths}/{N_SEEDS}**")
    lines.append("- Суммарные bucket (посещения сцен с ходов 1–9):")
    for b, cnt in bucket_agg.most_common():
        lines.append(f"  - **{b}**: {cnt}")
    lines.append("")

    lines.append("## Routing: drift package primary (full_engine_noisy, turns 4–12)")
    lines.append("")
    drift_counts = Counter()
    for r in all_runs["full_engine_noisy"]:
        for t in r.get("drift_primary_turns") or []:
            drift_counts[t] += 1
    if drift_counts:
        lines.append("| turn | runs with primary=drift at this turn start |")
        lines.append("|------|----------------------------------------|")
        for t in sorted(drift_counts.keys()):
            lines.append(f"| {t} | {drift_counts[t]} |")
    else:
        lines.append("_Нет записей drift primary (или флаг не сработал)._")
    lines.append("")

    lines.append("## Scenes 43–46 (DRIFTER pack) on noisy BURNOUT-aiming runs")
    lines.append("")
    visits_43_46_noisy = Counter()
    visits_when_hit = Counter()
    visits_when_miss = Counter()
    for r in all_runs["full_engine_noisy"]:
        tr = r.get("trace") or []
        for sid, _ in tr:
            if sid in DRIFT_SCENES:
                visits_43_46_noisy[sid] += 1
                if r.get("top1") == TARGET:
                    visits_when_hit[sid] += 1
                else:
                    visits_when_miss[sid] += 1
    lines.append("| scene_id | all noisy | top1=BURNOUT | top1≠BURNOUT |")
    lines.append("|----------|-----------|--------------|---------------|")
    for sid in sorted(DRIFT_SCENES):
        lines.append(
            f"| {sid} | {visits_43_46_noisy.get(sid, 0)} | {visits_when_hit.get(sid, 0)} | {visits_when_miss.get(sid, 0)} |"
        )
    lines.append("")

    lines.append("## Burnout-like profile after turn 6 (noisy, heuristic dist to targets)")
    lines.append("")
    blike = 0
    blike_hit = 0
    for i in range(N_SEEDS):
        s = BASE_SEED + i * 31 + _arch_seed_salt(TARGET + "full_engine_noisy")
        rng_i = random.Random(s ^ 0xABCDEF)
        idx6 = simulate_trait_idx_at_turn(
            s,
            7,
            lambda st, rng=rng_i: noisy_target(st, TARGET, rng, NOISE),
        )
        if not idx6:
            continue
        if burnout_like_after_turn6(idx6, eng):
            blike += 1
            r = all_runs["full_engine_noisy"][i]
            if r.get("top1") == TARGET:
                blike_hit += 1
    lines.append(
        f"- Прогонов с эвристикой «burnout-like» после хода 6: **{blike}/{N_SEEDS}**; из них top1=BURNOUT: **{blike_hit}/{blike if blike else 1}**"
    )
    lines.append("")

    lines.append("## Summary signals")
    lines.append("")
    clean_h = sum(1 for r in all_runs["full_engine_clean"] if r["top1"] == TARGET)
    noisy_h = sum(1 for r in all_runs["full_engine_noisy"] if r["top1"] == TARGET)
    ora_h = sum(1 for r in all_runs["fixed_route_oracle"] if r.get("top1") == TARGET and not r.get("aborted"))
    lines.append(
        f"- Oracle (fixed route, greedy options): **{ora_h}/{N_SEEDS}** — верхняя граница по весам на этом маршруте (routing не варьируется)."
    )
    lines.append(f"- Full clean: **{clean_h}/{N_SEEDS}**; full noisy: **{noisy_h}/{N_SEEDS}** (gap clean−noisy = **{clean_h - noisy_h}**).")
    lines.append("")

    out = os.environ.get("BURNOUT_AUDIT_OUT", "")
    text = "\n".join(lines)
    print(text)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("\nWrote", out, file=sys.stderr)


if __name__ == "__main__":
    main()
