#!/usr/bin/env python3
"""
Display-confidence: уровни для UI (сырое число — только debug/admin).
PercentileCalibrator — опционально: JSON с массивом чисел или {"samples": [...]};
путь через аргумент или PROPDESK_CONFIDENCE_CALIBRATION_JSON.
"""
from __future__ import annotations

import bisect
import json
import os
from typing import List, Optional, Sequence, Tuple


def raw_to_display_level(raw: float) -> str:
    x = float(raw)
    if x < 0.02:
        return "very_low"
    if x < 0.04:
        return "low"
    if x < 0.07:
        return "medium"
    if x <= 0.10:
        return "high"
    return "very_high"


CONFIDENCE_LEVEL_RU: dict[str, str] = {
    "very_low": "Очень низкая",
    "low": "Низкая",
    "medium": "Средняя",
    "high": "Высокая",
    "very_high": "Очень высокая",
}


def raw_to_display_code_and_ru(raw: float) -> Tuple[str, str]:
    code = raw_to_display_level(raw)
    return code, CONFIDENCE_LEVEL_RU.get(code, code)


class PercentileCalibrator:
    __slots__ = ("_sorted",)

    def __init__(self, samples: Sequence[float]) -> None:
        self._sorted: List[float] = sorted(float(x) for x in samples)
        if not self._sorted:
            raise ValueError("samples must be non-empty")

    @classmethod
    def from_json_file(cls, path: Optional[str] = None) -> "PercentileCalibrator":
        p = path or os.environ.get("PROPDESK_CONFIDENCE_CALIBRATION_JSON", "").strip()
        if not p:
            raise ValueError(
                "PercentileCalibrator.from_json_file: задайте path или PROPDESK_CONFIDENCE_CALIBRATION_JSON"
            )
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "samples" in data:
            data = data["samples"]
        return cls(data)

    def raw_to_percentile(self, raw: float) -> float:
        x = float(raw)
        i = bisect.bisect_right(self._sorted, x)
        return 100.0 * i / len(self._sorted)
