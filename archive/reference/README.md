# Справочный архив (офлайн)

Сюда перенесены материалы, которые **не нужны** рантайму игры и API:

- **`archive/reference/docs/`** — оглавление в `README.md`; внутри папки **`locks/`**, **`operations/`** (деплой), **`audits/`**, **`regression/`**
- **`archive/reference/scripts/`** — синхронизация JSON→Excel, аудиты, абляции, деплой-обвязка.

Запуск скриптов по-прежнему **из корня репозитория Desk**:

```bash
python3 archive/reference/scripts/sync_scoring_weights_from_json.py
python3 archive/reference/scripts/full_regression_post_31a_38a.py
```

Рабочее описание игры — в корне репо: `propdesk_engine_final.json` и `propdesk_engine_runtime.py`.
