#!/usr/bin/env python3
"""
Freeze / robustness validation для текущего propdesk_engine_final.json.
Только измерения; опционально FREEZE_REPORT_OUT → markdown.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

NOISE = 0.17
TRAITS = [
    "RSK",
    "SYS",
    "DPT",
    "LVG",
    "PAT",
    "IMP",
    "INT",
    "NAV",
    "ADP",
    "INN",
    "CTRL",
    "RES",
]


def _arch_seed_salt(code: str) -> int:
    return int(hashlib.md5(code.encode("utf-8")).hexdigest()[:8], 16) % 997


def _clone(state: dict) -> dict:
    return json.loads(json.dumps(state, ensure_ascii=False))


def _reset_engine():
    import propdesk_engine_runtime as m

    m._ENGINE = None


def _set_json(path: str) -> None:
    from propdesk_engine_runtime import set_engine_source

    set_engine_source(os.path.abspath(path))


def greedy_target(state: dict, arch: str) -> str:
    from propdesk_engine_runtime import load_engine, processAnswer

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
            best_sim, best_o = v, o
    return best_o


def noisy_target(state: dict, arch: str, rng: random.Random) -> str:
    from propdesk_engine_runtime import load_engine, processAnswer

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


def run_one(seed: int, pid: str, target: str, mode: str, engine_json: str) -> str:
    _set_json(engine_json)
    from propdesk_engine_runtime import initSession, processAnswer

    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(pid, seed)
    while not state.get("finished"):
        if mode == "clean":
            opt = greedy_target(state, target)
        else:
            opt = noisy_target(state, target, rng)
        state = processAnswer(state, opt)
    return str(state.get("top1") or "?")


def burn_trace(seed: int, pid: str, engine_json: str) -> Tuple[str, List[Tuple[int, str]]]:
    _set_json(engine_json)
    from propdesk_engine_runtime import initSession, processAnswer

    rng = random.Random(seed ^ 0xABCDEF)
    state = initSession(pid, seed)
    trace: List[Tuple[int, str]] = []
    while not state.get("finished"):
        opt = noisy_target(state, "BURNOUT", rng)
        sid = int(state["currentSceneId"])
        trace.append((sid, opt))
        state = processAnswer(state, opt)
    return str(state.get("top1") or "?"), trace


def write_variant(
    base_data: dict,
    scene_id: int,
    option: str,
    new_weights: Dict[str, float],
) -> str:
    d = json.loads(json.dumps(base_data, ensure_ascii=False))
    sc = next(s for s in d["scenes"] if s["id"] == scene_id)
    merged = {k: float(new_weights.get(k, 0.0)) for k in TRAITS}
    sc["weights"][option] = merged
    path = Path(tempfile.gettempdir()) / f"propdesk_loeo_{scene_id}_{option}.json"
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)


def main() -> None:
    engine_path = os.environ.get("PROPDESK_ENGINE_JSON", str(_ROOT / "propdesk_engine_final.json"))
    bands = [430_000, 431_000, 432_000, 433_000, 434_000]
    n_band = 100
    n_tot = len(bands) * n_band
    loeo_n = 200
    loeo_base = 435_000

    base_data = json.loads(Path(engine_path).read_text(encoding="utf-8"))

    def sw(sid: int) -> dict:
        return next(s for s in base_data["scenes"] if s["id"] == sid)

    b24 = {k: float(sw(24)["weights"]["B"].get(k, 0)) for k in TRAITS}
    b41 = {k: float(sw(41)["weights"]["C"].get(k, 0)) for k in TRAITS}

    minus_24b = dict(b24)
    minus_24b.update({"PAT": -1, "RES": -1, "SYS": -1, "DPT": -1, "ADP": -1})
    minus_37d = {k: 0.0 for k in TRAITS}
    minus_41c = dict(b41)
    minus_41c["PAT"] = 0.0
    minus_41c["RES"] = 0.0

    lines: List[str] = []
    lines.append("# BURNOUT freeze validation report")
    lines.append("")
    lines.append(f"- Engine: `{engine_path}`")
    lines.append(f"- OOS bands: {bands} × {n_band} seeds (formula: `band + i*31 + salt`)")
    lines.append("")

    # --- 1–2 BURNOUT ---
    all_clean: List[float] = []
    all_noisy: List[float] = []
    agg_wrong = Counter()
    band_rows = []

    for bb in bands:
        ch = nh = 0
        wrong_n = Counter()
        for i in range(n_band):
            sc = bb + i * 31 + _arch_seed_salt("BURNOUTfull_engine_clean")
            sn = bb + i * 31 + _arch_seed_salt("BURNOUTfull_engine_noisy")
            t_c = run_one(sc, f"c_{bb}_{i}", "BURNOUT", "clean", engine_path)
            t_n = run_one(sn, f"n_{bb}_{i}", "BURNOUT", "noisy", engine_path)
            if t_c == "BURNOUT":
                ch += 1
            if t_n == "BURNOUT":
                nh += 1
            else:
                wrong_n[t_n] += 1
                agg_wrong[t_n] += 1
        all_clean.append(ch / n_band)
        all_noisy.append(nh / n_band)
        band_rows.append((bb, ch, nh, wrong_n))

    total_clean = sum(br[1] for br in band_rows)
    total_noisy = sum(br[2] for br in band_rows)
    drifter_miss = agg_wrong.get("DRIFTER", 0)

    lines.append("## A. Out-of-sample BURNOUT")
    lines.append("")
    lines.append("| band_base | clean | noisy | wrong-top1 (miss, top-5) |")
    lines.append("|-----------|-------|-------|----------------------------|")
    for bb, ch, nh, wn in band_rows:
        top_w = ", ".join(f"{a}×{c}" for a, c in wn.most_common(5))
        lines.append(
            f"| {bb} | {ch}/{n_band} ({ch/n_band:.0%}) | {nh}/{n_band} ({nh/n_band:.0%}) | {top_w or '—'} |"
        )
    lines.append("")
    lines.append("## B. Aggregate")
    lines.append("")
    lines.append(f"- **Clean** total: {total_clean}/{n_tot} = **{100*total_clean/n_tot:.2f}%**")
    lines.append(f"- **Noisy** total: {total_noisy}/{n_tot} = **{100*total_noisy/n_tot:.2f}%**")
    lines.append(
        f"- **Clean** mean/min/max across bands: {100*sum(all_clean)/5:.2f}% / {100*min(all_clean):.2f}% / {100*max(all_clean):.2f}%"
    )
    lines.append(
        f"- **Noisy** mean/min/max across bands: {100*sum(all_noisy)/5:.2f}% / {100*min(all_noisy):.2f}% / {100*max(all_noisy):.2f}%"
    )
    lines.append("")
    lines.append("### Wrong-top1 (noisy misses, all 500)")
    lines.append("")
    for a, c in sorted(agg_wrong.items(), key=lambda x: -x[1]):
        lines.append(f"- **{a}**: {c}")
    lines.append("")
    lines.append(
        f"- DRIFTER as wrong-top1: **{drifter_miss}** / **{n_tot - total_noisy}** misses "
        f"({100*drifter_miss/(n_tot-total_noisy) if (n_tot-total_noisy) else 0:.1f}% of misses)"
    )
    lines.append("")

    # --- 3 Focused ---
    lines.append("## C. Focused noisy regression (same 5×100 seeds)")
    lines.append("")
    hdr = "| band_base | BURNOUT | DRIFTER | SHARK | CONTROL_FREAK |"
    sep = "|-----------|---------|---------|-------|---------------|"
    lines.append(hdr)
    lines.append(sep)
    # BURNOUT: same salt as burnout_comprehensive_audit; остальные — как full_regression (arch code)
    salt_t = {
        "BURNOUT": "BURNOUTfull_engine_noisy",
        "DRIFTER": "DRIFTER",
        "SHARK": "SHARK",
        "CONTROL_FREAK": "CONTROL_FREAK",
    }
    agg_f = {k: 0 for k in ["BURNOUT", "DRIFTER", "SHARK", "CONTROL_FREAK"]}

    for bb in bands:
        row = [str(bb)]
        for key in ["BURNOUT", "DRIFTER", "SHARK", "CONTROL_FREAK"]:
            hits = 0
            for i in range(n_band):
                s = bb + i * 31 + _arch_seed_salt(salt_t[key])
                t1 = run_one(s, f"rf_{key}_{bb}_{i}", key, "noisy", engine_path)
                if t1 == key:
                    hits += 1
            agg_f[key] += hits
            row.append(f"{hits}/{n_band}")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("")
    lines.append("| target | aggregate 500 |")
    lines.append("|--------|-----------------|")
    for key in ["BURNOUT", "DRIFTER", "SHARK", "CONTROL_FREAK"]:
        lines.append(f"| {key} | {agg_f[key]}/{n_tot} ({100*agg_f[key]/n_tot:.2f}%) |")
    lines.append("")

    # --- 4 LOEO ---
    lines.append("## D. Leave-one-edge-out (200 seeds, base 435000)")
    lines.append("")
    lines.append(
        "- **minus 24:B**: PAT/RES −1 each (weaker vs baseline −2), SYS/DPT/ADP keep −1."
    )
    lines.append("- **minus 37:D**: all traits 0 for D.")
    lines.append("- **minus 41:C**: PAT and RES set to 0 (rest unchanged).")
    lines.append("")

    p0 = engine_path
    p24 = write_variant(base_data, 24, "B", minus_24b)
    p37 = write_variant(base_data, 37, "D", minus_37d)
    p41 = write_variant(base_data, 41, "C", minus_41c)

    def count_burn(path: str) -> int:
        h = 0
        for i in range(loeo_n):
            s = loeo_base + i * 31 + _arch_seed_salt("BURNOUTfull_engine_noisy")
            if run_one(s, f"lo_{i}", "BURNOUT", "noisy", path) == "BURNOUT":
                h += 1
        return h

    c0, c24, c37, c41 = count_burn(p0), count_burn(p24), count_burn(p37), count_burn(p41)
    lines.append("| variant | hits/200 |")
    lines.append("|---------|----------|")
    lines.append(f"| baseline | {c0}/200 ({100*c0/loeo_n:.1f}%) |")
    lines.append(f"| minus 24:B | {c24}/200 ({100*c24/loeo_n:.1f}%) |")
    lines.append(f"| minus 37:D | {c37}/200 ({100*c37/loeo_n:.1f}%) |")
    lines.append(f"| minus 41:C | {c41}/200 ({100*c41/loeo_n:.1f}%) |")
    lines.append("")

    # --- 5 Watchlist ---
    lines.append("## E. Post-patch edge watchlist (500 noisy BURNOUT runs)")
    lines.append("")

    miss_hit: Dict[Tuple[int, str], set] = defaultdict(set)
    hit_hit: Dict[Tuple[int, str], set] = defaultdict(set)
    n_hit_tr = 0
    n_miss_tr = 0
    for bb in bands:
        for i in range(n_band):
            s = bb + i * 31 + _arch_seed_salt("BURNOUTfull_engine_noisy")
            t1, tr = burn_trace(s, f"tr_{bb}_{i}", engine_path)
            seen = set(tr)
            if t1 == "BURNOUT":
                n_hit_tr += 1
                for e in seen:
                    hit_hit[e].add((bb, i))
            else:
                n_miss_tr += 1
                for e in seen:
                    miss_hit[e].add((bb, i))

    lifts: List[Tuple[float, int, int, Tuple[int, str]]] = []
    all_e = set(hit_hit.keys()) | set(miss_hit.keys())
    for e in all_e:
        h = len(hit_hit[e])
        m = len(miss_hit[e])
        ph = h / n_hit_tr if n_hit_tr else 0
        pm = m / n_miss_tr if n_miss_tr else 0
        lift = (pm / ph) if ph > 1e-12 else float("inf")
        lifts.append((lift, m, h, e))
    lifts.sort(reverse=True, key=lambda x: (min(x[0], 1e9), x[1]))

    lines.append("Top edges by lift (≥3 miss-runs):")
    for lift, m, h, e in lifts:
        if m < 3:
            continue
        inf = "∞" if lift > 1e6 else f"{lift:.2f}"
        lines.append(f"- **{e[0]}:{e[1]}** lift={inf} mruns={m} hruns={h}")

    lines.append("")
    lines.append("Watchlist:")
    for sid, opt in [(43, "C"), (45, "C"), (46, "C"), (40, "C")]:
        e = (sid, opt)
        m, h = len(miss_hit.get(e, ())), len(hit_hit.get(e, ()))
        ph = h / n_hit_tr if n_hit_tr else 0
        pm = m / n_miss_tr if n_miss_tr else 0
        lift = (pm / ph) if ph > 1e-12 else float("inf")
        li = "inf" if lift > 1e6 else f"{lift:.2f}"
        lines.append(f"- **{sid}:{opt}**: miss_runs={m}, hit_runs={h}, P_miss={pm:.3f}, P_hit={ph:.3f}, lift={li}")

    lines.append("")

    # --- 6 Verdict ---
    lines.append("## F. Acceptance & verdict")
    lines.append("")
    ok_n = total_noisy / n_tot >= 0.80
    ok_band = min(all_noisy) >= 0.72
    ok_c = total_clean / n_tot >= 0.93
    miss_share_drift = drifter_miss / (n_tot - total_noisy) if (n_tot - total_noisy) else 0.0
    ok_drift = miss_share_drift <= 0.25

    lines.append(f"- BURNOUT noisy aggregate ≥ 80%: **{100*total_noisy/n_tot:.2f}%** → **{'PASS' if ok_n else 'FAIL'}**")
    lines.append(f"- Each noisy band ≥ 72%: min **{100*min(all_noisy):.2f}%** → **{'PASS' if ok_band else 'FAIL'}**")
    lines.append(f"- BURNOUT clean aggregate ≥ 93%: **{100*total_clean/n_tot:.2f}%** → **{'PASS' if ok_c else 'FAIL'}**")
    lines.append(
        f"- DRIFTER share among wrong-top1 (misses): **{100*miss_share_drift:.1f}%** → flag if dominant (heuristic **{'PASS' if ok_drift else 'REVIEW'}**)"
    )
    lines.append("")
    verdict = "FREEZE" if (ok_n and ok_band and ok_c) else "REVIEW"
    lines.append(f"### Verdict: **{verdict}**")
    lines.append("")

    text = "\n".join(lines)
    print(text)
    out = os.environ.get("FREEZE_REPORT_OUT")
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")
        print(f"\nWrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
