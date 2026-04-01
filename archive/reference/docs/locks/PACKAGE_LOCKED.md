# Зафиксированный пакет (release lock)

**Идентификатор:** `propdesk-lock-2026-03-19-a-r1-31a38a`  
**Статус:** зафиксировано для продакшена и воспроизводимости.  
**Дата фиксации:** 2026-03-19.

В репозитории добавлен **`.gitignore`** (кэш Python, sqlite, ключи letsencrypt). Для git-тега выполни у себя: `git init` → убедись, что в индекс не попадают секреты → commit + tag, например `v2026.03.19-propdesk-lock`.

## Что входит в пакет

| Компонент | Описание |
|-----------|----------|
| **Калибровка A+R1** | `game_rules.confidence_thresholds` 12–15: 0.080 / 0.065 / 0.050 / 0.035; `scene34_if`: +0.02 к порогу, `stable_top1_count_at_least`: 2 |
| **Веса 31A / 38A** | Сцена **31** опция **A** и сцена **38** опция **A** — см. `propdesk_engine_final.json` (силовой SHARK vs GAMBLER в `power_controller`) |
| **Классификатор в бою** | Только **baseline**; исследование: `PROPDESK_CLASSIFIER_RESEARCH=1` + `PROPDESK_CLASSIFIER_MODE` |
| **Confidence в UI** | Игроку: `confidenceLevel` / `confidenceLevelRu`; сырое число не в game API |
| **Excel ↔ JSON** | Основной файл: `propdesk_engine_final.json`; синхронизация: `archive/reference/scripts/sync_scoring_weights_from_json.py` → `scenes_engine_v4_simple.xlsx` (**Scoring_Weights**, **Short_Master**, **Scenes_Master**) |
| **DRIFTER v3 (сцены 41–46)** | Непрерывная нумерация 1–46 в JSON; пакет `packs/drifter/drifter_scene_pack_v3_final.json` дополняет 43–46; маршрут drift/governance/anchors — `archive/reference/scripts/apply_drifter_pack_v3.py`. Cooldown `unpleasant_feedback` → сцена **42**. |

## Ключевые файлы

- `archive/reference/docs/README.md` — оглавление; **`locks/`** — `BASELINE_LOCKED.md`, `PACKAGE_LOCKED.md`, `FROZEN_BASELINE_STATUS.md`
- `propdesk_engine_final.json` — движок и веса
- `propdesk_engine_runtime.py` — рантайм
- `propdesk_display_confidence.py` — уровни отображения
- `scenes_engine_v4_simple.xlsx` — после синка с JSON
- **`desk-clawai-src/baseline/README.md`** — краткий указатель на корневые файлы репо (без дубликатов JSON/скриптов)
- `admin-api/server.py` — game payload (`confidenceLevel` / `confidenceLevelRu`)
- `desk-clawai-src/index.html` — UI уверенности
- `desk-clawai-src/ENGINE.md` — контракт API
- `run_propdesk_engine_checks.py` — базовые проверки + MC блоки
- `archive/reference/scripts/sync_scoring_weights_from_json.py` — синхронизация весов
- `archive/reference/scripts/full_regression_post_31a_38a.py` — полный регресс
- Регресс и разовые аудиты: скрипты в `archive/reference/scripts/`; снимки `.md` в репозитории не храним (зафиксированное состояние — в `propdesk_engine_final.json` и в выводе скриптов).

## Проверка после любых правок

```bash
python3 propdesk_engine_final_verify.py
python3 archive/reference/scripts/sync_scoring_weights_from_json.py
python3 archive/reference/scripts/full_regression_post_31a_38a.py
python3 run_propdesk_engine_checks.py
```

Критерий «пакет цел»: отчёт регресса без FAIL, синхронизация xlsx **OK**.

## Запрет без явного нового релиза

Не смешивать с этим lock без обновления данного файла и новой даты:

- пороги финала / rule34  
- веса сцен вне согласованного scope  
- формула классификатора в проде  
- удаление уровней confidence из игрового API  

---

*Файл служит единственной точкой «что считается зафиксированным пакетом» при отсутствии git-тега в каталоге.*
