# Baseline (указатель)

**Основные файлы движка** лежат только в **корне репозитория Desk**: `propdesk_engine_final.json`, `scenes_engine_v4_simple.xlsx`, `propdesk_engine_runtime.py`. Дубликаты здесь **не храним**.

Lock и описание релиза: **`archive/reference/docs/locks/BASELINE_LOCKED.md`**, **`archive/reference/docs/locks/PACKAGE_LOCKED.md`**.

## Синхронизация и регресс (из корня Desk)

```bash
cd /path/to/Desk
python3 archive/reference/scripts/sync_scoring_weights_from_json.py
python3 archive/reference/scripts/full_regression_post_31a_38a.py
```

После вливания DRIFTER: `archive/reference/scripts/apply_drifter_pack_v3.py`, затем снова `sync_scoring_weights_from_json.py`.

## Деплой

- **Python / admin-api:**  
  `PROPDESK_ENGINE_JSON=<path/to/Desk>/propdesk_engine_final.json`  
  (и при необходимости `DESK_ENGINE_FINAL_JSON` — тот же путь.)
- **Статика:** каталог `desk-clawai-src/` (`index.html`, `ENGINE.md`, `admin/`).

**Не менять** без нового baseline: веса, маршрут, архетипы, confidence, тексты (см. lock-файлы).
