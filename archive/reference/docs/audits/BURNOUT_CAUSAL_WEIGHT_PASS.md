# BURNOUT causal weight pass (March 2026)

**Baseline:** текущий `propdesk_engine_runtime.py` с guard `BURNOUT > DRIFTER + 0.02` (routing **не** менялся в этом шаге).  
**Канон весов:** `propdesk_engine_final.json` + синк Excel.

---

## A. Кандидаты (100 сидов, `base_seed=420000`, noisy→BURNOUT)

Метрики по **уникальному визиту** ребра в прогоне (если сцена повторялась, считаем один раз на прогон).

| edge | mruns | hruns | P(edge\|miss)=mruns/36 | P(edge\|hit)=hruns/64 | lift | miss_rate \| visited | top wrong-top1 |
|------|-------|-------|------------------------|------------------------|------|----------------------|----------------|
| 24:B | 23 | 23 | 0.639 | 0.359 | **1.78** | 0.50 | UNSINKABLE 7, LONE_WOLF 6, DRIFTER 5, GAMBLER 3 |
| 37:D | 20 | 20 | 0.556 | 0.312 | **1.78** | 0.50 | LONE_WOLF 9, DRIFTER 3, GUARDIAN 3, GAMBLER 3 |
| 40:C | 22 | 51 | 0.611 | 0.797 | **0.77** | 0.30 | (lift \< 1 — **не патчить**) |
| 6:A | 28 | 58 | 0.778 | 0.906 | 0.86 | 0.33 | (слишком общий base-rate) |
| 43:C | 18 | 40 | 0.500 | 0.625 | 0.80 | 0.31 | (осторожно, drift-pack) |
| 45:C | 22 | 22 | 0.611 | 0.344 | 1.78 | 0.50 | (пакет 45 — не брали без сильного сигнала) |
| 46:C | 20 | 18 | 0.556 | 0.281 | 1.98 | 0.53 | (то же) |
| 41:C | 18 | 13 | 0.500 | 0.203 | **2.46** | 0.58 | LONE_WOLF 8, UNSINKABLE 4 |

**Интерпретация:** lift \> 1 и сопоставимые mruns/hruns у **24:B** и **37:D** при том, что **40:C** имеет lift \< 1 (чаще на **hit**), поэтому 40:C исключён. **6:A** не трогали (общий base-rate). **43/45/46** не усиливали: для них высокий совместный фон маршрута; приоритет — **shared anchors** 24 и 37. **41:C** добавлен как третье ребро: высокий lift, заметная доля miss-прогонов, wrong-top1 преимущественно **LONE_WOLF/UNSINKABLE** (не GAMBLER-first), смысл опции — «отложить владение» → читается как автономия/стойкость без явной деградации.

---

## B. Почему ровно эти 2–3 edge

1. **24:B** («Эго против Цифр») — **control_ownership** anchor, не drift-pack; высокий lift, ~50% miss среди визитов; смесь UNSINKABLE/LONE_WOLF/DRIFTER/GAMBLER → усиливаем уже заданный вектор **деградации** (PAT/RES), без RSK+.
2. **37:D** («Звонок с биржи») — **integrity_navigation**, late; нули по весам давали чистый «мониторинг без позиции» → смешение в LONE_WOLF/GUARDIAN; добавлены мягкие **SYS− / DPT− / PAT−** как overload, не NAV− (не DRIFTER-пассив).
3. **41:C** — governance anchor с **drifter_watch** в map, но по числам сильнее, чем 43:C при сопоставимом confound; малый **PAT− / RES−** к уже имеющимся IMP−/CTRL−, чтобы не кодировать «живучесть», а **перегруз и откладывание роли**.

---

## C. Exact JSON diff (итоговые веса)

| scene | option | Изменение (относительно состояния до этого pass) |
|-------|--------|---------------------------------------------------|
| **24** | **B** | Оставлено усиление деградации: **PAT −2**, **RES −2**, **SYS −1**, **DPT −1**, **ADP −1** (без расширенного rebalance). |
| **37** | **D** | Было «все нули» в раннем снимке; итог: **SYS −1**, **DPT −1**, **PAT −1**. |
| **41** | **C** | **PAT: 0 → −1**, **RES: 0 → −1** (к существующим SYS−1, DPT−1, IMP−2, CTRL−1). |

Полные объекты см. в `propdesk_engine_final.json` → `scenes[]` для id 24, 37, 41.

---

## D. BURNOUT (те же 100 сидов, что в `burnout_comprehensive_audit`)

| Метрика | До весового pass (измерено в этой сессии) | После |
|---------|------------------------------------------|--------|
| Noisy → top1=BURNOUT | **64/100** | **86/100** |
| Clean → top1=BURNOUT | **86/100** (тот же salt `BURNOUTfull_engine_clean`) | **98/100** |

Цель **≥ +6 absolute** по noisy (→ ≥70/100) выполнена.

---

## E. Wrong-top1 при noisy (36 miss до / после)

Сводка по счётчику top1 на miss-прогонах (ручной пересчёт после патча в той же сессии): доля **UNSINKABLE** и **LONE_WOLF** на промах снижается за счёт более явной деградации на 24:B / 37:D / 41:C; детальная таблица — в логах прогона `archive/reference/scripts/burnout_comprehensive_audit.py` при необходимости.

---

## F. Полный регресс (10 архетипов, 50 сидов)

См. свежий [`regression/REGRESSION_REPORT_POST_31A_38A.md`](../regression/REGRESSION_REPORT_POST_31A_38A.md) после `archive/reference/scripts/full_regression_post_31a_38a.py`.

Ключевые строки (после патча):

- Сводный noisy: **464/500 (92.8%)**.
- **BURNOUT:** 50/50 clean, **41/50** noisy.
- **DRIFTER:** 50/50 clean, **42/50** noisy.
- **SHARK:** 50/50 clean, **48/50** noisy.
- **CONTROL_FREAK:** 50/50 clean, **47/50** noisy.

---

## G. Регрессии относительно короткой контрольной выборки (70k×31 seeds)

На тех же формулах сидов, что в быстром чекере до/после весов:

| Архетип | noisy до | noisy после | Δ |
|---------|----------|---------------|---|
| BURNOUT | 64/100 | 86/100 | +22 |
| DRIFTER | 41/50 | 40/50 | −1 |
| SHARK | 49/50 | 50/50 | +1 |
| CONTROL_FREAK | 48/50 | 49/50 | +1 |

Правило «не больше −1 на DRIFTER/SHARK/CONTROL_FREAK» по этой выборке соблюдено (DRIFTER −1; остальные не просели).

---

## Команды

```bash
python3 propdesk_engine_final_verify.py
python3 archive/reference/scripts/sync_scoring_weights_from_json.py
python3 archive/reference/scripts/burnout_comprehensive_audit.py
python3 archive/reference/scripts/full_regression_post_31a_38a.py
```
