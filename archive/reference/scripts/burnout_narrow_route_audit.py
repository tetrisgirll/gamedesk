#!/usr/bin/env python3
"""
Узкий аудит BURNOUT: noisy-прогоны, сцены 16/25/28/32 в маршруте,
промахи → топ (scene, option) для UNSINKABLE и DRIFTER как top1.

Не меняет движок. Пишет BURNOUT_NARROW_ROUTE_AUDIT.md (временный артефакт; зафиксированные веса —
propdesk_engine_final.json / archive/reference/scripts/burnout_applied_weight_package.json).
Сцены 43–46 (пакет DRIFTER) не предлагаются к правке весов в §пакет.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from collections import Counter
from typing import Any, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
APPLIED_PACKAGE_JSON = os.path.join(_SCRIPTS_DIR, "burnout_applied_weight_package.json")
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import initSession, load_engine, processAnswer  # noqa: E402

TARGET = "BURNOUT"
ROUTE_FOCUS = frozenset({16, 25, 28, 32})
DRIFTER_SCENES = frozenset({43, 44, 45, 46})
TRAIT_CODES = ["RSK", "SYS", "DPT", "LVG", "PAT", "IMP", "INT", "NAV", "ADP", "INN", "CTRL", "RES"]


def _arch_seed_salt(code: str) -> int:
    h = hashlib.md5(code.encode("utf-8")).hexdigest()
    return int(h[:8], 16) % 997


def _clone(state: dict) -> dict:
    return json.loads(json.dumps(state, ensure_ascii=False))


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


def run_traced(seed: int, pid: str, choose) -> Dict[str, Any]:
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
        "trace": trace,
    }


def _weights_line(w: Dict[str, Any]) -> str:
    parts = [f"{t}={w.get(t, 0)}" for t in TRAIT_CODES if w.get(t, 0) != 0]
    return ", ".join(parts) if parts else "(все 0)"


def main() -> None:
    eng = load_engine()
    cfg_path = os.environ["PROPDESK_ENGINE_JSON"]
    n_seeds = 100
    base_seed = 310_000

    runs: List[Dict[str, Any]] = []
    for i in range(n_seeds):
        s = base_seed + i * 31 + _arch_seed_salt("BURNOUT_noisy_route")
        r = run_traced(
            s,
            f"bn_{i}",
            lambda st, rng: noisy_target(st, TARGET, rng, 0.17),
        )
        runs.append(r)

    hits = [r for r in runs if r["top1"] == TARGET]
    misses = [r for r in runs if r["top1"] != TARGET]
    miss_un = [r for r in misses if r["top1"] == "UNSINKABLE"]
    miss_dr = [r for r in misses if r["top1"] == "DRIFTER"]

    lines: List[str] = []
    lines.append("# Узкий аудит BURNOUT: маршрут 16/25/28/32 и промахи (noisy)")
    lines.append("")
    lines.append(f"- Прогонов noisy→**BURNOUT**: **{n_seeds}**, base_seed={base_seed}.")
    lines.append(f"- Движок: `{cfg_path}`.")
    lines.append(f"- top1==BURNOUT: **{len(hits)}/{n_seeds}**; промахи: **{len(misses)}/{n_seeds}**.")
    lines.append("")

    # --- 1. Route focus scenes ---
    lines.append("## 1. Маршрут: сцены 16, 25, 28, 32 (noisy, цель BURNOUT)")
    lines.append("")

    def scene_stats(subset: List[Dict[str, Any]], label: str) -> None:
        lines.append(f"### {label} (n={len(subset)})")
        lines.append("")
        lines.append("| sceneId | доля прогонов с ≥1 визитом | среднее число визитов на прогон |")
        lines.append("|---------|----------------------------|----------------------------------|")
        for sid in sorted(ROUTE_FOCUS):
            with_visit = sum(1 for r in subset if sum(1 for s, _ in r["trace"] if s == sid) > 0)
            visits = [sum(1 for s, _ in r["trace"] if s == sid) for r in subset]
            avg_v = sum(visits) / len(subset) if subset else 0.0
            frac = with_visit / len(subset) if subset else 0.0
            title = (eng.scenes_by_id.get(sid) or {}).get("title", "")[:36]
            lines.append(f"| **{sid}** ({title}) | {with_visit}/{len(subset) if subset else 0} ({frac:.0%}) | {avg_v:.2f} |")
        lines.append("")

        lines.append("**Какие опции чаще берутся** в этих сценах (сумма по ходам, только указанные sceneId):")
        lines.append("")
        opt_ct: Counter = Counter()
        for r in subset:
            for s, o in r["trace"]:
                if s in ROUTE_FOCUS:
                    opt_ct[(s, o)] += 1
        for (s, o), c in opt_ct.most_common(16):
            title = (eng.scenes_by_id.get(s) or {}).get("title", "?")[:32]
            lines.append(f"- **{s}:{o}** ({title}) — **×{c}**")
        lines.append("")

    scene_stats(runs, "Все noisy-прогоны")
    scene_stats(hits, "Только top1=BURNOUT")
    scene_stats(misses, "Только промахи (top1≠BURNOUT)")

    def frac_visit(subset: List[Dict[str, Any]], sid: int) -> float:
        if not subset:
            return 0.0
        return sum(1 for r in subset if sum(1 for s, _ in r["trace"] if s == sid) > 0) / len(subset)

    lines.append("**Хватает ли 16/25/28/32, чтобы BURNOUT успел проявиться?** (по этой выборке)")
    lines.append("")
    f25_hit, f25_miss = frac_visit(hits, 25), frac_visit(misses, 25)
    f16_hit, f16_miss = frac_visit(hits, 16), frac_visit(misses, 16)
    lines.append(
        f"- Сцена **25**: доля прогонов с визитом — **{f25_hit:.0%}** при top1=BURNOUT vs **{f25_miss:.0%}** при промахе. "
        f"Сцена **16**: **{f16_hit:.0%}** vs **{f16_miss:.0%}**."
    )
    lines.append(
        "- **32** и **28** почти не попадают в маршрут → узкое место noisy-BURNOUT **не** «не хватает 32/28», а **редкий показ** и **другие сцены**."
    )
    if f25_hit > f25_miss + 0.05:
        lines.append(
            "- Сцена **25** чаще на **успешных** траекториях: это намёк на **маршрутный вес** показа 25, но отдельный маршрутный патч здесь не делаем (выбран пакет только по весам)."
        )
    lines.append("")

    # --- 2. Edge attribution for UNSINKABLE / DRIFTER top1 misses ---
    def top_edges_for_misses(miss_list: List[Dict[str, Any]], top_n: int = 10) -> List[Tuple[Tuple[int, str], int]]:
        ct: Counter = Counter()
        for r in miss_list:
            for edge in r["trace"]:
                ct[edge] += 1
        return ct.most_common(top_n)

    def format_edge_block(
        title: str,
        miss_list: List[Dict[str, Any]],
        top_n: int,
    ) -> None:
        lines.append(f"## 2{title}")
        lines.append("")
        if not miss_list:
            lines.append("_В этой выборке таких финалов нет._")
            lines.append("")
            return
        edges = top_edges_for_misses(miss_list, top_n)
        t2_all: Counter = Counter()
        for r in miss_list:
            if r.get("top2"):
                t2_all[str(r["top2"])] += 1
        t2s = ", ".join(f"{k}×{v}" for k, v in t2_all.most_common(6))
        lines.append(f"Прогонов: **{len(miss_list)}**. Распределение **top2**: {t2s}.")
        lines.append("")
        lines.append("| sceneId | opt | счётчик ходов | веса (нетривиальные) | top1 / top2 в этих прогонах |")
        lines.append("|---------|-----|---------------|----------------------|-----------------------------|")
        for (sid, opt), cnt in edges:
            sc = eng.scenes_by_id.get(sid) or {}
            wmap = (sc.get("weights") or {}).get(opt) or {}
            wstr = _weights_line(wmap if isinstance(wmap, dict) else {})
            # среди прогонов, где на пути встречалось хотя бы раз это ребро
            sub = [r for r in miss_list if (sid, opt) in r["trace"]]
            pair_ct: Counter = Counter()
            for r in sub:
                pair_ct[(str(r.get("top1")), str(r.get("top2") or "—"))] += 1
            pair_s = "; ".join(f"{p[0]}/{p[1]}×{c}" for p, c in pair_ct.most_common(4))
            lines.append(f"| {sid} | {opt} | {cnt} | {wstr} | {pair_s} |")
        lines.append("")
        lines.append(
            "_Счётчик — суммарное число раз, когда на траектории выбрали эту пару (один прогон может внести 1+ раз, если сцена повторилась)._"
        )
        lines.append("")

    format_edge_block("A. Промахи с top1 = UNSINKABLE", miss_un, 10)
    format_edge_block("B. Промахи с top1 = DRIFTER", miss_dr, 10)

    # --- 3. Interpretation ---
    lines.append("## 3. Короткая интерпретация групп")
    lines.append("")
    lines.append(
        "| Направление путаницы | Смысл ответов на кризис (для BURNOUT-цели) |"
    )
    lines.append("|----------------------|--------------------------------------------|")
    lines.append(
        "| **→ UNSINKABLE** | «**выживаю и держу контур**»: адаптация, устойчивость, мягкое делегирование без поломки себя — тянет к высокой **RES/ADP**, низкому давлению на **IMP**. |"
    )
    lines.append(
        "| **→ DRIFTER** | «**не беру ownership**»: снимаю импакт, ухожу в поток, не закрепляю жёсткую позицию — тянет к **IMP↓**, **CTRL↓**, умеренной **PAT**. |"
    )
    lines.append(
        "| **→ BURNOUT (цель)** | «**не тяну** до изнеможения**: истощение по **PAT/RES**, система на пределе — нужны ответы, бьющие в **низкий PAT**, **низкий RES**, размытие **SYS/DPT**. |"
    )
    lines.append("")

    # --- 4. Зафиксированный пакет весов (в JSON) ---
    lines.append("## 4. Зафиксированный пакет правок (только веса, 6 опций)")
    lines.append("")
    lines.append(
        "Канон списка: **`archive/reference/scripts/burnout_applied_weight_package.json`**. "
        "Сцены **43–46**, classifier и тексты не менялись. Пакет уже влит в `propdesk_engine_final.json` (и синк в Excel по `sync_scoring_weights_from_json.py`)."
    )
    lines.append("")
    if os.path.isfile(APPLIED_PACKAGE_JSON):
        with open(APPLIED_PACKAGE_JSON, "r", encoding="utf-8") as f:
            pkg = json.load(f)
        lines.append("| sceneId | option | Δ весов |")
        lines.append("|---------|--------|---------|")
        for p in pkg.get("patches", []):
            d = p.get("delta") or {}
            ds = ", ".join(f"{k}{int(v):+d}" for k, v in sorted(d.items()))
            lines.append(f"| {p.get('scene_id')} | {p.get('option')} | {ds} |")
        lines.append("")
        if pkg.get("note"):
            lines.append(f"_{pkg['note']}_")
            lines.append("")
    else:
        lines.append("_Файл `burnout_applied_weight_package.json` не найден._")
        lines.append("")

    out_md = os.path.join(_ROOT, "BURNOUT_NARROW_ROUTE_AUDIT.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out_md)


if __name__ == "__main__":
    main()
