#!/usr/bin/env python3
"""
Аудит BURNOUT (clean / noisy / reverse к sim), без правок движка и без трогания DRIFTER.

reverse: на каждом шаге выбирается ответ, минимизирующий similarity(BURNOUT) после клика
         (антихед к greedy в сторону BURNOUT).

Пишет BURNOUT_AUDIT.md в корне (временный артефакт; закреплённые веса — в propdesk_engine_final.json
и archive/reference/scripts/burnout_applied_weight_package.json).
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import initSession, load_engine, processAnswer  # noqa: E402

TARGET = "BURNOUT"
CONFUSION = ("GAMBLER", "UNSINKABLE", "STRATEGIST")


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _clone(state: dict) -> dict:
    return json.loads(json.dumps(state, ensure_ascii=False))


def greedy_target(state: dict, arch: str) -> str:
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


def noisy_target(state: dict, arch: str, rng: random.Random, noise: float = 0.17) -> str:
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


def reverse_target(state: dict, arch: str) -> str:
    """Минимум sim(arch) после шага — «развести» от целевого архетипа."""
    eng = load_engine()
    sid = int(state["currentSceneId"])
    opts = list(eng.scenes_by_id[sid]["weights"].keys())
    best_o, best_sim = opts[0], float("inf")
    for o in opts:
        st = _clone(state)
        st = processAnswer(st, o)
        sims = {s["code"]: float(s["sim"]) for s in st.get("sims", [])}
        v = sims.get(arch, 0.0)
        if v < best_sim:
            best_sim = v
            best_o = o
    return best_o


def run_session_traced(
    seed: int,
    pid: str,
    choose: Callable[[dict, random.Random], str],
) -> Dict[str, Any]:
    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(pid, seed)
    trace: List[Tuple[int, str]] = []
    while not state.get("finished"):
        sid = int(state["currentSceneId"])
        opt = choose(state, rng)
        trace.append((sid, opt))
        state = processAnswer(state, opt)
    return {
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidence": float(state.get("confidence") or 0.0),
        "finish_turn": int(state.get("turn", 0)),
        "final_scene_id": state.get("finalSceneId"),
        "trace": trace,
    }


def _edge_label(eng, sid: int, opt: str) -> str:
    sc = eng.scenes_by_id.get(sid) or {}
    title = (sc.get("title") or "?")[:48]
    return f"{sid}:{opt} ({title})"


def main() -> None:
    eng = load_engine()
    n_seeds = 60
    base_seed = 210_000

    modes: List[Tuple[str, Callable[[dict, random.Random], str]]] = [
        ("clean", lambda st, rng: greedy_target(st, TARGET)),
        ("noisy", lambda st, rng: noisy_target(st, TARGET, rng, 0.17)),
        ("reverse", lambda st, rng: reverse_target(st, TARGET)),
    ]

    lines: List[str] = []
    lines.append("# Аудит BURNOUT (clean / noisy / reverse)")
    lines.append("")
    lines.append(
        f"- Цель ходов **clean/noisy**: максимизировать similarity(**{TARGET}**) после шага (как в DRIFTER-отчётах)."
    )
    lines.append(
        f"- **reverse**: на каждом шаге минимум similarity(**{TARGET}**) после шага (антихед к BURNOUT)."
    )
    lines.append(f"- Сидов на режим: **{n_seeds}**, base_seed={base_seed}.")
    lines.append(f"- Движок: `{os.environ.get('PROPDESK_ENGINE_JSON')}`.")
    lines.append("")
    lines.append("> DRIFTER, его сцены, маршрут и targets **не менялись**; отчёт только читает текущий JSON.")
    lines.append("")

    # 1) Сводка по режимам
    lines.append("## 1) BURNOUT: clean / noisy / reverse")
    lines.append("")
    lines.append("| режим | top1==BURNOUT | median conf (все прогоны) | mean conf |")
    lines.append("|-------|-----------------|----------------------------|-----------|")

    all_runs: Dict[str, List[Dict[str, Any]]] = {}
    for mode_name, chooser in modes:
        hits = 0
        confs: List[float] = []
        runs: List[Dict[str, Any]] = []
        for i in range(n_seeds):
            s = base_seed + i * 31 + _arch_seed_salt(TARGET + mode_name)
            r = run_session_traced(s, f"bu_{mode_name}_{i}", chooser)
            runs.append(r)
            if r["top1"] == TARGET:
                hits += 1
            confs.append(r["confidence"])
        all_runs[mode_name] = runs
        confs.sort()
        med = confs[len(confs) // 2] if confs else 0.0
        mean = sum(confs) / len(confs) if confs else 0.0
        lines.append(f"| **{mode_name}** | {hits}/{n_seeds} ({hits/n_seeds:.0%}) | {med:.4f} | {mean:.4f} |")
    lines.append("")

    # 2) top2 при clean и noisy (целимся в BURNOUT)
    lines.append("## 2) Кто чаще всего top2 (цель BURNOUT)")
    lines.append("")
    for label in ("clean", "noisy"):
        c2: Counter = Counter()
        for r in all_runs[label]:
            if r.get("top2"):
                c2[str(r["top2"])] += 1
        lines.append(f"### {label}")
        lines.append("")
        for name, cnt in c2.most_common(12):
            lines.append(f"- **{name}**: {cnt}/{n_seeds}")
        lines.append("")

    # 3) Сцены/опции, связанные с уходом в GAMBLER / UNSINKABLE / STRATEGIST
    lines.append("## 3) Сцены и опции на путях к путанице")
    lines.append("")
    lines.append(
        "Считаем рёбра `(scene_id, option)` по трассам **clean+noisy** (только режимы, где целимся в BURNOUT)."
    )
    lines.append("")

    edge_when_top1: Dict[str, Counter] = {x: Counter() for x in CONFUSION}
    edge_when_top2_given_bu: Dict[str, Counter] = {x: Counter() for x in CONFUSION}
    run_count_top1: Dict[str, int] = {x: 0 for x in CONFUSION}
    run_count_t2: Dict[str, int] = {x: 0 for x in CONFUSION}

    for label in ("clean", "noisy"):
        for r in all_runs[label]:
            t1, t2 = r.get("top1"), r.get("top2")
            tr = r.get("trace") or []
            for x in CONFUSION:
                if t1 == x:
                    run_count_top1[x] += 1
                    for sid, opt in tr:
                        edge_when_top1[x][(sid, opt)] += 1
                if t1 == TARGET and t2 == x:
                    run_count_t2[x] += 1
                    for sid, opt in tr:
                        edge_when_top2_given_bu[x][(sid, opt)] += 1

    for x in CONFUSION:
        lines.append(f"### Финал top1 = **{x}** (цель была BURNOUT, clean+noisy), n={run_count_top1[x]}")
        lines.append("")
        if run_count_top1[x] == 0:
            lines.append("_Нет прогонов в этой выборке._")
            lines.append("")
            continue
        top_edges = edge_when_top1[x].most_common(12)
        for (sid, opt), cnt in top_edges:
            lines.append(f"- {_edge_label(eng, sid, opt)} — **×{cnt}** (сумма по ходам всех таких прогонов)")
        lines.append("")

    lines.append("### top1=BURNOUT, но top2 = X (вторичная путаница)")
    lines.append("")
    for x in CONFUSION:
        lines.append(f"- **{x}** как top2: **{run_count_t2[x]}** прогонов (clean+noisy).")
        if run_count_t2[x] == 0:
            continue
        for (sid, opt), cnt in edge_when_top2_given_bu[x].most_common(8):
            lines.append(f"  - {_edge_label(eng, sid, opt)} — ×{cnt}")
    lines.append("")

    # Дополнительно: глобальные самые частые сцены на noisy-путях с top1!=BURNOUT
    lines.append("### Noisy: какие scene_id чаще всего встречаются, если top1≠BURNOUT")
    lines.append("")
    sc_miss = Counter()
    for r in all_runs["noisy"]:
        if r["top1"] == TARGET:
            continue
        for sid, _ in r.get("trace") or []:
            sc_miss[sid] += 1
    for sid, cnt in sc_miss.most_common(10):
        lines.append(f"- scene **{sid}** ({(eng.scenes_by_id.get(sid) or {}).get('title', '?')[:40]}): **{cnt}** посещений (сумма по прогонам)")
    lines.append("")

    # 4) Короткий вывод
    lines.append("## 4) Вывод (эвристика, не доказательство)")
    lines.append("")
    noisy_hits = sum(1 for r in all_runs["noisy"] if r["top1"] == TARGET)
    clean_hits = sum(1 for r in all_runs["clean"] if r["top1"] == TARGET)
    gap = clean_hits - noisy_hits

    top2_noisy = Counter(str(r["top2"]) for r in all_runs["noisy"] if r.get("top2"))
    dom_t2 = top2_noisy.most_common(1)
    dom_name = dom_t2[0][0] if dom_t2 else "—"

    # Концентрация рёбер: топ-3 сцены в edge_when для доминирующего top1 confusion
    def scene_concentration(counter: Counter) -> List[Tuple[int, int]]:
        by_scene: Counter = Counter()
        for (sid, _opt), c in counter.items():
            by_scene[sid] += c
        return by_scene.most_common(5)

    lines.append(
        f"- **Noisy vs clean** по top1=BURNOUT: {noisy_hits}/{n_seeds} vs {clean_hits}/{n_seeds} "
        f"(разрыв **{gap}** при {n_seeds} сидах). Сильная просадка при шуме указывает, что классификация **чувствительна к траектории** "
        f"(маршрутизация какой сцены показать × какие варианты доступны × как копятся черты), а не только к одному финальному весу."
    )
    lines.append(
        f"- **Чаще всего top2 при noisy**: **{dom_name}** — это ближайший «сосед» в пространстве похожести; пересечение с top1-путаницами (см. §3) подсказывает, **какие архетипы забирают массу** при отклонении от greedy."
    )
    lines.append("")
    lines.append("Что из этого следует **грубо**:")
    lines.append("")
    lines.append(
        "1. **Маршрут (какие сцены попадают в игру и в каком порядке)** — если просадка именно у noisy и доминируют несколько конкретных `scene_id` на промахах (см. последний подпункт §3), вероятнее вклад **ветвления/пула сцен**."
    )
    lines.append(
        "2. **Веса сцен (A–D)** — если одни и те же `(scene_id, option)` всплывают в §3 для разных финалов и при этом сцены разнообразные, чаще указывает на **локальные веса ответов**, толкающие черты к соседним архетипам."
    )
    lines.append(
        "3. **Карта архетипов (similarity / targets в classifier)** — если траектории разные, а финалы стабильно упираются в одну пару top1/top2 при низкой confidence, возможен вклад **геометрии** соседства BURNOUT с GAMBLER/UNSINKABLE/STRATEGIST в текущей карте."
    )
    lines.append("")
    lines.append("_Для жёсткого разделения нужны контрфакты (абляции по слоям); этот отчёт задаёт, куда смотреть первым._")
    lines.append("")

    out = os.path.join(_ROOT, "BURNOUT_AUDIT.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out)


if __name__ == "__main__":
    main()
