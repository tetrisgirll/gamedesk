# Desk Simulator (PropDesk)

Симулятор торгового деска: ходы **A–D**, состояние и маршрут считает **Python** (`propdesk_engine_runtime.py` + `propdesk_engine_final.json`), UI — статика в **`desk-clawai-src/`**, сессии и события — **SQLite** через **`admin-api/server.py`**.

---

## Быстрый старт (локально)

Нужны **Python 3.10+** и **`openpyxl`** (`pip install openpyxl`). Из корня репозитория:

```bash
export DESK_ADMIN_HOST=127.0.0.1
export DESK_ADMIN_PORT=9001
export DESK_ADMIN_DB=/tmp/admin-data.sqlite
export PROPDESK_ENGINE_JSON=/path/to/Desk/propdesk_engine_final.json
export DESK_ENGINE_FINAL_JSON=/path/to/Desk/propdesk_engine_final.json
export DESK_SHORT_MASTER_XLSX=/path/to/Desk/scenes_engine_v4_simple.xlsx

python3 admin-api/server.py
```

Проверка:

```bash
curl -sS http://127.0.0.1:9001/health
curl -sS http://127.0.0.1:9001/api/version
```

**Фронт:** отдать статику из **`desk-clawai-src/`** (любой static server или открыть `index.html`). Игра ходит в API (в проде обычно **same-origin**, nginx проксирует **`/api/`** → Python).

**Проверка JSON движка (по желанию):** `python3 propdesk_engine_final_verify.py`

---

## Без чего прод не собрать

| Что | Зачем |
|-----|--------|
| `propdesk_engine_final.json` | Сцены, веса, маршрут, архетипы |
| `propdesk_engine_runtime.py` | Логика ходов и финала |
| `propdesk_display_confidence.py` | Уровни уверенности для API/UI |
| `admin-api/server.py` | HTTP API + SQLite |
| `scenes_engine_v4_simple.xlsx` | Short Master для API (см. env выше) |
| `desk-clawai-src/` | Игра и **`admin/`** для оператора |
| `.env.example` | Шаблон переменных окружения |

---

## API (часто нужное)

| Метод | Путь | Назначение |
|--------|------|------------|
| GET | `/health` | Процесс жив, отпечатки JSON/движка |
| GET | `/api/version` | Подробнее о загруженной ревизии |
| GET | `/api/admin/game/init?id=…` | Сводка по игроку: сцена, черты, симы, история |
| POST | `/api/admin/game/answer` | Тело `{ "id", "optionKey": "A"\|"B"\|"C"\|"D" }` → следующий шаг |

Контракт для фронта: **`desk-clawai-src/ENGINE.md`**.

---

## Админка и прод

- Операторская статика: **`desk-clawai-src/admin/index.html`** (те же `/api/admin/game/...`, что и у игры). В проде удобно **`/admin/`** отдельным `location` в nginx.
- **Nginx**, **systemd**, TLS, переменные на сервере: **[`archive/reference/docs/operations/HANDOFF_TO_DEVOPS.md`](./archive/reference/docs/operations/HANDOFF_TO_DEVOPS.md)**  
- Пример фрагмента nginx для админки: **`deploy/nginx-admin-locations.conf`**  
- Пример unit: **`admin-api/desk-admin-api.service`**

---

## Редакторам: Excel и JSON

После правок в **`propdesk_engine_final.json`** обновить книгу:

```bash
python3 archive/reference/scripts/sync_scoring_weights_from_json.py
```

---

## Как устроен репозиторий (обзор)

| Путь | Назначение |
|------|------------|
| Корень | JSON движка, рантайм, verify, Excel, `run_propdesk_engine_checks.py` |
| `admin-api/` | API и пример systemd unit |
| `desk-clawai-src/` | Игра, админка, ассеты, **`ENGINE.md`** |
| `desk-clawai-src/baseline/` | Только **`README.md`** — указатель на корневые данные |
| `deploy/` | Примеры конфигов (nginx) |
| `packs/` | Исходники пакетов сцен для скриптов; рабочая игра — всё равно в **`propdesk_engine_final.json`** |
| `archive/reference/docs/` | Справка: **`README.md`** — оглавление; подпапки **`locks/`**, **`operations/`**, **`audits/`**, **`regression/`** |
| `archive/reference/scripts/` | Синк JSON→Excel, регресс, аудиты (запуск из корня репо) |
| `archive/reference/README.md` | Что в архиве и как вызывать скрипты |

