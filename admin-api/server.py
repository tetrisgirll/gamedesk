#!/usr/bin/env python3
import json
import os
import re
import sqlite3
import time
import hashlib
import secrets
import sys
from typing import Any, Dict, List, Optional
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, unquote

import openpyxl

# Ensure repo root is on PYTHONPATH so we can import propdesk_engine_runtime.
_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)


DB_PATH = os.environ.get("DESK_ADMIN_DB", "/root/Desk/admin-data.sqlite")
# Один Excel: Short_Master (тексты в UI) + Scoring_Weights (синк из JSON). Канон — корень репо.
SHORT_MASTER_XLSX = (
    os.environ.get("DESK_SCENES_XLSX")
    or os.environ.get("DESK_SHORT_MASTER_XLSX")
    or os.path.join(_ROOT_DIR, "scenes_engine_v4_simple.xlsx")
)
SHORT_MASTER_SHEET = os.environ.get("DESK_SHORT_MASTER_SHEET", "Short_Master")
PROP_ENGINE_FINAL_JSON = os.environ.get("DESK_ENGINE_FINAL_JSON", "/root/Desk/propdesk_engine_final.json")

# Single source of truth: admin-api and propdesk_engine_runtime must use the same JSON.
# Systemd sets DESK_ENGINE_FINAL_JSON; sync before any import of propdesk_engine_runtime.
if os.environ.get("DESK_ENGINE_FINAL_JSON"):
    os.environ["PROPDESK_ENGINE_JSON"] = os.environ["DESK_ENGINE_FINAL_JSON"]

_SHORT_BY_TITLE: Dict[str, Dict[str, Any]] = {}
_SHORT_BY_SCENE_ID: Dict[int, Dict[str, Any]] = {}
_FINAL_LOADED = False
_FINAL_SCENES_BY_ID: Dict[int, Dict[str, Any]] = {}
_FINAL_SCENES: list[Dict[str, Any]] = []
_ARCH_HR_BY_CODE: Dict[str, Dict[str, Any]] = {}

_DESK_BUILD_INFO: Optional[Dict[str, Any]] = None


def _desk_build_info() -> Dict[str, Any]:
    """Cached once per process — reflects files loaded at startup (restart to pick up changes)."""
    global _DESK_BUILD_INFO
    if _DESK_BUILD_INFO is not None:
        return _DESK_BUILD_INFO
    from propdesk_engine_runtime import engine_runtime_fingerprint

    fp = engine_runtime_fingerprint()
    if not fp.get("runtimeSha256") or not fp.get("engineJsonSha256"):
        raise RuntimeError(
            "desk-admin: cannot hash engine files (missing propdesk_engine_runtime.py or JSON?)"
        )
    _DESK_BUILD_INFO = {
        "api": "desk-admin",
        "apiVersion": "0.3",
        **fp,
    }
    return _DESK_BUILD_INFO


def _norm_text(s: Any) -> str:
    if s is None:
        return ""
    return " ".join(str(s).replace("\u00a0", " ").split()).strip()


def _load_short_master() -> None:
    global _SHORT_BY_TITLE
    if _SHORT_BY_TITLE:
        return
    wb = openpyxl.load_workbook(SHORT_MASTER_XLSX, read_only=True, data_only=True)
    if SHORT_MASTER_SHEET not in wb.sheetnames:
        return
    ws = wb[SHORT_MASTER_SHEET]
    # Expected columns:
    # 1: №, 2: Название (short.title), 3: Краткое описание,
    # 4..7: Ответ A/B/C/D
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row:
            continue
        sid = row[0]
        title = row[1]
        desc = row[2]
        if sid is None or title is None:
            continue
        try:
            sid_int = int(sid)
        except Exception:
            continue
        opts = {"A": row[3], "B": row[4], "C": row[5], "D": row[6]}
        _SHORT_BY_TITLE[_norm_text(title)] = {
            "sceneId": sid_int,
            "title": str(title),
            "description": str(desc) if desc is not None else "",
            "options": {k: (str(v) if v is not None else "") for k, v in opts.items()},
        }
        _SHORT_BY_SCENE_ID[sid_int] = _SHORT_BY_TITLE[_norm_text(title)]


