#!/usr/bin/env python3
import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


ENGINE_JSON_PATH = os.environ.get(
    "PROPDESK_ENGINE_JSON",
    os.path.join(os.path.dirname(__file__), "propdesk_engine_final.json"),
)


def _clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def _mulberry32(seed: int):
    t = seed & 0xFFFFFFFF

    def rng():
        nonlocal t
        t = (t + 0x6D2B79F5) & 0xFFFFFFFF
        x = t
        x = (x ^ (x >> 15)) * (x | 1) & 0xFFFFFFFF
        x ^= x + ((x ^ (x >> 7)) * (x | 61) & 0xFFFFFFFF)
        return ((x ^ (x >> 14)) & 0xFFFFFFFF) / 4294967296.0

    return rng


@dataclass
class Engine:
    traits: List[dict]
    traits_order: List[str]
    archetypes: List[dict]
    classifier: dict
    game_rules: dict
    scenes: List[dict]
    scenes_by_id: Dict[int, dict]
    branching: dict
    scenario_policies: dict

    # precomputes (computed in __post_init__)
    trait_codes: List[str] = field(init=False)
    final_scene_ids: List[int] = field(init=False)
    max_turns: int = field(init=False)
    confidence_thresholds: Dict[str, float] = field(init=False)

    bucket_by_scene_id: Dict[int, str] = field(init=False)
    active_by_scene_id: Dict[int, bool] = field(init=False)

    scene_cap_contrib: Dict[int, Dict[str, float]] = field(init=False)
    scene_span: Dict[int, Dict[str, float]] = field(init=False)
    scene_packages: Dict[int, List[str]] = field(init=False)

    archetype_by_code: Dict[str, dict] = field(init=False)

    forbidden_pairs: List[Tuple[int, int]] = field(init=False)
    no_three_same_bucket: bool = field(init=False)

    routing: dict = field(init=False)

    def __post_init__(self):
        self.trait_codes = self.traits_order
        self.final_scene_ids = list(self.game_rules["final_scene_ids"])
        self.max_turns = int(self.game_rules["max_turns"])
        self.confidence_thresholds = self.game_rules["confidence_thresholds"]
        self.bucket_by_scene_id = {s["id"]: s["map"]["bucket"] for s in self.scenes}
        self.active_by_scene_id = {s["id"]: bool(s.get("active", False)) for s in self.scenes}
        self.forbidden_pairs = [tuple(p) for p in self.game_rules["forbidden_same_run_pairs"]]
        self.no_three_same_bucket = bool(self.game_rules.get("no_three_same_bucket_in_row", True))
        self.routing = self.branching["routing"]

        opts = ["A", "B", "C", "D"]

        # per-scene cap contrib: sum for each trait add max(abs(weight)) among A/B/C/D
        scene_cap_contrib: Dict[int, Dict[str, float]] = {}
        scene_span: Dict[int, Dict[str, float]] = {}
        for sc in self.scenes:
            sid = sc["id"]
            caps = {t: 0.0 for t in self.trait_codes}
            span = {t: 0.0 for t in self.trait_codes}
            # cap
            for t in self.trait_codes:
                values = []
                for o in opts:
                    values.append(float(sc["weights"].get(o, {}).get(t, 0.0)))
                max_abs = max(abs(v) for v in values)
                caps[t] = max_abs

                lo = min(values)
                hi = max(values)
                span[t] = hi - lo
            scene_cap_contrib[sid] = caps
            scene_span[sid] = span

        self.scene_cap_contrib = scene_cap_contrib
        self.scene_span = scene_span

        # scene packages
        scene_packages: Dict[int, List[str]] = {}
        for m in self.branching["packages"]["scene_membership"]:
            scene_packages[int(m["scene_id"])] = list(m.get("packages", []))
        self.scene_packages = scene_packages

        self.archetype_by_code = {a["code"]: a for a in self.archetypes}


_ENGINE: Optional[Engine] = None


def _sha256_file(path: str) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def engine_runtime_fingerprint() -> Dict[str, Any]:
    """Stable identity of runtime + JSON on disk (for deploy / prod checks)."""
    rt = os.path.abspath(__file__)
    jpath = os.path.abspath(ENGINE_JSON_PATH)
    return {
        "runtimePath": rt,
        "engineJsonPath": jpath,
        "runtimeSha256": _sha256_file(rt),
        "engineJsonSha256": _sha256_file(jpath),
        "earlyRouteJitter": True,
    }


