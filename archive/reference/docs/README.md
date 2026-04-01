# Справочная документация

Здесь лежит всё, что **не** нужно рантайму игры: заморозки, деплой, отчёты. Разнесено по папкам, чтобы не было одной «кучи».

**Карта всего репозитория** (что обязательно для прода, что нет): смотри раздел в корневом **[`README.md`](../../../README.md#карта-репозитория-подробно)**.

---

## Быстрый вход

| Задача | Файл |
|--------|------|
| Деплой, nginx, env | [`operations/HANDOFF_TO_DEVOPS.md`](./operations/HANDOFF_TO_DEVOPS.md) |
| Замороженный baseline, checksums | [`locks/BASELINE_LOCKED.md`](./locks/BASELINE_LOCKED.md) |
| Описание зафиксированного релиза | [`locks/PACKAGE_LOCKED.md`](./locks/PACKAGE_LOCKED.md) |
| Статус freeze (BURNOUT и т.д.) | [`locks/FROZEN_BASELINE_STATUS.md`](./locks/FROZEN_BASELINE_STATUS.md) |

---

## Структура

| Папка | Содержимое |
|--------|------------|
| **`locks/`** | Baseline и release lock, контрольные суммы, freeze-статусы |
| **`operations/`** | Инструкции для DevOps (этот репозиторий, nginx, окружение) |
| **`audits/`** | Разовые отчёты по проходам (например BURNOUT) |
| **`regression/`** | Сохранённые снимки вывода регресса (markdown) |

Контракт API для фронта: **`desk-clawai-src/ENGINE.md`** (не в этой папке).
