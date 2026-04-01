#!/usr/bin/env python3
"""
Узкий аудит после фиксации пакета 43–46 как базовой версии DRIFTER.

A) UNSINKABLE как цель (greedy/noisy к симу UNSINKABLE): top1, top2, confidence;
   «уезд в DRIFTER»: top1==DRIFTER; и top2==DRIFTER при top1==UNSINKABLE.
B) GAMBLER / BURNOUT: clean/noisy top1 (50 сидов), как в drifter_pass_report.
C) Короткий итог в конце markdown.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import statistics
import sys
from collections import Counter
from typing import Any, Callable, Dict, List

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _ROOT)
sys.path.insert(0, _SCRIPTS_DIR)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import load_engine  # noqa: E402

import drifter_pass_report as dpr  # noqa: E402

_arch_seed_salt = dpr._arch_seed_salt
greedy_target = dpr.greedy_target
noisy_target = dpr.noisy_target
run_session = dpr.run_session


def _summarize_unsinkable_block(
    label: str,
    n_seeds: int,
    base_seed: int,
    choose_factory: Callable[[str], Callable],
) -> Dict[str, Any]:
    target = "UNSINKABLE"
    top1_drifter = 0
    top2_drifter_when_top1_uns = 0
    top1_uns = 0
    conf_when_uns: List[float] = []
    top2_counter: Counter = Counter()
    per_seed: List[Dict[str, Any]] = []

    for i in range(n_seeds):
        s = base_seed + i * 31 + _arch_seed_salt(target)
        choose = choose_factory(target)
        r = run_session(s, f"{label}_uns_{i}", choose)
        t1, t2 = r.get("top1"), r.get("top2")
        conf = float(r.get("confidence") or 0.0)
        per_seed.append({"seed": s, "top1": t1, "top2": t2, "confidence": conf})
        if t1 == "DRIFTER":
            top1_drifter += 1
        if t1 == "UNSINKABLE":
            top1_uns += 1
            conf_when_uns.append(conf)
            if t2 == "DRIFTER":
                top2_drifter_when_top1_uns += 1
        if t2:
            top2_counter[str(t2)] += 1

    mc = top2_counter.most_common(3)
    return {
        "label": label,
        "n": n_seeds,
        "top1_unsinkable": top1_uns,
        "top1_drifter": top1_drifter,
        "top2_drifter_given_top1_uns": top2_drifter_when_top1_uns,
        "top2_common": mc,
        "conf_median_when_top1_uns": statistics.median(conf_when_uns) if conf_when_uns else None,
        "conf_mean_when_top1_uns": statistics.mean(conf_when_uns) if conf_when_uns else None,
        "rows": per_seed,
    }


def _archetype_clean_noisy(a: str, n_seeds: int, base_seed: int) -> tuple[int, int, str]:
    confusion: Counter = Counter()
    c_hit = n_hit = 0
    for i in range(n_seeds):
        s = base_seed + i * 31 + _arch_seed_salt(a)
        r1 = run_session(s, f"c_{a}_{i}", lambda st, rng, aa=a: greedy_target(st, aa))
        if r1["top1"] == a:
            c_hit += 1
        if r1.get("top2"):
            confusion[str(r1["top2"])] += 1
        r2 = run_session(
            s + 99_999,
            f"n_{a}_{i}",
            lambda st, rng, aa=a: noisy_target(st, aa, rng, 0.17),
        )
        if r2["top1"] == a:
            n_hit += 1
    mc = confusion.most_common(1)
    cs = f"{mc[0][0]} ({mc[0][1]})" if mc else "—"
    return c_hit, n_hit, cs


def main() -> None:
    n_seeds = 40
    base_seed = 88_000
    eng = load_engine()
    archetypes = [a["code"] for a in eng.archetypes]

    lines: List[str] = []
    lines.append("# Узкий аудит: DRIFTER-пакет v3 (сцены 43–46) — UNSINKABLE vs DRIFTER, GAMBLER/BURNOUT")
    lines.append("")
    lines.append(f"- Сидов на блок UNSINKABLE: **{n_seeds}** (диапазон запроса 30–50), base_seed={base_seed}.")
    lines.append(f"- Движок: `{os.environ.get('PROPDESK_ENGINE_JSON', 'propdesk_engine_final.json')}`.")
    lines.append("")

    # A — UNSINKABLE
    lines.append("## A. UNSINKABLE как цель (clean / noisy)")
    lines.append("")
    lines.append(
        "Метрики: при выборе ходов greedy/noisy к максимуму similarity(**UNSINKABLE**) считаем финальный top1/top2 и confidence."
    )
    lines.append("")
    lines.append("| режим | top1==UNSINKABLE | top1==DRIFTER («уезд» в DRIFTER) | top2==DRIFTER при top1==UNSINKABLE | median conf при top1==UNSINKABLE | чаще всего top2 |")
    lines.append("|-------|------------------|-----------------------------------|-------------------------------------|-----------------------------------|------------------|")

    for label, factory in (
        (
            "clean",
            lambda tgt: (lambda st, rng, tt=tgt: greedy_target(st, tt)),
        ),
        (
            "noisy",
            lambda tgt: (lambda st, rng, tt=tgt: noisy_target(st, tt, rng, 0.17)),
        ),
    ):
        block = _summarize_unsinkable_block(label, n_seeds, base_seed, factory)
        t2s = ", ".join(f"{k}×{v}" for k, v in block["top2_common"]) or "—"
        med = block["conf_median_when_top1_uns"]
        med_s = f"{med:.4f}" if med is not None else "—"
        den_u = block["top1_unsinkable"]
        t2_given = (
            f"{block['top2_drifter_given_top1_uns']}/{den_u}"
            if den_u
            else f"{block['top2_drifter_given_top1_uns']}/—"
        )
        lines.append(
            f"| **{label}** | {block['top1_unsinkable']}/{n_seeds} | {block['top1_drifter']}/{n_seeds} | "
            f"{t2_given} | {med_s} | {t2s} |"
        )
    lines.append("")
    lines.append(
        "Колонка *top2==DRIFTER при top1==UNSINKABLE*: числитель — сколько раз среди прогонов с top1=UNSINKABLE второе место занял DRIFTER; знаменатель — число таких прогонов."
    )
    lines.append("")

    # Деталь: первые 5 сидов clean для прозрачности
    clean_block = _summarize_unsinkable_block("clean", n_seeds, base_seed, lambda tgt: (lambda st, rng, tt=tgt: greedy_target(st, tt)))
    lines.append("### Примеры (clean, первые 5 сидов)")
    lines.append("")
    lines.append("| seed | top1 | top2 | confidence |")
    lines.append("|------|------|------|------------|")
    for row in clean_block["rows"][:5]:
        lines.append(
            f"| {row['seed']} | {row['top1']} | {row.get('top2') or '—'} | {row['confidence']:.4f} |"
        )
    lines.append("")

    # B — GAMBLER / BURNOUT
    lines.append("## B. GAMBLER и BURNOUT (50 сидов, clean / noisy)")
    lines.append("")
    lines.append("| архетип | clean top1 | noisy top1 | главная путаница top2 (clean) |")
    lines.append("|---------|------------|------------|--------------------------------|")
    n50 = 50
    b50 = 70_000
    for code in ("GAMBLER", "BURNOUT"):
        if code not in archetypes:
            lines.append(f"| {code} | — | — | (нет в engine) |")
            continue
        ch, nh, cs = _archetype_clean_noisy(code, n50, b50)
        lines.append(f"| **{code}** | {ch}/{n50} ({ch/n50:.0%}) | {nh}/{n50} ({nh/n50:.0%}) | {cs} |")
    lines.append("")
    lines.append(
        "Ориентир «до пакета 43–46» в репозитории как отдельный снимок не хранится; "
        "для сравнения перезапустите `archive/reference/scripts/drifter_pass_report.py` или смотрите историю git."
    )
    lines.append("")

    # C — итог
    cb = _summarize_unsinkable_block("clean", n_seeds, base_seed, lambda tgt: (lambda st, rng, tt=tgt: greedy_target(st, tt)))
    nb = _summarize_unsinkable_block("noisy", n_seeds, base_seed, lambda tgt: (lambda st, rng, tt=tgt: noisy_target(st, tt, rng, 0.17)))

    lines.append("## C. Итог")
    lines.append("")
    lines.append(
        "- **Пакет 43–46 фиксируем** как базовую линию DRIFTER (источник сцен — `packs/drifter/drifter_scene_pack_v3_final.json`, движок и Excel синхронизированы)."
    )
    t1c, t1n = cb["top1_drifter"], nb["top1_drifter"]
    if t1c or t1n:
        lines.append(
            f"  - **Top1 уходит в DRIFTER** при игре в UNSINKABLE: clean **{t1c}/{n_seeds}**, noisy **{t1n}/{n_seeds}**."
        )
    else:
        lines.append(
            "  - **Top1 → DRIFTER** при целевом UNSINKABLE в этом прогоне не наблюдается (clean и noisy — 0)."
        )
    lines.append(
        f"  - **Top2 = DRIFTER при top1 = UNSINKABLE** (близость черт): clean **{cb['top2_drifter_given_top1_uns']}/{cb['top1_unsinkable']}**, noisy **{nb['top2_drifter_given_top1_uns']}/{nb['top1_unsinkable']}** — основной узкий хвост путаницы UNSINKABLE↔DRIFTER по этому тесту."
    )
    if nb["top1_unsinkable"] < n_seeds:
        lines.append(
            f"  - Noisy: **{n_seeds - nb['top1_unsinkable']}** прогонов с top1≠UNSINKABLE (см. таблицу A)."
        )
    lines.append("")

    out = os.path.join(_ROOT, "DRIFTER_PACK_V3_NARROW_AUDIT.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(out)


if __name__ == "__main__":
    main()