---

## Карта репозитория (подробно)

### Цепочка «как работает игра»

| Слой | Что нужно | Где в репо |
|------|-----------|------------|
| Статика | HTML/CSS/аватары, редиректы | `desk-clawai-src/` |
| HTTP + API | Python-сервер, SQLite, Excel Short Master | `admin-api/server.py` + корень репо |
| Логика сцен | Движок + JSON | `propdesk_engine_runtime.py`, `propdesk_engine_final.json` |
| Уверенность в API | Модуль отображения | `propdesk_display_confidence.py` |
| Прод-обвязка | systemd unit, nginx | `admin-api/desk-admin-api.service`, `deploy/nginx-admin-locations.conf` |
| Конфиг примера | Переменные окружения | `.env.example` |

Типичные переменные: `DESK_ADMIN_DB`, `DESK_SHORT_MASTER_XLSX`, `DESK_ENGINE_FINAL_JSON` / `PROPDESK_ENGINE_JSON`, `DESK_ADMIN_HOST`, `DESK_ADMIN_PORT`.

### Уровень A - обязательно для продукта

| Путь | Назначение |
|------|------------|
| `admin-api/server.py` | HTTP API: init/answer, SQLite, загрузка Excel |
| `admin-api/desk-admin-api.service` | Пример unit для systemd |
| `propdesk_engine_runtime.py` | Расчет ходов, маршрут, финал |
| `propdesk_engine_final.json` | Сцены, веса, правила (основной JSON движка) |
| `propdesk_display_confidence.py` | Уровень уверенности для API |
| `scenes_engine_v4_simple.xlsx` | Excel в корне; обновление: `archive/reference/scripts/sync_scoring_weights_from_json.py` |
| `desk-clawai-src/**` | Фронт, включая `admin/` |
| `deploy/nginx-admin-locations.conf` | Фрагмент nginx для `/admin/` |
| `.env.example` | Шаблон переменных |

### Уровень B - проверки и сопровождение

| Путь | Назначение |
|------|------------|
| `propdesk_engine_final_verify.py` | Быстрая проверка JSON |
| `run_propdesk_engine_checks.py` | Симуляции и проверки маршрута |
| `archive/reference/scripts/` | Синк JSON->Excel, регресс, аудиты |
| `desk-clawai-src/baseline/README.md` | Куда смотреть за корневыми JSON/xlsx |
| `packs/drifter/drifter_scene_pack_v3_final.json` | Исходник пакета сцен для скриптов |

### Уровень C - документация

| Путь | Назначение |
|------|------------|
| `README.md` | Единая точка входа и карта репозитория |
| `archive/reference/docs/README.md` | Оглавление: locks / operations / audits / regression |
| `archive/reference/docs/locks/` | Baseline и release lock |
| `archive/reference/docs/operations/` | Деплой (nginx, env) |
| `archive/reference/docs/audits/` | Отчеты по проходам (например BURNOUT) |
| `archive/reference/docs/regression/` | Снимки регресса |
| `desk-clawai-src/ENGINE.md` | Контракт API для фронта |
| `packs/README.md` | Описание паков |

### Чеклист перед пушем

1. В репозитории есть все из уровня A.
2. `propdesk_engine_final.json` и `propdesk_engine_runtime.py` согласованы.
3. Фронт в `desk-clawai-src/` - тот, что выкатываете.
4. Есть актуальный фрагмент nginx или ссылка на него в доке.
5. В коммите нет `*.sqlite` и мусорных каталогов из `.gitignore`.

---

## Остальная документация

- **[`archive/reference/docs/README.md`](./archive/reference/docs/README.md)** — вход в справочные markdown (lock, деплой, отчёты).
- **[`archive/reference/README.md`](./archive/reference/README.md)** — кратко про офлайн-скрипты.

**Не коммитить:** `.env`, продовый `admin-data.sqlite`, ключи TLS (см. **`.gitignore`**).