def set_engine_source(path: str) -> None:
    """Switch JSON source and drop cached Engine (ablation / tests)."""
    global ENGINE_JSON_PATH, _ENGINE
    ENGINE_JSON_PATH = path
    _ENGINE = None


def load_engine() -> Engine:
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE

    with open(ENGINE_JSON_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    _ENGINE = Engine(
        traits=cfg["traits"],
        traits_order=cfg["classifier"]["traits_order"],
        archetypes=cfg["archetypes"],
        classifier=cfg["classifier"],
        game_rules=cfg["game_rules"],
        scenes=cfg["scenes"],
        scenes_by_id={s["id"]: s for s in cfg["scenes"]},
        branching=cfg["branching"],
        scenario_policies=cfg.get("scenario_policies", {}),
    )
    return _ENGINE


EngineState = Dict[str, Any]


def initSession(userId: str, seed: int) -> EngineState:
    eng = load_engine()
    scores = {t: 0.0 for t in eng.trait_codes}
    caps = {t: 0.0 for t in eng.trait_codes}
    idx = {t: 0.0 for t in eng.trait_codes}

    return {
        "userId": userId,
        "sessionSeed": int(seed) & 0xFFFFFFFF,
        "rngState": int(seed) & 0xFFFFFFFF,
        "turn": 1,
        "currentSceneId": int(eng.game_rules["start_scene_id"]),
        "usedSceneIds": [],
        "traitScores": scores,
        "traitCaps": caps,
        "traitIdx": idx,
        "sims": [],
        "top1": None,
        "top2": None,
        "confidence": 0.0,
        "stableTop1Count": 0,
        "finished": False,
        "finalSceneId": None,
        "answeredOptions": [],
    }


def getCurrentScene(state: EngineState) -> dict:
    eng = load_engine()
    scene = eng.scenes_by_id.get(int(state["currentSceneId"]))
    if not scene:
        raise KeyError(f"Scene {state['currentSceneId']} not found")
    return {
        "id": scene["id"],
        "title": scene["title"],
        "system": scene["system"],
        "messages": scene["messages"],
        "options": scene["options"],
    }


def _route_diversity_perturbation(state: EngineState, scene_id: int, turn: int) -> float:
    """
    Breaks deterministic rails (e.g. always 6→2→4) when diagnostic_gain + bonuses tie across
    players after the same start scene. Uses sessionSeed, userId, full option path, route, idx.

    Amplitude is intentionally large vs typical score deltas so weighted early tie-break varies.
    """
    used = state.get("usedSceneIds") or []
    path = ",".join(str(x) for x in used)
    uid = str(state.get("userId", ""))
    opts = ",".join(state.get("answeredOptions") or [])
    idx = state.get("traitIdx") or {}
    fp = "|".join(f"{k}:{round(float(idx.get(k, 0.0)), 3)}" for k in sorted(idx.keys()))
    raw = hashlib.sha256(
        f"{int(state.get('sessionSeed', 0))}:{uid}:{turn}:{scene_id}:{path}:{opts}:{fp}".encode("utf-8")
    ).digest()
    u = int.from_bytes(raw[:4], "big") / float(2**32)
    v = int.from_bytes(raw[4:8], "big") / float(2**32)
    w = int.from_bytes(raw[8:12], "big") / float(2**32)
    # ~±4 main + smaller cross-terms — dominates near-ties from identical traitCaps early on
    return (u - 0.5) * 8.0 + (v - 0.5) * 1.5 + (w - 0.5) * 0.75


def _recompute_profile(state: EngineState) -> None:
    eng = load_engine()
    idx = {}
    for t in eng.trait_codes:
        cap = float(state["traitCaps"][t])
        score = float(state["traitScores"][t])
        raw = 0.0 if cap <= 0 else score / cap
        idx[t] = _clamp(raw, -1.0, 1.0)
    state["traitIdx"] = idx

    sims = []
    for a in eng.archetypes:
        code = a["code"]
        targets = a["targets"]
        dist = 0.0
        for t in eng.trait_codes:
            dist += abs(idx[t] - float(targets.get(t, 0.0)))
        dist = dist / len(eng.trait_codes)
        sim = 1.0 - dist / 2.0
        sims.append({"code": code, "sim": sim, "dist": dist})
    sims.sort(key=lambda x: x["sim"], reverse=True)
    state["sims"] = sims
    state["top1"] = sims[0]["code"] if sims else None
    state["top2"] = sims[1]["code"] if len(sims) > 1 else None
    state["confidence"] = float(sims[0]["sim"] - sims[1]["sim"]) if len(sims) > 1 else 0.0


def _computeDiagnosticGain(eng: Engine, state: EngineState, sceneId: int, turn: int) -> float:
    """
    diagnostic gain ~ how much idx could span after showing this scene:
    idx_span[t] = span(scene,t) / (cap_current[t] + cap_add_for_scene[t])
    """
    cap_add = eng.scene_cap_contrib[sceneId]
    spans = eng.scene_span[sceneId]

    idx_spans: List[float] = []
    for t in eng.trait_codes:
        cap_new = float(state["traitCaps"][t]) + float(cap_add.get(t, 0.0))
        if cap_new <= 0:
            idx_spans.append(0.0)
        else:
            idx_spans.append(float(spans.get(t, 0.0)) / cap_new)

    idx_spans.sort(reverse=True)
    if 2 <= turn <= 6:
        return float(sum(idx_spans[:4]))
    if 7 <= turn <= 15:
        return float(sum(idx_spans[:2]))
    return 0.0


def _scene_bucket(eng: Engine, sceneId: int) -> str:
    return eng.bucket_by_scene_id.get(sceneId, "unknown")


def _violates_three_bucket(eng: Engine, used: List[int], candidate: int) -> bool:
    if not eng.no_three_same_bucket:
        return False
    if len(used) < 2:
        return False
    b1 = _scene_bucket(eng, used[-1])
    b2 = _scene_bucket(eng, used[-2])
    bc = _scene_bucket(eng, candidate)
    return b1 == b2 == bc


def _violates_forbidden_pair(eng: Engine, used: List[int], candidate: int) -> bool:
    for a, b in eng.forbidden_pairs:
        if candidate == a and b in used:
            return True
        if candidate == b and a in used:
            return True
    return False


def _get_phase(eng: Engine, turn: int) -> dict:
    for p in eng.branching["phases"]:
        if p["turn_from"] <= turn <= p["turn_to"]:
            return p
    raise KeyError(f"No phase for turn={turn}")


def _parse_score_expr(expr: str, sims_by_code: Dict[str, float]) -> float:
    # expr like "max(sim(TECH_ZEALOT), sim(LONE_WOLF))" or "sim(DRIFTER)"
    expr = expr.strip()
    if expr.startswith("sim(") and expr.endswith(")"):
        code = expr[len("sim(") : -1]
        return float(sims_by_code.get(code, 0.0))
    if expr.startswith("max(") and expr.endswith(")"):
        inner = expr[len("max(") : -1]
        codes = []
        # find all sim(CODE) substrings
        for part in inner.split(","):
            part = part.strip()
            if part.startswith("sim(") and part.endswith(")"):
                codes.append(part[len("sim(") : -1].strip())
        return float(max(sims_by_code.get(c, 0.0) for c in codes)) if codes else 0.0
    # fallback
    return 0.0


def _drift_pressure_active(act: dict, state: EngineState, turn: int) -> bool:
    """Weak ownership (all traits low) OR DRIFTER near top-3 / close in sim to leader."""
    dp = act.get("drift_pressure")
    if not dp or not dp.get("enabled"):
        return False
    if turn < int(dp.get("turn_from", 4)):
        return False
    idx = state["traitIdx"]
    wo = dp.get("weak_ownership") or {}
    rules = [(k, v) for k, v in wo.items() if str(k).endswith("_lte")]
    weak = False
    if rules:
        weak = all(float(idx.get(str(t)[: -len("_lte")], 0.0)) <= float(val) for t, val in rules)
    if weak:
        return True
    sims_list = state.get("sims") or []
    if not sims_list:
        return False
    nt = dp.get("drifter_near_top") or {}
    rank = next((i + 1 for i, s in enumerate(sims_list) if s["code"] == "DRIFTER"), 99)
    top1_sim = float(sims_list[0]["sim"])
    drifter_sim = float(next((s["sim"] for s in sims_list if s["code"] == "DRIFTER"), 0.0))
    max_rank = int(nt.get("max_rank", 3))
    gap = float(nt.get("gap_to_top1_lte", 0.08))
    if rank <= max_rank:
        return True
    if (top1_sim - drifter_sim) <= gap:
        return True
    return False


def _activation_packages(eng: Engine, state: EngineState, turn: int) -> Tuple[Optional[str], List[str]]:
    act = eng.branching["packages"]["activation"]
    if turn < int(act["turn_from"]):
        return None, []

    sims_by_code = {s["code"]: float(s["sim"]) for s in state.get("sims", [])}
    pkg_scores = []
    for pkg_name, expr in act["score_formula"].items():
        pkg_scores.append((pkg_name, _parse_score_expr(str(expr), sims_by_code)))
    pkg_scores.sort(key=lambda x: x[1], reverse=True)

    primary = pkg_scores[0][0] if pkg_scores else None
    if not primary:
        return None, []

    best = pkg_scores[0][1]
    secondary = [p for (p, sc) in pkg_scores[1:] if (best - sc) <= 0.06]

    def _risk_burnout_over_drift() -> bool:
        """Не уводить в drift-пакет, если профиль ближе к BURNOUT, чем к DRIFTER (noisy BURNOUT)."""
        bu = float(sims_by_code.get("BURNOUT", 0.0))
        dr = float(sims_by_code.get("DRIFTER", 0.0))
        return bu > dr + 0.02

    # drift_pressure: weak ownership or DRIFTER near podium → prioritize drift package routing
    if _drift_pressure_active(act, state, turn) and not _risk_burnout_over_drift():
        primary = "drift"
        drifter_sim = sims_by_code.get("DRIFTER", best)
        secondary = [p for (p, sc) in pkg_scores if p != "drift" and (drifter_sim - sc) <= 0.06]
    # drift_override (legacy): high DRIFTER sim + trait gate
    elif act.get("drift_override") and act["drift_override"].get("enabled"):
        drift_override = act["drift_override"]
        drift_sim = sims_by_code.get("DRIFTER", 0.0)
        if drift_sim >= float(drift_override.get("sim_gte", 0.0)):
            tr = drift_override.get("trait_rule", {})
            ok = True
            for trait, val in tr.items():
                if trait.endswith("_lte"):
                    t = trait[: -len("_lte")]
                    ok = ok and state["traitIdx"].get(t, 0.0) <= float(val)
            if ok and not _risk_burnout_over_drift():
                primary = "drift"
                primary_score = sims_by_code.get("DRIFTER", best)
                secondary = [p for (p, sc) in pkg_scores if primary_score - sc <= 0.06]

    return primary, secondary


def _staged_must_show_scene_ids(d: dict, used_ids: List[int], turn: int) -> Optional[List[int]]:
    """First overdue stage (in must_show_by order) with no scene from that stage used yet."""
    stages = d.get("stages")
    if not stages:
        return None
    used = {int(x) for x in used_ids}
    for st in sorted(stages, key=lambda x: int(x["must_show_by"])):
        ids = {int(x) for x in st["scene_ids"]}
        if used & ids:
            continue
        if turn > int(st["must_show_by"]):
            return list(ids)
        return None
    return None


def _package_must_show_scene_ids(d: dict, used_ids: List[int], turn: int) -> Optional[List[int]]:
    if d.get("stages"):
        return _staged_must_show_scene_ids(d, used_ids, turn)
    must_by = int(d.get("must_show_by", 999999))
    sid_set = {int(x) for x in d.get("scene_ids", [])}
    already = any(int(u) in sid_set for u in used_ids)
    if turn > must_by and not already:
        return list(int(x) for x in d.get("scene_ids", []))
    return None


def _pick_next_scene_id(eng: Engine, state: EngineState) -> int:
    turn = int(state["turn"])
    phase = _get_phase(eng, turn)
    candidates = list(phase["base_pool"])
    cooldown_defs = eng.routing["bonuses_and_penalties"].get("cooldown_groups", {})
    used_ids = list(state["usedSceneIds"])

    def is_allowed_scene(s: dict) -> bool:
        sid = int(s["id"])
        if not bool(s.get("active", False)):
            return False
        if sid in used_ids:
            return False
        if turn < 12 and sid in eng.final_scene_ids:
            return False
        if int(s["map"]["min_turn"]) > turn:
            return False
        if _violates_forbidden_pair(eng, used_ids, sid):
            return False
        if _violates_three_bucket(eng, used_ids, sid):
            return False

        # cooldown filter from map.cooldown_groups (selector_steps: cooldown по cooldown_groups/actor_tags)
        cooldown_names = s["map"].get("cooldown_groups") or []
        if cooldown_names:
            for gname in cooldown_names:
                gdef = cooldown_defs.get(gname)
                if not gdef:
                    continue
                lb = int(gdef.get("lookback", 0))
                if lb <= 0:
                    continue
                recent_lb = used_ids[-lb:]
                grp_ids = set(gdef.get("scene_ids", []))
                if any(x in grp_ids for x in recent_lb):
                    return False

        # exclusive_group
        exg = s["map"].get("exclusive_group")
        if exg:
            for us in used_ids:
                us_scene = eng.scenes_by_id.get(int(us))
                if us_scene and us_scene["map"].get("exclusive_group") == exg:
                    return False
        return True

    # selector_steps: on turns 3–4 при control-style добавить governance-кейсы [12,14,15,18,24,40]
    if turn in (3, 4):
        cs = eng.game_rules.get("control_style_thresholds", {})
        ctrl_ok = (
            float(state["traitIdx"].get("CTRL", 0.0)) >= float(cs.get("CTRL_gte", 0.0))
            and float(state["traitIdx"].get("SYS", 0.0)) >= float(cs.get("SYS_gte", 0.0))
            and float(state["traitIdx"].get("NAV", 0.0)) <= float(cs.get("NAV_lte", 0.0))
            and float(state["traitIdx"].get("LVG", 0.0)) <= float(cs.get("LVG_lte", 0.0))
        )
        if ctrl_ok:
            candidates.extend([12, 14, 15, 18, 24, 40])
            # keep unique but stable
            seen = set()
            uniq = []
            for x in candidates:
                if x in seen:
                    continue
                seen.add(x)
                uniq.append(x)
            candidates = uniq

    # map to scenes and filter
    filtered = []
    for sid in candidates:
        s = eng.scenes_by_id.get(int(sid))
        if not s:
            continue
        if is_allowed_scene(s):
            filtered.append(s)

    if not filtered:
        # Strict fallback: never break core guards (used/inactive/final<12/forbidden/bucket3/exclusive/cooldown).
        # 1) try same phase base_pool
        filtered = [eng.scenes_by_id[int(sid)] for sid in candidates if int(sid) in eng.scenes_by_id and is_allowed_scene(eng.scenes_by_id[int(sid)])]
        # 2) if still empty, expand to all scenes but keep same strict guards
        if not filtered:
            filtered = [s for s in eng.scenes if is_allowed_scene(s)]

    # anchors: if overdue and not closed => restrict
    for anchor in eng.branching["anchors"]:
        closed = any(
            us in anchor["scene_ids"] for us in state["usedSceneIds"]
        )
        if closed:
            continue
        if turn > int(anchor["deadline"]):
            anchor_sids = set(anchor["scene_ids"])
            restricted = [s for s in filtered if int(s["id"]) in anchor_sids]
            if restricted:
                filtered = restricted

    # packages activation -> must_show_by restriction for active packages (primary + secondary)
    primary_pkg, secondary_pkgs = _activation_packages(eng, state, turn)
    active_pkgs = []
    if primary_pkg:
        active_pkgs.append(primary_pkg)
    active_pkgs.extend(list(secondary_pkgs or []))

    defs = eng.branching["packages"]["definitions"]
    must_sets = []
    for pkg in active_pkgs:
        d = defs.get(pkg)
        if not d:
            continue
        ms = _package_must_show_scene_ids(d, state["usedSceneIds"], turn)
        if ms:
            must_sets.append(set(ms))

    if must_sets:
        allowed = set().union(*must_sets)
        restricted = [s for s in filtered if int(s["id"]) in allowed]
        if restricted:
            filtered = restricted

    # bucket diversity: on turns 3–4, if buckets < 3, prefer scenes that add a NEW bucket.
    # IMPORTANT:
    # - Do NOT restrict to governance-only (old rail).
    # - If the "new bucket only" pool is tiny (e.g. after 6→4 only scene 40 passes min_turn),
    #   applying it collapses filtered to a single scene → everyone gets the same 3rd case.
    #   In that case keep the wider pool and rely on score bonuses + early hash pick.
    diversity_need_new_bucket = False
    if turn in (3, 4):
        used_buckets = [_scene_bucket(eng, us) for us in state["usedSceneIds"]]
        used_set = set(used_buckets)
        if len(used_set) < 3:
            diversity_need_new_bucket = True
            new_bucket_candidates = []
            for s in filtered:
                b = _scene_bucket(eng, int(s["id"]))
                if b in used_set:
                    continue
                new_bucket_candidates.append(s)
            if new_bucket_candidates and len(new_bucket_candidates) >= 4:
                filtered = new_bucket_candidates

    # score remaining
    bon = eng.routing["bonuses_and_penalties"]
    used_scene_ids = state["usedSceneIds"]
    used_buckets_all = [_scene_bucket(eng, us) for us in used_scene_ids]
    last_buckets = used_buckets_all[-2:]
    used_buckets_set = set(used_buckets_all)

    scored = []
    for s in filtered:
        sid = int(s["id"])
        score = _computeDiagnosticGain(eng, state, sid, turn)

        # anchor bonus
        for anchor in eng.branching["anchors"]:
            if sid not in anchor["scene_ids"]:
                continue
            if any(us in anchor["scene_ids"] for us in used_scene_ids):
                continue
            if turn > int(anchor["deadline"]):
                score += float(bon["anchor_overdue_bonus"])
            else:
                score += float(bon["anchor_pre_deadline_bonus"])

        # package bonus
        s_pkgs = eng.scene_packages.get(sid, [])
        if primary_pkg and primary_pkg in s_pkgs:
            score += float(bon["primary_package_bonus"])
        if secondary_pkgs and any(p in s_pkgs for p in secondary_pkgs):
            score += float(bon["secondary_package_bonus"])

        # bucket diversity bonuses
        bucket = _scene_bucket(eng, sid)
        if turn <= 4 and bucket not in used_buckets_set:
            score += float(bon["new_bucket_bonus_early"])
        if bucket not in last_buckets:
            score += float(bon["non_recent_bucket_bonus"])

        # research edge soft cap
        if bucket == "research_edge" and turn in bon["research_edge_soft_cap_turns"]:
            count_research = sum(1 for us in used_scene_ids if _scene_bucket(eng, us) == "research_edge")
            if count_research >= int(bon["research_edge_soft_cap"]):
                score -= float(bon["research_edge_penalty"])

        # cooldown penalties (uses routing.cooldown_groups)
        for grp in bon.get("cooldown_groups", {}).values():
            grp_ids = set(grp["scene_ids"])
            if sid not in grp_ids:
                continue
            lookback = int(grp["lookback"])
            recent = used_scene_ids[-lookback:] if lookback > 0 else []
            if any(x in grp_ids for x in recent):
                score -= float(grp["penalty"])

        # Soft preference for governance when we need a 3rd bucket (replaces old hard filter).
        if diversity_need_new_bucket and "governance" in (s_pkgs or []):
            score += 0.35

        # Turns 2–6: without this, identical early diagnostic bases → same bucket leaders → same route.
        if 2 <= turn <= 6:
            score += _route_diversity_perturbation(state, sid, turn)

        scored.append((sid, score))

    if not scored:
        # shouldn't happen
        return int(filtered[0]["id"])

    scored.sort(key=lambda x: x[1], reverse=True)
    max_score = scored[0][1]

    early_turns = eng.routing["early_seeded_tiebreak"]["turns"]
    rng = _mulberry32(int(state["rngState"]))

    if turn in early_turns:
        # Anti-rail: the JSON "per-bucket leader + weighted rng" collapses to the same scene ids
        # (e.g. always incident_stress → 2, then research_edge → 4) for many players.
        # Pick uniformly from a pool that ALWAYS mixes top-K by score with a score band — otherwise
        # a single runaway leader (often id 40) is alone in the band and wins 100%.
        near_band = 4.5
        by_score = sorted(scored, key=lambda x: (-x[1], x[0]))
        top_k = min(18, len(scored))
        top_ids = {x[0] for x in by_score[:top_k]}
        band_ids = {sid for sid, sc in scored if sc >= max_score - near_band}
        shortlist = sorted(top_ids | band_ids)
        if len(shortlist) < 10:
            shortlist = sorted({x[0] for x in by_score[: min(22, len(scored))]})
        uid = str(state.get("userId", ""))
        opts = ",".join(state.get("answeredOptions") or [])
        # Do not mix shortlist into the hash: hash % len(shortlist) becomes heavily biased toward
        # certain scene ids when the list contents change (e.g. id 40 dominated ~50% of picks).
        raw = hashlib.sha256(
            f"{int(state.get('sessionSeed', 0))}:{uid}:{turn}:{opts}".encode()
        ).digest()
        idx_pick = int.from_bytes(raw[:8], "big") % len(shortlist)
        chosen = shortlist[idx_pick]
    else:
        band = float(eng.routing["late_seeded_tiebreak"]["near_top_band"])
        near = [x for x in scored if (max_score - x[1]) <= band]
        if not near:
            near = [x for x in scored if x[1] == max_score]
        chosen = near[int(rng() * len(near))][0]

    state["rngState"] = (int(state["rngState"]) + 1) & 0xFFFFFFFF
    return int(chosen)


def _should_finish(eng: Engine, state: EngineState) -> bool:
    turn = int(state["turn"])
    if turn < 12:
        return False
    if turn >= eng.max_turns:
        return True
    if 12 <= turn <= 15:
        thr = eng.confidence_thresholds.get(str(turn))
        if thr is None:
            return False
        return float(state["confidence"]) >= float(thr)
    return False


def _pick_final_scene_id(eng: Engine, state: EngineState) -> int:
    # only call when finishing already
    turn = int(state["turn"])
    scene33, scene34 = eng.game_rules["final_scene_ids"]

    base_turn = min(max(turn, 12), 15)
    base_thr = float(eng.confidence_thresholds.get(str(base_turn), 0.0))
    plus = float(eng.game_rules["final_scene_rule"]["scene34_if"]["confidence_gte_threshold_plus"])
    stable_need = int(eng.game_rules["final_scene_rule"]["scene34_if"]["stable_top1_count_at_least"])

    need34 = float(state["confidence"]) >= (base_thr + plus) and int(state["stableTop1Count"]) >= stable_need
    return int(scene34 if need34 else scene33)


def processAnswer(
    state: EngineState,
    optionKey: str,
    *,
    forced_next_scene_id: Optional[int] = None,
) -> EngineState:
    eng = load_engine()
    if state.get("finished"):
        return state

    s = json.loads(json.dumps(state, ensure_ascii=False))
    sceneId = int(s["currentSceneId"])
    scene = eng.scenes_by_id[sceneId]
    weights = scene["weights"].get(optionKey, {})
    prev_top1 = s.get("top1")

    # apply weights to scores
    for t in eng.trait_codes:
        s["traitScores"][t] = float(s["traitScores"][t]) + float(weights.get(t, 0.0))

    # apply cap contrib for shown scene
    capc = eng.scene_cap_contrib[sceneId]
    for t in eng.trait_codes:
        s["traitCaps"][t] = float(s["traitCaps"][t]) + float(capc.get(t, 0.0))

    # recompute classifier profile
    _recompute_profile(s)
    if s.get("top1") == prev_top1:
        s["stableTop1Count"] = int(s.get("stableTop1Count", 0)) + 1
    else:
        s["stableTop1Count"] = 1 if s.get("top1") is not None else 0

    s.setdefault("answeredOptions", []).append(str(optionKey).strip().upper())

    # advance turn
    s["usedSceneIds"].append(sceneId)
    s["turn"] = int(s["turn"]) + 1

    if _should_finish(eng, s):
        s["currentSceneId"] = _pick_final_scene_id(eng, s)
        s["finalSceneId"] = int(s["currentSceneId"])
        s["finished"] = True
        return s

    if forced_next_scene_id is not None:
        s["currentSceneId"] = int(forced_next_scene_id)
    else:
        next_id = _pick_next_scene_id(eng, s)
        s["currentSceneId"] = next_id
    return s


def exportDebugSnapshot(state: EngineState) -> dict:
    eng = load_engine()
    return {
        "turn": state["turn"],
        "currentSceneId": state["currentSceneId"],
        "usedSceneIds": list(state["usedSceneIds"]),
        "traitScores": dict(state["traitScores"]),
        "traitCaps": dict(state["traitCaps"]),
        "traitIdx": dict(state["traitIdx"]),
        "idx": dict(state["traitIdx"]),
        "sims": list(state.get("sims", [])),
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidence": state.get("confidence"),
        "stableTop1Count": state.get("stableTop1Count", 0),
        "route": {
            "phase": next((p for p in eng.branching["phases"] if p["turn_from"] <= state["turn"] <= p["turn_to"]), None),
            "active_packages": None,
        },
        "final": {
            "finalSceneId": state.get("finalSceneId"),
            "finished": state.get("finished"),
        },
    }

