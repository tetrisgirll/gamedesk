#!/usr/bin/env python3
"""
Канон: propdesk_engine_final.json → Excel scenes_engine_v4_simple.xlsx.

- Лист **Scoring_Weights**: числа RSK…RES из JSON; строки (SceneID, Option),
  которых нет в книге, **добавляются** (Title, Response из JSON).
- Лист **Short_Master**: строки по «№» = id сцены — **перезаписываются из JSON**
  (short + fallback на полные options). Новые id дописываются.
- Лист **Scenes_Master**: то же по **SceneID** (system, messages, options).

Только дописывать новые, **не трогать** уже есть в Excel: `DESK_SYNC_NO_OVERWRITE=1`.

Отключить лист: `DESK_SYNC_SKIP_SHORT_MASTER=1`, `DESK_SYNC_SKIP_SCENES_MASTER=1`.

По умолчанию: корень репозитория Desk.
Переопределение: PROPDESK_ENGINE_JSON, DESK_SCENES_XLSX.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Tuple

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, _ROOT)

JSON_PATH = os.environ.get("PROPDESK_ENGINE_JSON", os.path.join(_ROOT, "propdesk_engine_final.json"))
XLSX_PATH = os.environ.get("DESK_SCENES_XLSX", os.path.join(_ROOT, "scenes_engine_v4_simple.xlsx"))

TRAIT_CODES = ["RSK", "SYS", "DPT", "LVG", "PAT", "IMP", "INT", "NAV", "ADP", "INN", "CTRL", "RES"]
OPTION_ORDER = ["A", "B", "C", "D"]


def _sync_no_overwrite() -> bool:
    return os.environ.get("DESK_SYNC_NO_OVERWRITE", "").strip() in ("1", "true", "yes")


def _write_row_cells(ws, row_idx: int, values: List[Any]) -> None:
    for c, val in enumerate(values, start=1):
        ws.cell(row_idx, c).value = val


def _norm_opt(x: Any) -> str:
    return str(x).strip() if x is not None else ""


def _trait_values(wmap: dict) -> List[Any]:
    out: List[Any] = []
    for t in TRAIT_CODES:
        val = float(wmap.get(t, 0.0))
        if val == int(val):
            val = int(val)
        out.append(val)
    return out


def _ensure_scoring_rows(ws, col_trait: Dict[str, int], cfg: dict) -> Tuple[int, int, Dict[Tuple[int, str], int]]:
    index: Dict[Tuple[int, str], int] = {}
    for r in range(2, ws.max_row + 1):
        sid = ws.cell(r, 1).value
        opt = ws.cell(r, 3).value
        if sid is None or opt is None:
            continue
        try:
            sid_i = int(sid)
        except (TypeError, ValueError):
            continue
        index[(sid_i, _norm_opt(opt))] = r

    appended = 0
    updated = 0

    for sc in cfg.get("scenes", []):
        sid = int(sc["id"])
        title = str(sc.get("title") or "")
        options = sc.get("options") or {}
        weights = sc.get("weights") or {}

        for opt in OPTION_ORDER:
            if opt not in weights:
                continue
            wmap = weights[opt] or {}
            response = str(options.get(opt) or "")
            r = index.get((sid, opt))
            if r is None:
                row_vals: List[Any] = [sid, title, opt, response] + _trait_values(wmap) + [""]
                ws.append(row_vals)
                r = ws.max_row
                index[(sid, opt)] = r
                appended += 1
            for t in TRAIT_CODES:
                val = float(wmap.get(t, 0.0))
                if val == int(val):
                    val = int(val)
                ws.cell(r, col_trait[t]).value = val
            ws.cell(r, 2).value = title
            ws.cell(r, 4).value = response
            updated += 1

    return appended, updated, index


def _short_master_row(sc: dict) -> List[Any]:
    sid = int(sc["id"])
    short = sc.get("short") or {}
    title = str(short.get("title") or sc.get("title") or "")
    desc = str(short.get("description") or "")
    opts = short.get("options") or {}
    full_opts = sc.get("options") or {}
    return [
        sid,
        title,
        desc,
        str(opts.get("A") or full_opts.get("A") or ""),
        str(opts.get("B") or full_opts.get("B") or ""),
        str(opts.get("C") or full_opts.get("C") or ""),
        str(opts.get("D") or full_opts.get("D") or ""),
    ]


def _ensure_short_master(wb, cfg: dict) -> Tuple[int, int, str]:
    if os.environ.get("DESK_SYNC_SKIP_SHORT_MASTER", "").strip() in ("1", "true", "yes"):
        return 0, 0, "skip Short_Master"

    if "Short_Master" not in wb.sheetnames:
        return 0, 0, "no Short_Master sheet"

    sh = wb["Short_Master"]
    row_by_id: Dict[int, int] = {}
    for r in range(2, sh.max_row + 1):
        v = sh.cell(r, 1).value
        if v is None:
            continue
        try:
            row_by_id[int(v)] = r
        except (TypeError, ValueError):
            continue

    no_ov = _sync_no_overwrite()
    appended = 0
    updated = 0
    for sc in sorted(cfg.get("scenes", []), key=lambda s: int(s["id"])):
        sid = int(sc["id"])
        row = _short_master_row(sc)
        r = row_by_id.get(sid)
        if r is not None:
            if not no_ov:
                _write_row_cells(sh, r, row)
                updated += 1
            continue
        sh.append(row)
        row_by_id[sid] = sh.max_row
        appended += 1

    return appended, updated, "Short_Master"


def _msg_speaker_message_triple(sc: dict) -> List[str]:
    msgs = sc.get("messages") or []
    parts: List[str] = []
    for i in range(3):
        if i < len(msgs) and isinstance(msgs[i], dict):
            parts.append(str(msgs[i].get("speaker") or "—"))
            parts.append(str(msgs[i].get("message") or "—"))
        else:
            parts.extend(["—", "—"])
    return parts


def _scenes_master_row(sc: dict) -> List[Any]:
    sid = int(sc["id"])
    opts = sc.get("options") or {}
    triple = _msg_speaker_message_triple(sc)
    return [
        sid,
        str(sc.get("title") or ""),
        str(sc.get("system") or ""),
        *triple,
        str(opts.get("A") or ""),
        str(opts.get("B") or ""),
        str(opts.get("C") or ""),
        str(opts.get("D") or ""),
    ]


def _ensure_scenes_master(wb, cfg: dict) -> Tuple[int, int, str]:
    if os.environ.get("DESK_SYNC_SKIP_SCENES_MASTER", "").strip() in ("1", "true", "yes"):
        return 0, 0, "skip Scenes_Master"

    if "Scenes_Master" not in wb.sheetnames:
        return 0, 0, "no Scenes_Master sheet"

    sm = wb["Scenes_Master"]
    expected_header = [
        "SceneID",
        "Title",
        "System",
        "Speaker1",
        "Message1",
        "Speaker2",
        "Message2",
        "Speaker3",
        "Message3",
        "OptionA",
        "OptionB",
        "OptionC",
        "OptionD",
    ]
    got = [sm.cell(1, c).value for c in range(1, 14)]
    if got != expected_header:
        return 0, 0, f"Scenes_Master header mismatch (skip): {got[:5]}..."

    row_by_id: Dict[int, int] = {}
    for r in range(2, sm.max_row + 1):
        v = sm.cell(r, 1).value
        if v is None:
            continue
        try:
            row_by_id[int(v)] = r
        except (TypeError, ValueError):
            continue

    no_ov = _sync_no_overwrite()
    appended = 0
    updated = 0
    for sc in sorted(cfg.get("scenes", []), key=lambda s: int(s["id"])):
        sid = int(sc["id"])
        row = _scenes_master_row(sc)
        r = row_by_id.get(sid)
        if r is not None:
            if not no_ov:
                _write_row_cells(sm, r, row)
                updated += 1
            continue
        sm.append(row)
        row_by_id[sid] = sm.max_row
        appended += 1

    return appended, updated, "Scenes_Master"


def main() -> Tuple[int, str]:
    try:
        import openpyxl
    except ImportError:
        return 1, "openpyxl required"

    if not os.path.isfile(JSON_PATH):
        return 1, f"missing JSON: {JSON_PATH}"
    if not os.path.isfile(XLSX_PATH):
        return 1, f"missing xlsx: {XLSX_PATH}"

    with open(JSON_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    wb = openpyxl.load_workbook(XLSX_PATH)
    if "Scoring_Weights" not in wb.sheetnames:
        return 1, "sheet Scoring_Weights not found"
    ws = wb["Scoring_Weights"]

    header = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    col_trait: Dict[str, int] = {}
    for i, h in enumerate(header, start=1):
        if h in TRAIT_CODES:
            col_trait[str(h)] = i

    if len(col_trait) != len(TRAIT_CODES):
        return 1, f"trait columns missing in header: {col_trait}"

    app_w, upd_w, _ = _ensure_scoring_rows(ws, col_trait, cfg)
    app_s, upd_s, sm_tag = _ensure_short_master(wb, cfg)
    app_m, upd_m, master_tag = _ensure_scenes_master(wb, cfg)

    wb.save(XLSX_PATH)
    return 0, (
        f"OK: Scoring_Weights appended {app_w}, trait rows refreshed {upd_w}; "
        f"{sm_tag}: appended {app_s}, updated {upd_s}; "
        f"{master_tag}: appended {app_m}, updated {upd_m} → {XLSX_PATH}"
    )


if __name__ == "__main__":
    code, msg = main()
    print(msg)
    sys.exit(code)
