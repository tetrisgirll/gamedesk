# Регресс после 31A / 38A

## A. Синхронизация source of truth

- **JSON:** `propdesk_engine_final.json` (основной файл движка).
- **Excel:** `scenes_engine_v4_simple.xlsx` → **Scoring_Weights** (числа из JSON; тексты колонок без изменений).
- `python3 archive/reference/scripts/sync_scoring_weights_from_json.py` → **OK**

```
OK: updated 184 weight rows in /root/Desk/scenes_engine_v4_simple.xlsx
```

## B. Базовые проверки

- start = 6: **PASS**
- scene 5 не в маршруте (always A): **PASS**
- финал не раньше хода 12: **PASS**
- финал не позже хода 16: **PASS**
- нет повторных сцен (usedSceneIds и route уникальны): **PASS**
- нет пары 4+35 в одном run: **PASS**
- нет пары 16+25 в одном run: **PASS**
- к ходу 4 ≥ 3 разных bucket: **PASS**
- детерминизм: тот же seed + ответы → тот же маршрут и финал: **PASS**
- propdesk_engine_final_verify.py: **PASS**

## C. Три сценария (seed 12345) + power_controller 30 сидов

| Сценарий | top1 | top2 | confidence | ход финала | finalScene |
|----------|------|------|------------|------------|------------|
| hard_micromanager_v2 | CONTROL_FREAK | LONE_WOLF | 0.0917 | 12 | 33 |
| protective_controller | GUARDIAN | STRATEGIST | 0.0741 | 13 | 33 |
| power_controller | SHARK | GAMBLER | 0.0657 | 14 | 33 |

**Ожидания:** hard_micromanager_v2 → CONTROL_FREAK: **PASS**; protective_controller → не CONTROL_FREAK: **PASS**; power_controller → SHARK большинство на 30 сидах (**29/30**): **PASS**.

- Полный счётчик power_controller (30 сидов): `{'GAMBLER': 1, 'SHARK': 29}`

## D. 10 архетипов: clean / noisy (50 сидов на архетип)

Сводный accuracy: clean **498/500** (99.6%), noisy **464/500** (92.8%).

| archetype | clean | noisy | most common confusion (top2 при clean) |
|-----------|-------|-------|----------------------------------------|
| GAMBLER | 48/50 | 44/50 | BURNOUT (25) |
| LONE_WOLF | 50/50 | 48/50 | TECH_ZEALOT (44) |
| DRIFTER | 50/50 | 42/50 | UNSINKABLE (49) |
| BURNOUT | 50/50 | 41/50 | GAMBLER (36) |
| CONTROL_FREAK | 50/50 | 47/50 | LONE_WOLF (42) |
| SHARK | 50/50 | 48/50 | CONTROL_FREAK (40) |
| UNSINKABLE | 50/50 | 48/50 | DRIFTER (24) |
| TECH_ZEALOT | 50/50 | 46/50 | STRATEGIST (49) |
| STRATEGIST | 50/50 | 50/50 | TECH_ZEALOT (49) |
| GUARDIAN | 50/50 | 50/50 | STRATEGIST (27) |

## E. Фокус: SHARK / GAMBLER / CONTROL_FREAK / GUARDIAN (greedy clean, 50 сидов)

- **SHARK:** top1==target **50/50** (100%)
- **GAMBLER:** top1==target **47/50** (94%)
- **CONTROL_FREAK:** top1==target **50/50** (100%)
- **GUARDIAN:** top1==target **50/50** (100%)

## Итог (одна строка)

**Пакет можно фиксировать:** базовые проверки и сценарии в норме, power_controller тянет SHARK большинством, `propdesk_engine_final_verify.py` пройден, Excel **Scoring_Weights** синхронизирован с JSON.
