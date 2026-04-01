# Frozen baseline status

- **FROZEN — BURNOUT:** принятый weight package в `propdesk_engine_final.json` (в т.ч. 24:B, 37:D, 41:C); не переоткрывать и не тюнить. Runtime: guard `BURNOUT sim > DRIFTER sim + 0.02` в `propdesk_engine_runtime.py` на **drift_pressure** и **drift_override** — финален.
- **PRACTICAL_FREEZE — DRIFTER:** последний принятый patch — **15:D**, **18:D** (снятие ложных плюсов к UNSINKABLE); дальше не тюнить без явного скоупа.
- Политика: без размазанного тюнинга движка; новые правки — редко, с гипотезой и границами.
