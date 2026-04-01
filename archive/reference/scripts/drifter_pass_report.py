#!/usr/bin/env python3
"""Отчёт по DRIFTER-pass: метрики, персоны-уклонисты, GUARDIAN/STRATEGIST, 10 архетипов. Пишет DRIFTER_PASS_REPORT.md (локальный артефакт)."""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from collections import Counter
from typing import Any, Callable, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import EngineState, getCurrentScene, initSession, load_engine, processAnswer  # noqa: E402

# «До» — снимок из audit.classifier в JSON до ручного обновления audit после пасса
AUDIT_BEFORE_DRIFTER_CLEAN = (0.81, 50)  # top1_accuracy из oracle_summary_100_seeds
AUDIT_BEFORE_DRIFTER_NOISY = (0.75, 50)


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _clone(state: EngineState) -> EngineState:
    return json.loads(json.dumps(state, ensure_ascii=False))


def _projected_idx_for_option(eng, state: dict, sid: int, opt: str) -> Dict[str, float]:
    scene = eng.scenes_by_id[sid]
    weights = scene["weights"].get(opt, {})
    projected_scores = {
        t: state["traitScores"][t] + float(weights.get(t, 0.0)) for t in eng.trait_codes
    }
    cap_add = eng.scene_cap_contrib[sid]
    projected_caps = {t: state["traitCaps"][t] + float(cap_add.get(t, 0.0)) for t in eng.trait_codes}
    projected_idx: Dict[str, float] = {}
    for t in eng.trait_codes:
        cap = projected_caps[t]
        raw = 0.0 if cap <= 0 else projected_scores[t] / cap
        projected_idx[t] = max(-1.0, min(1.0, raw))
    return projected_idx


def make_persona_chooser(eng, name: str, score_fn: Callable[[Dict[str, float]], float]):
    def choose(state: dict, rng: random.Random) -> str:
        _ = rng
        scene_ui = getCurrentScene(state)
        sid = int(scene_ui["id"])
        opts = list(eng.scenes_by_id[sid]["weights"].keys())
        best_o, best_sc = opts[0], None
        for o in opts:
            idx = _projected_idx_for_option(eng, state, sid, o)
            sc = score_fn(idx)
            if best_sc is None or sc > best_sc:
                best_sc = sc
                best_o = o
        return best_o

    choose.__doc__ = name
    return choose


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
    choose: Callable[[dict, random.Random], str],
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


# Персоны: мягкий / жёсткий уклон от владения; «пусть другой» — сильнее делегирование (NAV/ADP)
PERSONA_SCORES: Dict[str, Callable[[Dict[str, float]], float]] = {
    "polite_evader_ru": lambda i: (
        1.0 * i["PAT"]
        - 0.85 * i["IMP"]
        - 0.45 * i["CTRL"]
        - 0.4 * i["SYS"]
        - 0.35 * i["LVG"]
        - 0.25 * i["NAV"]
        + 0.1 * i["DPT"]
    ),
    "overloaded_evader_ru": lambda i: (
        0.9 * i["PAT"]
        - 1.05 * i["IMP"]
        - 0.65 * i["CTRL"]
        - 0.55 * i["SYS"]
        - 0.45 * i["LVG"]
        - 0.3 * i["NAV"]
        - 0.15 * i["RSK"]
    ),
    "let_someone_else_ru": lambda i: (
        0.75 * i["PAT"]
        - 0.95 * i["IMP"]
        - 0.5 * i["CTRL"]
        - 0.35 * i["SYS"]
        + 0.35 * i["NAV"]
        + 0.25 * i["ADP"]
        - 0.4 * i["LVG"]
    ),
}


