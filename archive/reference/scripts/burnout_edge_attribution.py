#!/usr/bin/env python3
"""Каузальная таблица (scene, option): lift = P(edge|miss)/P(edge|hit) для noisy→BURNOUT."""
from __future__ import annotations

import hashlib
import os
import random
import sys
from collections import Counter, defaultdict
from typing import Dict, Set, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))

from propdesk_engine_runtime import initSession, load_engine, processAnswer  # noqa: E402

TARGET = "BURNOUT"
N_SEEDS = 100
BASE_SEED = 420_000
NOISE = 0.17


def _arch_seed_salt(code: str) -> int:
    return int(hashlib.md5(code.encode("utf-8")).hexdigest()[:8], 16) % 997


def _clone(state: dict) -> dict:
    import json as _j

    return _j.loads(_j.dumps(state, ensure_ascii=False))


def noisy_target(state: dict, arch: str, rng: random.Random) -> str:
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
    if rng.random() >= NOISE:
        return scored[0][0]
    if len(scored) >= 2 and rng.random() < 0.7:
        return scored[1][0]
    return rng.choice([x[0] for x in scored[1:]]) if len(scored) > 1 else scored[0][0]


def main() -> None:
    load_engine()
    hits: list = []
    misses: list = []
    for i in range(N_SEEDS):
        s = BASE_SEED + i * 31 + _arch_seed_salt("BURNOUTfull_engine_noisy")
        rng = random.Random(s ^ 0xABCDEF)
        state = initSession(f"n_{i}", s)
        trace: list = []
        while not state.get("finished"):
            opt = noisy_target(state, TARGET, rng)
            sid = int(state["currentSceneId"])
            trace.append((sid, opt))
            state = processAnswer(state, opt)
        t1 = state.get("top1")
        if t1 == TARGET:
            hits.append((trace, t1))
        else:
            misses.append((trace, t1))

    n_hit = len(hits)
    n_miss = len(misses)
    edge_hit_runs: Dict[Tuple[int, str], Set[int]] = defaultdict(set)
    edge_miss_runs: Dict[Tuple[int, str], Set[int]] = defaultdict(set)
    edge_wrong: Dict[Tuple[int, str], Counter] = defaultdict(Counter)

    for i, (tr, _) in enumerate(hits):
        for e in set(tr):
            edge_hit_runs[e].add(i)
    for i, (tr, t1) in enumerate(misses):
        w = str(t1 or "?")
        for e in set(tr):
            edge_miss_runs[e].add(i)
            edge_wrong[e][w] += 1

    rows = []
    all_e = set(edge_hit_runs.keys()) | set(edge_miss_runs.keys())
    for e in all_e:
        h = len(edge_hit_runs[e])
        m = len(edge_miss_runs[e])
        ph = h / n_hit if n_hit else 0.0
        pm = m / n_miss if n_miss else 0.0
        lift = (pm / ph) if ph > 1e-12 else float("inf")
        tot = h + m
        m_when = m / tot if tot else 0.0
        rows.append((lift, m, h, e[0], e[1], ph, pm, m_when, edge_wrong[e].most_common(4)))

    rows.sort(reverse=True, key=lambda x: (x[0] if x[0] != float("inf") else 1e9, x[1]))

    print(f"# noisy→{TARGET}, seeds={N_SEEDS}, base_seed={BASE_SEED}, hit={n_hit}, miss={n_miss}\n")
    print("| edge | mruns | hruns | lift | P\\|miss | P\\|hit | miss\\|visit | wrong-top1 |")
    print("|------|-------|-------|------|---------|--------|------------|------------|")
    for lift, m, h, sid, opt, ph, pm, m_when, wt in rows[:40]:
        wt_s = ", ".join(f"{a}×{c}" for a, c in wt[:3])
        inf = "∞" if lift > 1e6 else f"{lift:.2f}"
        print(f"| {sid}:{opt} | {m} | {h} | {inf} | {pm:.3f} | {ph:.3f} | {m_when:.2f} | {wt_s} |")


if __name__ == "__main__":
    main()
