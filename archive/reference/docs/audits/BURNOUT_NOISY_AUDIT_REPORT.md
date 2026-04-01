# BURNOUT under noisy — аудит и минимальный патч (routing)

Канон движка: `propdesk_engine_final.json`; логика маршрутизации: `propdesk_engine_runtime.py`.  
DRIFTER-сцены 41–46 **не удалялись**; новых сцен нет.

## A. Diagnosis

### Три режима (100 сидов, `base_seed=420000`, скрипт `archive/reference/scripts/burnout_comprehensive_audit.py`)

| Режим | Смысл | top1=BURNOUT |
|--------|--------|----------------|
| **fixed_route_oracle** | Фиксированная последовательность сцен как у первого успешного clean→BURNOUT; между сценами `forced_next_scene_id`; опции — greedy по sim(BURNOUT) | **100%** |
| **full_engine_clean** | Полный движок, greedy по sim(BURNOUT) | **86%** (100 сидов) |
| **full_engine_noisy** | Полный движок, noisy greedy (noise=0.17) | **59%** (после routing-guard, см. ниже) |

**Вывод:** На одном и том же **фиксированном** маршруте веса дают стабильный BURNOUT (оракул 100%). Просадка идёт из **вариативности полного движка**: маршрут (в т.ч. пакет drift) + шум по опциям.

### Куда уезжает при noisy (топ промахов)

Доминируют **UNSINKABLE**, **LONE_WOLF**, затем GAMBLER/GUARDIAN; **DRIFTER** остаётся редким top1 при цели BURNOUT.

### Сцены 43–46

Без guard drift-primary показывал **почти все** прогоны с раннего хода; с guard частота primary=`drift` падает (порядка **29–45** из 100 на ходах 4–12 вместо **69–99**). Сцены 43–45–46 всё ещё часто в маршруте (пакет governance/drift пересекается), но **не** забирают траекторию целиком, когда sim(BURNOUT) уже выше sim(DRIFTER).

### Buckets до хода 9

Stress/incident на ходах 1–9 встречается на **всех** прогонах; распределение bucket смещается в сторону **incident_stress** после ослабления постоянного drift-primary.

### Burnout-like эвристика (после хода 6)

Доля прогонов с профилем «ближе к targets BURNOUT, чем к DRIFTER/GAMBLER» и итогом top1=BURNOUT выросла (порядка **43/49** в последнем прогоне).

---

## B. Exact routing edits

Файл `propdesk_engine_runtime.py`, функция `_activation_packages`:

- Перед форсированием **drift** по `drift_pressure` и `drift_override` проверяется:  
  **`sim(BURNOUT) > sim(DRIFTER) + 0.02`** → **не** переключать primary на `drift`.

Смысл: при игре «в сторону» BURNOUT профиль не должен уводиться в пакет сцен DRIFTER (43–46 и др.) только из‑за weak ownership / близости DRIFTER к топу.

Классификатор и `archetype.targets` **не менялись**.

---

## C. Exact weights edits

В этом проходе **новых** правок весов в JSON **не вносилось** (узкий пакет BURNOUT по-прежнему в `meta.burnout_weight_package` / `archive/reference/scripts/burnout_applied_weight_package.json`).

Точечные веса по конкретным `(scene_id, option)` при доминировании UNSINKABLE на рёбрах **6:A**, **37:D**, **40:C**, … — кандидаты на **отдельный** узкий шаг, если понадобится добить noisy без трогания DRIFTER/SHARK.

---

## D. Before / after по BURNOUT (noisy, 100 сидов, тот же скрипт)

| Метрика | До guard (сеанс без `_risk_burnout_over_drift`) | После guard (текущий рантайм) |
|---------|-----------------------------------------------|------------------------------|
| top1=BURNOUT noisy | **46%** | **59%** |
| primary=drift на ходах 4–12 | **~69–99** из 100 на многих ходах | **~21–45** из 100 |

*До/после воспроизводятся запуском `python3 archive/reference/scripts/burnout_comprehensive_audit.py` на одном и том же `propdesk_engine_final.json`; отличие только в наличии guard в `propdesk_engine_runtime.py`.*

---

## E. Общий регресс (10 архетипов, 50 сидов на архетип)

Из последнего [`regression/REGRESSION_REPORT_POST_31A_38A.md`](../regression/REGRESSION_REPORT_POST_31A_38A.md) (после `archive/reference/scripts/full_regression_post_31a_38a.py`):

- Сводный noisy: **441/500 (88.2%)**.
- **DRIFTER:** 48/50 clean, **41/50** noisy.  
- **SHARK:** 50/50 clean, **48/50** noisy.  
- **CONTROL_FREAK:** 50/50 clean, **43/50** noisy.  
- **BURNOUT:** 44/50 clean, **27/50** noisy — *другие сиды/длина выборки, чем у comprehensive 100-сидового аудита; для BURNOUT смотри также §D.*

Сценарии power_controller / hard_micromanager / protective — **PASS** (в т.ч. SHARK 30/30 на power_controller).

---

## F. Новые регрессии

- Автоматический регресс **не** показал FAIL по базовым проверкам и сценариям §C.
- Приёмка: рост BURNOUT noisy **не** сопровождается обвалом фокусных зон в регрессе; **DRIFTER/SHARK/CONTROL_FREAK** остаются в ожидаемых коридорах на текущей выборке.

---

## Команды воспроизведения

```bash
python3 archive/reference/scripts/burnout_comprehensive_audit.py
python3 archive/reference/scripts/full_regression_post_31a_38a.py
python3 propdesk_engine_final_verify.py
```
