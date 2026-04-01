# Handoff to DevOps — PropDesk / Desk

## Что это за проект

Интерактивный симулятор «торгового деска»: **Python-движок** архетипов (`propdesk_engine_runtime.py` + основной JSON движка), **HTTP admin/game API** (`admin-api/server.py`), **статическая веб-оболочка** (`desk-clawai-src/`, в т.ч. `index.html`). Веса сцен и ветвление задаются в **`propdesk_engine_final.json`**; Excel **`scenes_engine_v4_simple.xlsx`** синхронизируется из JSON скриптом `archive/reference/scripts/sync_scoring_weights_from_json.py`.

## Current baseline (фиксация логики)

- **BURNOUT:** **FROZEN** — узкий пакет весов и causal refs в `meta.burnout_weight_package` (см. `archive/reference/docs/locks/FROZEN_BASELINE_STATUS.md`).
- **DRIFTER:** **PRACTICAL_FREEZE** — принятый весовой патч **scene 15 option D**, **scene 18 option D** (без смены роутинга/классификатора).
- Политика: открытого «тюнинга» движка без явного скоупа не планируется.

## Критичные файлы для запуска

| Компонент | Файлы |
|-----------|--------|
| Движок | `propdesk_engine_final.json`, `propdesk_engine_runtime.py` |
| Проверка JSON | `propdesk_engine_final_verify.py` |
| UI уверенности | `propdesk_display_confidence.py` |
| Редакторский Excel | `scenes_engine_v4_simple.xlsx` (после деплоя прогнать sync из JSON при изменении движка в JSON) |
| Admin API | `admin-api/server.py` (+ зависимость `openpyxl` для XLSX) |
| Фронт | `desk-clawai-src/` (статика; см. `desk-clawai-src/ENGINE.md`) |

## Локальный старт

1. Python 3.10+ (рекомендуется), зависимости для API: `pip install openpyxl` (и всё, что потребует `admin-api`).
2. Из корня репо:
   - `python3 propdesk_engine_final_verify.py`
   - API: `PYTHONPATH` должен включать **корень репо** (где лежит `propdesk_engine_runtime.py`), затем из `admin-api/`: `python3 server.py` (см. переменные в `.env.example`).
3. Фронт: отдать статику из `desk-clawai-src/` через nginx или любой static server; для прод — см. проксирование `/api/` в `desk-clawai-src/ENGINE.md`.

## Сервер (ожидания)

- Процесс **admin API** на `127.0.0.1:9001` (или иной порт через `DESK_ADMIN_PORT`).
- **Nginx (или аналог):** `location /api/` → upstream API; `location /` → статика + `try_files` → `index.html` для SPA-путей с `/<ID>`.
- Путь к **`propdesk_engine_final.json`** и **`admin-data.sqlite`** — через env (см. `.env.example`).
- TLS: сертификаты не хранятся в репозитории (см. `.gitignore`).

## Секреты (какие нужны, без значений)

- Пути к прод-файлам БД и JSON (не секреты сами по себе, но задаются на сервере).
- При деплое за reverse proxy: при необходимости заголовки доверия; **нет встроенного списка API-ключей в этом handoff** — если появятся, задавать через env и не коммитить.

## Обязательный состав handoff (краткий список)

- `propdesk_engine_final.json`, `propdesk_engine_runtime.py`, `propdesk_engine_final_verify.py`, `propdesk_display_confidence.py`
- `scenes_engine_v4_simple.xlsx`
- `admin-api/server.py`
- `desk-clawai-src/` (целиком для деплоя фронта)
- `archive/reference/scripts/sync_scoring_weights_from_json.py`
- `archive/reference/docs/locks/FROZEN_BASELINE_STATUS.md`, `archive/reference/docs/operations/HANDOFF_TO_DEVOPS.md`
- `README.md`, `.env.example`, `.gitignore`
ZIP-снимок репозитория после тега `handoff-2026-03-26` собирается командой `git archive` (см. сообщение handoff в репо).