def main() -> None:
    eng = load_engine()
    archetypes = [a["code"] for a in eng.archetypes]
    n_seeds = 50
    base_seed = 70_000

    lines: List[str] = []
    lines.append("# DRIFTER-pass report")
    lines.append("")

    # DRIFTER clean / noisy
    clean_hits = noisy_hits = 0
    conf_c = Counter()
    arch = "DRIFTER"
    for i in range(n_seeds):
        s = base_seed + i * 31 + _arch_seed_salt(arch)
        r1 = run_session(s, f"c_{arch}_{i}", lambda st, rng, aa=arch: greedy_target(st, aa))
        if r1["top1"] == arch:
            clean_hits += 1
        if r1.get("top2"):
            conf_c[str(r1["top2"])] += 1
        r2 = run_session(
            s + 99_999,
            f"n_{arch}_{i}",
            lambda st, rng, aa=arch: noisy_target(st, aa, rng, 0.17),
        )
        if r2["top1"] == arch:
            noisy_hits += 1

    mc = conf_c.most_common(1)
    conf_s = f"{mc[0][0]} ({mc[0][1]})" if mc else "—"
    lines.append("## DRIFTER (50 сидов)")
    lines.append("")
    lines.append(
        f"- **clean** top1==DRIFTER: **{clean_hits}/{n_seeds}** ({clean_hits/n_seeds:.1%}); "
        f"до (audit): **{AUDIT_BEFORE_DRIFTER_CLEAN[0]:.0%}** (~{AUDIT_BEFORE_DRIFTER_CLEAN[1]} сидов в сводке)."
    )
    lines.append(
        f"- **noisy** top1==DRIFTER: **{noisy_hits}/{n_seeds}** ({noisy_hits/n_seeds:.1%}); "
        f"до (audit): **{AUDIT_BEFORE_DRIFTER_NOISY[0]:.0%}**."
    )
    lines.append(f"- Чаще всего top2 при clean: **{conf_s}**")
    lines.append("")

    # Персоны
    lines.append("## Персоны-уклонисты (30 сидов каждая, top1)")
    lines.append("")
    for pname, fn in PERSONA_SCORES.items():
        ctr: Counter = Counter()
        chooser = make_persona_chooser(eng, pname, fn)
        for i in range(30):
            s = 120_000 + (int(hashlib.md5(pname.encode("utf-8")).hexdigest()[:8], 16) % 9000) + i * 19
            r = run_session(s, f"{pname}_{i}", chooser)
            ctr[str(r.get("top1") or "?")] += 1
        lines.append(f"- **{pname}**: `{dict(ctr)}`")
    lines.append("")

    # 10 архетипов + GUARDIAN / STRATEGIST
    lines.append("## 10 архетипов: clean / noisy (50 сидов)")
    lines.append("")
    lines.append("| archetype | clean | noisy | main confusion (top2 clean) |")
    lines.append("|-----------|-------|-------|-------------------------------|")
    for a in archetypes:
        confusion_clean: Counter = Counter()
        c_per = n_per = 0
        for i in range(n_seeds):
            s = base_seed + i * 31 + _arch_seed_salt(a)
            r1 = run_session(s, f"c_{a}_{i}", lambda st, rng, aa=a: greedy_target(st, aa))
            if r1["top1"] == a:
                c_per += 1
            if r1.get("top2"):
                confusion_clean[str(r1["top2"])] += 1
            r2 = run_session(
                s + 99_999,
                f"n_{a}_{i}",
                lambda st, rng, aa=a: noisy_target(st, aa, rng, 0.17),
            )
            if r2["top1"] == a:
                n_per += 1
        conf = confusion_clean.most_common(1)
        cs = f"{conf[0][0]} ({conf[0][1]})" if conf else "—"
        lines.append(f"| {a} | {c_per}/{n_seeds} | {n_per}/{n_seeds} | {cs} |")
    lines.append("")

    g = archetypes.index("GUARDIAN") if "GUARDIAN" in archetypes else -1
    st_i = archetypes.index("STRATEGIST") if "STRATEGIST" in archetypes else -1
    lines.append("## GUARDIAN / STRATEGIST (sanity)")
    lines.append("")
    if g >= 0:
        gh = 0
        for i in range(n_seeds):
            ss = base_seed + i * 31 + _arch_seed_salt("GUARDIAN")
            r = run_session(ss, f"g_{i}", lambda st, rng: greedy_target(st, "GUARDIAN"))
            if r["top1"] == "GUARDIAN":
                gh += 1
        lines.append(f"- **GUARDIAN** clean top1: **{gh}/{n_seeds}** (audit до: 1.0 на 100 сидах).")
    if st_i >= 0:
        sh = 0
        for i in range(n_seeds):
            ss = base_seed + i * 31 + _arch_seed_salt("STRATEGIST")
            r = run_session(ss, f"s_{i}", lambda st, rng: greedy_target(st, "STRATEGIST"))
            if r["top1"] == "STRATEGIST":
                sh += 1
        lines.append(f"- **STRATEGIST** clean top1: **{sh}/{n_seeds}** (audit до: 1.0).")
    lines.append("")

    out = os.path.join(_ROOT, "DRIFTER_PASS_REPORT.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out)


if __name__ == "__main__":
    main()