def _load_archetypes_hr() -> None:
    global _ARCH_HR_BY_CODE
    if _ARCH_HR_BY_CODE:
        return
    wb = openpyxl.load_workbook(SHORT_MASTER_XLSX, read_only=True, data_only=True)
    sheet_name = "Archetypes HR"
    if sheet_name not in wb.sheetnames:
        return
    ws = wb[sheet_name]

    # Data table starts from row where headers are:
    # № | Группа | Кодовое имя | Архетип | Почему... | Как использовать эффективно
    # In current file this is row 12, data starts row 13.
    for row in ws.iter_rows(min_row=13, values_only=True):
        if not row:
            continue
        group = row[1]
        code = row[2]
        archetype_name = row[3]
        why = row[4]
        use_effectively = row[5]
        if not code:
            continue
        code_s = str(code).strip().upper()
        _ARCH_HR_BY_CODE[code_s] = {
            "group": str(group).strip() if group is not None else None,
            "archetypeName": str(archetype_name).strip() if archetype_name is not None else None,
            "why": str(why).strip() if why is not None else None,
            "useEffectively": str(use_effectively).strip() if use_effectively is not None else None,
        }


def _load_final_engine() -> None:
    global _FINAL_LOADED, _FINAL_SCENES_BY_ID, _FINAL_SCENES
    if _FINAL_LOADED:
        return
    _FINAL_LOADED = True
    try:
        with open(PROP_ENGINE_FINAL_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return

    scenes = data.get("scenes") or []
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        sid = sc.get("id")
        if sid is None:
            continue
        try:
            sid_int = int(sid)
        except Exception:
            continue
        _FINAL_SCENES_BY_ID[sid_int] = sc
        _FINAL_SCENES.append(sc)


def _match_final_scene_option(n_opt: str, option_key: str | None) -> Dict[str, Any]:
    """
    Match payload optionText to propdesk_engine_final.json scenes/options.
    Returns: {sceneId, sceneTitle, optionKey} or {}.
    """
    if not _FINAL_SCENES:
        return {}

    option_key_list = [option_key] if option_key in {"A", "B", "C", "D"} else ["A", "B", "C", "D"]
    best_strength = 0
    best_matches: list[tuple[int, str, str]] = []  # (sceneId, sceneTitle, matchedKey)

    for sc in _FINAL_SCENES:
        sid = sc.get("id")
        title = sc.get("title") or ""
        opts = sc.get("options") or {}
        for k in option_key_list:
            v = opts.get(k)
            if not v:
                continue
            n_v = _norm_text(v)
            if not n_v:
                continue
            strength = 0
            if n_v == n_opt:
                strength = 2
            elif n_v and (n_v in n_opt or n_opt in n_v):
                longer = max(len(n_v), len(n_opt))
                shorter = min(len(n_v), len(n_opt))
                if longer > 0 and (shorter / longer) >= 0.75:
                    strength = 1

            if strength <= 0:
                continue
            if strength > best_strength:
                best_strength = strength
                best_matches = [(int(sid), str(title), k)]
            elif strength == best_strength:
                best_matches.append((int(sid), str(title), k))

    if not best_matches:
        return {}
    # Require uniqueness.
    uniq = {(a, b, c) for a, b, c in best_matches}
    if len(uniq) != 1:
        return {}
    sceneId, sceneTitle, matchedKey = next(iter(uniq))
    return {"sceneId": sceneId, "sceneTitle": sceneTitle, "optionKey": matchedKey}


def _resolve_click_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve payload into HR fields using Short_Master (description + A/B/C/D short option texts).

    We identify scene+selected option by matching the raw UI option text against propdesk_engine_final.json,
    and then we take HR-friendly text from Short_Master.
    """
    _load_short_master()
    _load_final_engine()

    option_text = payload.get("optionText")
    if option_text is None:
        return {}
    n_opt = _norm_text(option_text)
    if not n_opt:
        return {}

    option_key = payload.get("optionKey")
    if isinstance(option_key, str):
        option_key = option_key.strip().upper()
    else:
        option_key = None
    if option_key not in {"A", "B", "C", "D"}:
        option_key = None

    matched = _match_final_scene_option(n_opt, option_key)
    if not matched:
        return {}

    scene_id = matched.get("sceneId")
    matched_key = matched.get("optionKey")
    if scene_id is None or matched_key is None:
        return {}

    short = _SHORT_BY_SCENE_ID.get(int(scene_id))
    if not short:
        return {}

    return {
        "sceneId": short["sceneId"],
        "sceneTitle": short["title"],
        "sceneDescription": short["description"],
        "optionKey": matched_key,
        "optionTextShort": short["options"].get(matched_key, ""),
    }


def _compute_final_for_player(conn: sqlite3.Connection, pid: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compute final archetype and trait idx from player's click sequence.
    This uses engine scoring only (propdesk_engine_runtime) and does not call backend seed/routing.
    """
    # Lazy import to keep startup light.
    from propdesk_engine_runtime import initSession, processAnswer, load_engine

    clicks = []
    for it in items:
        if not it or it.get("type") != "click":
            continue
        payload = it.get("payload") or {}
        resolved = payload.get("resolved") or {}
        option_key = resolved.get("optionKey") or payload.get("optionKey")
        move = payload.get("move")
        ts = it.get("ts") or 0
        if option_key is None:
            continue
        if isinstance(option_key, str):
            ok = option_key.strip().upper()
        else:
            ok = None
        if ok not in {"A", "B", "C", "D"}:
            continue
        logged_scene_id = resolved.get("sceneId") or payload.get("sceneId")
        try:
            logged_scene_id = int(logged_scene_id) if logged_scene_id is not None else None
        except Exception:
            logged_scene_id = None
        clicks.append((int(move) if move is not None else 10**9, int(ts), ok, logged_scene_id))

    if not clicks:
        return {}

    # Order by move (preferred), then by timestamp.
    clicks.sort(key=lambda x: (x[0], x[1]))

    state = initSession(pid, _session_seed_for_player(conn, pid))

    route_trace = []
    for _, __, ok, logged_scene_id in clicks:
        # IMPORTANT: route is selected only by engine logic.
        # We never override currentSceneId from client logs.
        scene_before = int(state["currentSceneId"])
        state = processAnswer(state, ok)
        route_trace.append(
            {
                "sceneId": scene_before,
                "loggedSceneId": logged_scene_id,
                "optionKey": ok,
                "top1": state.get("top1"),
                "top2": state.get("top2"),
                "confidence": state.get("confidence", 0.0),
            }
        )
        if state.get("finished"):
            break

    eng = load_engine()
    top1 = state.get("top1")
    arch = eng.archetype_by_code.get(top1) if top1 else None
    trait_idx, trait_percent = _normalize_trait_idx_pct(state)

    trait_axes: List[Dict[str, Any]] = []
    for code in eng.trait_codes:
        tdef = next((t for t in eng.traits if t.get("code") == code), None)
        trait_axes.append(
            {
                "code": code,
                "label": (tdef or {}).get("public_name") or code,
                "essence": (tdef or {}).get("essence") or "",
            }
        )

    _load_archetypes_hr()

    hr = _ARCH_HR_BY_CODE.get(str(top1 or "").upper(), {})

    group = hr.get("group")
    group_color = None
    if group == "Lead":
        group_color = "green"
    elif group == "Risk":
        group_color = "orange"
    elif group == "Solo":
        group_color = "red"

    return {
        "top1": top1,
        "confidence": state.get("confidence", 0.0),
        "finalSceneId": state.get("finalSceneId"),
        "finished": bool(state.get("finished")),
        "archetype": {
            "code": arch.get("code") if arch else None,
            "publicName": arch.get("public_name") if arch else None,
            "group": arch.get("group") if arch else None,
            "portrait": arch.get("portrait") if arch else None,
            "superpower": arch.get("superpower") if arch else None,
            "weakness": arch.get("weakness") if arch else None,
            "recommendations": arch.get("recommendations") if arch else None,
        } if arch else {},
        "hr": {
            "group": group,
            "groupColor": group_color,
            "why": hr.get("why"),
            "useEffectively": hr.get("useEffectively"),
        },
        "traitIdx": trait_idx,
        "traitPercent": trait_percent,
        "traitAxes": trait_axes,
        "routeTrace": route_trace,
    }


def _seed_for_player(pid: str) -> int:
    seed_hex = hashlib.sha256(pid.encode("utf-8")).hexdigest()[:8]
    return int(seed_hex, 16) if seed_hex else 12345


def _session_seed_for_player(conn: sqlite3.Connection, pid: str) -> int:
    """
    Session RNG seed for routing diversity.
    - New player (no events yet): random 32-bit seed, stored in players.route_seed.
    - Same player id would otherwise always get SHA256(pid)[:8] → same early scenes forever.
    - Legacy: events exist but route_seed is NULL → keep hash(pid) so replay matches old sessions.
    - Once route_seed is set, replay and answers use that seed.
    """
    row = conn.execute("SELECT route_seed FROM players WHERE player_id = ?", (pid,)).fetchone()
    if row and row[0] is not None:
        return int(row[0]) & 0xFFFFFFFF
    n_ev = conn.execute("SELECT COUNT(1) FROM events WHERE player_id = ?", (pid,)).fetchone()
    n = int(n_ev[0] or 0) if n_ev else 0
    if n > 0:
        return _seed_for_player(pid)
    seed = secrets.randbelow(2**32)
    conn.execute("UPDATE players SET route_seed = ? WHERE player_id = ?", (seed, pid))
    conn.commit()
    return seed & 0xFFFFFFFF


def _api_player_id_from_path(path: str) -> str:
    if not path.startswith("/api/player/"):
        return ""
    rest = path[len("/api/player/") :].split("?")[0].split("#")[0]
    return unquote(rest).strip()


def _ordered_clicks_from_items(items: List[Dict[str, Any]]) -> List[tuple]:
    """Same ordering as _compute_final_for_player."""
    clicks: List[tuple] = []
    for it in items:
        if not it or it.get("type") != "click":
            continue
        payload = it.get("payload") or {}
        resolved = payload.get("resolved") or {}
        option_key = resolved.get("optionKey") or payload.get("optionKey")
        move = payload.get("move")
        ts = it.get("ts") or 0
        if option_key is None:
            continue
        if isinstance(option_key, str):
            ok = option_key.strip().upper()
        else:
            ok = None
        if ok not in {"A", "B", "C", "D"}:
            continue
        logged_scene_id = resolved.get("sceneId") or payload.get("sceneId")
        try:
            logged_scene_id = int(logged_scene_id) if logged_scene_id is not None else None
        except Exception:
            logged_scene_id = None
        try:
            mv_i = int(move) if move is not None else 10**9
        except Exception:
            mv_i = 10**9
        clicks.append((mv_i, int(ts), ok, logged_scene_id, payload))
    clicks.sort(key=lambda x: (x[0], x[1]))
    return clicks


def _last_seen_ms(conn: sqlite3.Connection, pid: str) -> int:
    ms = 0
    row = conn.execute("SELECT updated_at FROM game_saves WHERE user_id = ?", (pid,)).fetchone()
    if row and row[0]:
        ms = max(ms, int(row[0]) * 1000)
    row = conn.execute("SELECT last_seen FROM players WHERE player_id = ?", (pid,)).fetchone()
    if row and row[0]:
        ms = max(ms, int(row[0]) * 1000)
    row = conn.execute("SELECT MAX(ts) FROM events WHERE player_id = ?", (pid,)).fetchone()
    if row and row[0]:
        ms = max(ms, int(row[0]) * 1000)
    return ms or int(time.time() * 1000)


def _synthetic_saved_state(conn: sqlite3.Connection, pid: str) -> Dict[str, Any]:
    """HR React admin payload from SQLite events (client schemaVersion=1)."""
    items = _load_items_for_player(conn, pid)
    clicks = _ordered_clicks_from_items(items)
    history: List[Dict[str, Any]] = []
    comments: List[str] = []
    for _, __, ok, logged_scene_id, payload in clicks:
        if logged_scene_id is None:
            continue
        history.append({"sceneId": int(logged_scene_id), "option": ok})
        comments.append(str(payload.get("comment") or "").strip())

    state, move_count = _replay_state_from_items(conn, pid, items)
    final_data = _compute_final_for_player(conn, pid, items) if items else {}

    arch = final_data.get("archetype") or {}
    finished = bool(final_data.get("finished"))
    fr = None
    if arch.get("code"):
        fr = {
            "archetype": {
                "code": arch.get("code"),
                "name": arch.get("publicName"),
            },
            "zone": arch.get("group"),
            "stepsCompleted": len(history),
            "top3": [],
        }

    visited = [h["sceneId"] for h in history]
    turn = len(history) if history else int(move_count or 0)
    return {
        "schemaVersion": 1,
        "savedAt": _last_seen_ms(conn, pid),
        "navState": {
            "currentSceneId": state.get("currentSceneId"),
            "visitedScenes": visited,
            "history": history,
            "turn": turn,
        },
        "traitState": {"idx": final_data.get("traitIdx") or {}},
        "gameOver": finished,
        "finalResult": fr,
        "engineState": {},
        "comments": comments,
    }


def _list_api_players(conn: sqlite3.Connection) -> List[str]:
    scores: Dict[str, int] = {}
    for uid, ts in conn.execute("SELECT user_id, updated_at FROM game_saves").fetchall():
        s = str(uid)
        scores[s] = max(scores.get(s, 0), int(ts or 0) * 1000)
    for pid, ts in conn.execute("SELECT player_id, last_seen FROM players").fetchall():
        s = str(pid)
        scores[s] = max(scores.get(s, 0), int(ts or 0) * 1000)
    return [k for k, _ in sorted(scores.items(), key=lambda kv: -kv[1])]


def _delete_player_everywhere(conn: sqlite3.Connection, pid: str) -> None:
    conn.execute("DELETE FROM events WHERE player_id = ?", (pid,))
    conn.execute("DELETE FROM players WHERE player_id = ?", (pid,))
    conn.execute("DELETE FROM game_saves WHERE user_id = ?", (pid,))
    conn.commit()


def _load_items_for_player(conn: sqlite3.Connection, pid: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, ts, event_type, payload FROM events WHERE player_id = ? ORDER BY ts ASC, id ASC",
        (pid,),
    ).fetchall()
    items: List[Dict[str, Any]] = []
    for rid, ts, et, payload in rows:
        try:
            p = json.loads(payload)
        except Exception:
            p = {"raw": payload}
        items.append({"id": rid, "ts": ts, "type": et, "payload": p})
    return items


def _replay_state_from_items(conn: sqlite3.Connection, pid: str, items: List[Dict[str, Any]]) -> tuple[Dict[str, Any], int]:
    from propdesk_engine_runtime import initSession, processAnswer

    clicks: List[tuple[int, int, str]] = []
    for it in items:
        if (it or {}).get("type") != "click":
            continue
        p = (it or {}).get("payload") or {}
        resolved = p.get("resolved") or {}
        ok = (resolved.get("optionKey") or p.get("optionKey") or "")
        if isinstance(ok, str):
            ok = ok.strip().upper()
        else:
            ok = ""
        if ok not in {"A", "B", "C", "D"}:
            continue
        mv = p.get("move")
        ts = int(it.get("ts") or 0)
        try:
            mv_i = int(mv) if mv is not None else 10**9
        except Exception:
            mv_i = 10**9
        clicks.append((mv_i, ts, ok))

    clicks.sort(key=lambda x: (x[0], x[1]))
    state = initSession(pid, _session_seed_for_player(conn, pid))
    played = 0
    for _, __, ok in clicks:
        state = processAnswer(state, ok)
        played += 1
        if state.get("finished"):
            break
    return state, played


def _normalize_trait_idx_pct(state: Dict[str, Any]) -> tuple[Dict[str, float], Dict[str, int]]:
    """Всегда 12 черт по classifier.traits_order; иначе фронт и отчёт расходятся."""
    from propdesk_engine_runtime import load_engine

    eng = load_engine()
    raw = state.get("traitIdx") or {}
    full_idx: Dict[str, float] = {}
    for t in eng.trait_codes:
        try:
            full_idx[t] = float(raw.get(t, 0.0))
        except (TypeError, ValueError):
            full_idx[t] = 0.0
    trait_pct: Dict[str, int] = {}
    for t, fv in full_idx.items():
        trait_pct[t] = int(round(((fv + 1.0) / 2.0) * 100.0))
    return full_idx, trait_pct


def _build_game_payload(pid: str, state: Dict[str, Any], move_count: int) -> Dict[str, Any]:
    from propdesk_display_confidence import raw_to_display_code_and_ru
    from propdesk_engine_runtime import getCurrentScene, load_engine

    eng = load_engine()
    raw_conf = float(state.get("confidence") or 0.0)
    ccode, cru = raw_to_display_code_and_ru(raw_conf)
    out: Dict[str, Any] = {
        "id": pid,
        "move": move_count,
        "finished": bool(state.get("finished")),
        "turn": int(state.get("turn") or 1),
        "top1": state.get("top1"),
        "top2": state.get("top2"),
        "confidenceLevel": ccode,
        "confidenceLevelRu": cru,
    }
    bi = _desk_build_info()
    out["engine"] = {
        "apiVersion": bi.get("apiVersion"),
        "runtimeSha256": bi.get("runtimeSha256"),
        "engineJsonSha256": bi.get("engineJsonSha256"),
        "earlyRouteJitter": bi.get("earlyRouteJitter"),
    }
    if state.get("finished"):
        top1 = state.get("top1")
        arch = eng.archetype_by_code.get(top1) if top1 else None
        trait_idx, trait_percent = _normalize_trait_idx_pct(state)
        targets = (arch.get("targets") or {}) if arch else {}
        trait_axes: List[Dict[str, Any]] = []
        for code in eng.trait_codes:
            tdef = next((t for t in eng.traits if t.get("code") == code), None)
            trait_axes.append(
                {
                    "code": code,
                    "label": (tdef or {}).get("public_name") or code,
                    "essence": (tdef or {}).get("essence") or "",
                }
            )
        out["final"] = {
            "finalSceneId": state.get("finalSceneId"),
            "archetype": {
                "code": arch.get("code") if arch else None,
                "publicName": arch.get("public_name") if arch else None,
                "group": arch.get("group") if arch else None,
                "portrait": arch.get("portrait") if arch else None,
                "superpower": arch.get("superpower") if arch else None,
                "weakness": arch.get("weakness") if arch else None,
                "recommendations": arch.get("recommendations") if arch else None,
            },
            "traitIdx": trait_idx,
            "traitPercent": trait_percent,
            "traitAxes": trait_axes,
            "archetypeTargets": {k: float(v) for k, v in targets.items()},
        }
    else:
        out["scene"] = getCurrentScene(state)
    return out


def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS players (
            player_id TEXT PRIMARY KEY,
            created_at INTEGER NOT NULL,
            last_seen INTEGER NOT NULL
        );
        """
    )
    try:
        conn.execute("ALTER TABLE players ADD COLUMN route_seed INTEGER")
        conn.commit()
    except sqlite3.OperationalError:
        pass
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            ts INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            FOREIGN KEY(player_id) REFERENCES players(player_id)
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS events_player_ts ON events(player_id, ts);")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS game_saves (
            user_id TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            updated_at INTEGER NOT NULL
        );
        """
    )
    return conn


