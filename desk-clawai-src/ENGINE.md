# Механика движка (propdesk engine)

## Где логика

- **Авторитетный движок** — Python: `propdesk_engine_runtime.py` рядом с `propdesk_engine_final.json` (в каталоге `admin-api/` на сервере или см. `PROPDESK_ENGINE_JSON`).
- **Правила ветвления, веса A–D, финал** — всё в JSON, не дублируется во фронте.

## API (уже использует UI)

| Метод | Путь | Назначение |
|--------|------|------------|
| `GET` | `/api/admin/game/init?id=<player_id>` | Текущее состояние: сцена или финал (replay из SQLite по событиям). |
| `POST` | `/api/admin/game/answer` | Тело: `{ "id", "optionKey": "A"\|"B"\|"C"\|"D", "comment": "..." }` — применить ответ движком, записать событие, вернуть следующую сцену или финал. |

Ответ содержит `turn`, `top1`, **`confidenceLevel`** / **`confidenceLevelRu`** (уровень для игрока), `scene` (если игра не закончена) или `finished` + `final` с архетипом. Сырое число `confidence` в game API не отдаётся.

В **`final`** (помимо `archetype`) приходят **`traitIdx`** (профиль игрока по 12 чертам, −1…+1), **`traitPercent`** (те же значения в виде **0–100%**, как в отчётах: 50% ≈ нейтраль), **`traitAxes`** (подписи осей) и **`archetypeTargets`** (эталон выбранного архетипа) — для радара на финальном экране.

В **`archetype`** есть **`group`** (`Lead` / `Risk` / `Solo`) — для цветовой схемы финала (как в старом PropDesk UI).

## Фронт (`index.html`)

- В шапке кейса и на финале показывается **уровень уверенности** (`confidenceLevelRu`), не сырое число.
- После легенды / команды / launch вызывается **`renderCase()`** → `fetchGamePayload` → **`mountCaseUi(normalizeEngineScene(scene))`**.
- Локальный объект **`ENGINE_SCENE_FALLBACK`** используется только если API недоступен (статическая отладка).
- Повторные сцены: после успешного `postGameAnswer` снова вызывается **`renderCase()`** (новый ход с сервера).

## Запуск бэкенда

Из каталога с `server.py` и зависимостями:

```bash
# PYTHONPATH должен включать каталог с propdesk_engine_runtime.py
python server.py
```

Убедись, что `propdesk_engine_final.json` доступен по пути из `ENGINE_JSON_PATH` / по умолчанию рядом с рантаймом.

## URL и возврат к прогрессу

- **`https://desk.clawai.my/`** (корень, без `/<ID>` и без `?id=`) — **всегда чистая стартовая страница входа**. Последний ID из `localStorage` **не** подставляется и **не** дописывается в адресную строку.
- После явного **«Войти»** с ID или при открытии **`/<ID>`** адрес приводится к виду **`https://desk.clawai.my/<ID>?ui_v=…`** (`history.replaceState`, без перезагрузки).
- Прогресс хранится в **`localStorage`** + `sessionStorage` (шаг: legend1 / legend2 / team / launching / case / final).
- При открытии закладки с **`/<ID>`** подставляется тот же игрок; шаг берётся из storage; если шага нет — сверка с **`GET .../game/init`** (финиш / уже есть ходы → кейс).
- Старый вариант **`?id=PLAYER`** тоже читается, затем `id` убирается из query (ID остаётся в пути).

### Ввод существующего ID на главной

При **«Войти»** вызывается тот же сценарий, что и при открытии **`/<ID>`**:

1. **`GET .../game/init`** — если **`finished`**, всегда экран **финала** с архетипом (даже если в браузере остался старый шаг интро).
2. Если есть **ходы в кейсе** (`move > 0`) — экран **кейса**.
3. Иначе — шаг **легенда / команда / launch** из **localStorage** для этого ID, иначе с **легенды 1**.

Полный сброс «как новый игрок» возможен только если на бэкенде **удалены события** этого `player_id` (и при необходимости запись в админке): тогда снова `move=0`, `finished=false`, клиент отдаст легенду с начала.

### Nginx (обязательно для `/ID`)

Иначе сервер отдаст 404 на пути не из файловой системы.

**Важно:** без отдельного `location /api/` запросы вроде `/api/admin/ids` попадут в `try_files` и вернут **HTML** (`index.html`) — в админке пропадёт список ID и сломается движок. Проксируй API на **`desk-admin-api`** (по умолчанию `127.0.0.1:9001`), блок **`/api/`** должен быть **выше** общего `location /`:

```nginx
location /api/ {
    proxy_pass http://127.0.0.1:9001;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}

location / {
    try_files $uri $uri/ /index.html;
}
```

Файл **`_redirects`** (в корне статики) подходит для Netlify; для nginx используй конфиг выше.