def _now() -> int:
    return int(time.time())


def _json_bytes(handler: BaseHTTPRequestHandler, status: int, data: bytes, content_type: str = "application/json; charset=utf-8"):
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _json(handler: BaseHTTPRequestHandler, status: int, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _read_json(handler: BaseHTTPRequestHandler):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        length = 0
    raw = handler.rfile.read(length) if length > 0 else b""
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "desk-admin/0.3"

    def log_message(self, fmt, *args):
        # keep logs quiet
        return

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health":
            try:
                bi = _desk_build_info()
                return _json(
                    self,
                    200,
                    {
                        "ok": True,
                        "apiVersion": bi.get("apiVersion"),
                        "runtimeSha256": bi.get("runtimeSha256"),
                        "engineJsonSha256": bi.get("engineJsonSha256"),
                        "earlyRouteJitter": bi.get("earlyRouteJitter"),
                    },
                )
            except Exception as e:
                return _json(self, 503, {"ok": False, "error": str(e)})

        if u.path == "/api/version":
            try:
                return _json(self, 200, _desk_build_info())
            except Exception as e:
                return _json(self, 500, {"error": str(e)})

        if u.path == "/api/admin/short-master":
            _load_short_master()
            # Keep payload small: map by normalized title
            return _json(self, 200, {"byTitle": _SHORT_BY_TITLE})

        if u.path == "/api/admin/ids":
            conn = _db()
            try:
                rows = conn.execute(
                    "WITH all_ids AS ("
                    "  SELECT player_id AS id FROM players "
                    "  UNION "
                    "  SELECT player_id AS id FROM events "
                    "  UNION "
                    "  SELECT user_id AS id FROM game_saves"
                    "), "
                    "agg AS ("
                    "  SELECT "
                    "    a.id AS id, "
                    "    COALESCE(p.created_at, MIN(e.ts), gs.updated_at, 0) AS created_at, "
                    "    MAX(COALESCE(p.last_seen, 0), COALESCE(gs.updated_at, 0), COALESCE(MAX(e.ts), 0)) AS last_seen, "
                    "    COUNT(e.id) AS event_count "
                    "  FROM all_ids a "
                    "  LEFT JOIN players p ON p.player_id = a.id "
                    "  LEFT JOIN game_saves gs ON gs.user_id = a.id "
                    "  LEFT JOIN events e ON e.player_id = a.id "
                    "  GROUP BY a.id "
                    ") "
                    "SELECT id, created_at, last_seen, event_count "
                    "FROM agg ORDER BY last_seen DESC, id ASC"
                ).fetchall()
                return _json(
                    self,
                    200,
                    {
                        "items": [
                            {
                                "id": r[0],
                                "createdAt": r[1],
                                "lastSeen": r[2],
                                "eventCount": r[3],
                            }
                            for r in rows
                        ]
                    },
                )
            finally:
                conn.close()

        if u.path == "/api/admin/logs":
            q = parse_qs(u.query or "")
            pid = (q.get("id") or [""])[0].strip()
            if not pid:
                return _json(self, 400, {"error": "missing id"})
            conn = _db()
            try:
                rows = conn.execute(
                    "SELECT ts, event_type, payload FROM events WHERE player_id = ? ORDER BY ts ASC, id ASC",
                    (pid,),
                ).fetchall()
                items = []
                for ts, et, payload in rows:
                    try:
                        p = json.loads(payload)
                    except Exception:
                        p = {"raw": payload}
                    items.append({"ts": ts, "type": et, "payload": p})

                final = _compute_final_for_player(conn, pid, items)
                return _json(self, 200, {"id": pid, "items": items, "final": final})
            finally:
                conn.close()

        if u.path == "/api/admin/game/init":
            q = parse_qs(u.query or "")
            pid = (q.get("id") or [""])[0].strip()
            if not pid:
                return _json(self, 400, {"error": "missing id"})
            conn = _db()
            try:
                now = _now()
                conn.execute(
                    "INSERT INTO players(player_id, created_at, last_seen) VALUES(?, ?, ?) "
                    "ON CONFLICT(player_id) DO UPDATE SET last_seen = excluded.last_seen",
                    (pid, now, now),
                )
                conn.commit()
                items = _load_items_for_player(conn, pid)
                state, move_count = _replay_state_from_items(conn, pid, items)
                return _json(self, 200, _build_game_payload(pid, state, move_count))
            finally:
                conn.close()

        if u.path == "/api/players":
            conn = _db()
            try:
                ids = _list_api_players(conn)
                raw = json.dumps(ids, ensure_ascii=False).encode("utf-8")
                return _json_bytes(self, 200, raw)
            finally:
                conn.close()

        api_pid = _api_player_id_from_path(u.path)
        if api_pid:
            conn = _db()
            try:
                row = conn.execute(
                    "SELECT payload FROM game_saves WHERE user_id = ?", (api_pid,)
                ).fetchone()
                if row and row[0]:
                    try:
                        blob = json.loads(row[0])
                    except Exception:
                        blob = None
                    if isinstance(blob, dict):
                        return _json(self, 200, blob)
                exists = conn.execute(
                    "SELECT 1 FROM players WHERE player_id = ?", (api_pid,)
                ).fetchone()
                if not exists:
                    return _json(self, 404, {"error": "not found"})
                return _json(self, 200, _synthetic_saved_state(conn, api_pid))
            finally:
                conn.close()

        return _json(self, 404, {"error": "not found"})

    def do_DELETE(self):
        u = urlparse(self.path)
        api_pid = _api_player_id_from_path(u.path)
        if not api_pid:
            return _json(self, 404, {"error": "not found"})
        conn = _db()
        try:
            _delete_player_everywhere(conn, api_pid)
            return _json(self, 200, {"ok": True, "id": api_pid})
        finally:
            conn.close()

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/admin/delete":
            body = _read_json(self)
            if not isinstance(body, dict):
                return _json(self, 400, {"error": "invalid json"})
            pid = str(body.get("id") or "").strip()
            if not pid:
                return _json(self, 400, {"error": "missing id"})

            conn = _db()
            try:
                cur_gs = conn.execute("SELECT COUNT(1) FROM game_saves WHERE user_id = ?", (pid,)).fetchone()
                gs_n = int(cur_gs[0] or 0) if cur_gs else 0
                cur_events = conn.execute("DELETE FROM events WHERE player_id = ?", (pid,))
                cur_players = conn.execute("DELETE FROM players WHERE player_id = ?", (pid,))
                conn.execute("DELETE FROM game_saves WHERE user_id = ?", (pid,))
                conn.commit()
                return _json(
                    self,
                    200,
                    {
                        "ok": True,
                        "id": pid,
                        "deletedEvents": int(cur_events.rowcount or 0),
                        "deletedPlayers": int(cur_players.rowcount or 0),
                        "deletedGameSaves": gs_n,
                    },
                )
            finally:
                conn.close()

        if u.path == "/api/save":
            body = _read_json(self)
            if not isinstance(body, dict):
                return _json(self, 400, {"error": "invalid json"})
            user_id = str(body.get("userId") or "").strip()
            st = body.get("state")
            if not user_id or not isinstance(st, dict):
                return _json(self, 400, {"error": "missing userId or state"})
            now = _now()
            conn = _db()
            try:
                payload = json.dumps(st, ensure_ascii=False)
                conn.execute(
                    "INSERT INTO game_saves(user_id, payload, updated_at) VALUES(?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                    (user_id, payload, now),
                )
                conn.execute(
                    "INSERT INTO players(player_id, created_at, last_seen) VALUES(?, ?, ?) "
                    "ON CONFLICT(player_id) DO UPDATE SET last_seen = excluded.last_seen",
                    (user_id, now, now),
                )
                conn.commit()
                return _json(self, 200, {"ok": True})
            finally:
                conn.close()

        if u.path == "/api/admin/game/answer":
            body = _read_json(self)
            if not isinstance(body, dict):
                return _json(self, 400, {"error": "invalid json"})
            pid = str(body.get("id") or "").strip()
            option_key = str(body.get("optionKey") or "").strip().upper()
            comment = body.get("comment")
            if not pid:
                return _json(self, 400, {"error": "missing id"})
            if option_key not in {"A", "B", "C", "D"}:
                return _json(self, 400, {"error": "invalid optionKey"})

            from propdesk_engine_runtime import load_engine, processAnswer
            eng = load_engine()

            conn = _db()
            try:
                now = _now()
                conn.execute(
                    "INSERT INTO players(player_id, created_at, last_seen) VALUES(?, ?, ?) "
                    "ON CONFLICT(player_id) DO UPDATE SET last_seen = excluded.last_seen",
                    (pid, now, now),
                )

                items = _load_items_for_player(conn, pid)
                state, move_count = _replay_state_from_items(conn, pid, items)
                if state.get("finished"):
                    conn.commit()
                    return _json(self, 200, _build_game_payload(pid, state, move_count))

                scene_id = int(state["currentSceneId"])
                scene = eng.scenes_by_id.get(scene_id) or {}
                weights = (scene.get("weights") or {}).get(option_key)
                if weights is None:
                    return _json(self, 400, {"error": "option is not available for current scene"})

                _load_short_master()
                short = _SHORT_BY_SCENE_ID.get(scene_id, {})
                option_text_short = ((short.get("options") or {}).get(option_key) if short else "") or ""
                payload = {
                    "move": move_count + 1,
                    "sceneId": scene_id,
                    "sceneTitle": short.get("title") if short else scene.get("title"),
                    "optionKey": option_key,
                    "optionText": option_text_short,
                    "resolved": {
                        "sceneId": scene_id,
                        "sceneTitle": short.get("title") if short else scene.get("title"),
                        "sceneDescription": (short.get("description") if short else ""),
                        "optionKey": option_key,
                        "optionTextShort": option_text_short,
                    },
                }
                if isinstance(comment, str) and comment.strip():
                    payload["comment"] = comment.strip()[:1000]

                conn.execute(
                    "INSERT INTO events(player_id, ts, event_type, payload) VALUES(?, ?, ?, ?)",
                    (pid, now, "click", json.dumps(payload, ensure_ascii=False)),
                )
                conn.commit()

                # Advance state with authoritative engine.
                state = processAnswer(state, option_key)
                return _json(self, 200, _build_game_payload(pid, state, move_count + 1))
            finally:
                conn.close()

        if u.path != "/api/admin/ingest":
            return _json(self, 404, {"error": "not found"})

        body = _read_json(self)
        if not isinstance(body, dict):
            return _json(self, 400, {"error": "invalid json"})

        pid = str(body.get("id") or "").strip()
        if not pid:
            return _json(self, 400, {"error": "missing id"})

        events = body.get("events")
        if events is None:
            events = []
        if not isinstance(events, list):
            return _json(self, 400, {"error": "events must be list"})

        now = _now()
        conn = _db()
        try:
            conn.execute(
                "INSERT INTO players(player_id, created_at, last_seen) VALUES(?, ?, ?) "
                "ON CONFLICT(player_id) DO UPDATE SET last_seen = excluded.last_seen",
                (pid, now, now),
            )
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                ts = ev.get("ts")
                try:
                    ts = int(ts) if ts is not None else now
                except Exception:
                    ts = now
                et = str(ev.get("type") or "event")[:64]
                payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else None
                if payload is None:
                    payload = {}

                # Resolve click events using Short_Master (scene title + option text,
                # and fallback by unique option text match when title is absent).
                if et == "click":
                    try:
                        option_text_s = str(payload.get("optionText") or "")
                    except Exception:
                        option_text_s = ""
                    payload["optionText"] = _norm_text(
                        re.sub(r"^[\s]*[ABCD]\s*[\)\.\:\-–—,]*\s*", "", option_text_s, flags=re.I)
                    )
                    resolved = _resolve_click_payload(payload)
                    if not resolved:
                        # Do not persist non-scene/misaligned clicks (login/final/noise UI events).
                        continue
                    payload = {**payload, "resolved": resolved}

                payload_s = json.dumps(payload, ensure_ascii=False)
                conn.execute(
                    "INSERT INTO events(player_id, ts, event_type, payload) VALUES(?, ?, ?, ?)",
                    (pid, ts, et, payload_s),
                )
            conn.commit()
        finally:
            conn.close()

        return _json(self, 200, {"ok": True})


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    # Helps during quick restarts (port may be stuck in TIME_WAIT).
    allow_reuse_address = True


def main():
    _desk_build_info()
    host = os.environ.get("DESK_ADMIN_HOST", "127.0.0.1")
    port = int(os.environ.get("DESK_ADMIN_PORT", "9001"))
    httpd = ReusableThreadingHTTPServer((host, port), Handler)
    httpd.serve_forever()


if __name__ == "__main__":
    main()

