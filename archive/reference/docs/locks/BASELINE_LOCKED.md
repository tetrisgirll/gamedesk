# Baseline (замороженная версия)

**Идентификатор:** `baseline-2026-03-19-propdesk-lock`  
**Назначение:** единственный эталон для продакшена; **не менять** без нового baseline-документа.

## Замороженный набор файлов

| Файл | Роль |
|------|------|
| `propdesk_engine_final.json` | Основной JSON движка (веса, маршрут, пороги, тексты) |
| `scenes_engine_v4_simple.xlsx` | Лист **Scoring_Weights** синхронизирован с JSON |
| `archive/reference/scripts/sync_scoring_weights_from_json.py` | JSON → Excel |
| `archive/reference/scripts/full_regression_post_31a_38a.py` | Полный регресс (зелёный статус — по выводу скрипта; `.md`-отчёт в репо не храним) |

Указатель для команды (без копий JSON/скриптов): **`desk-clawai-src/baseline/README.md`**.

## Контрольные суммы (SHA-256)

Зафиксировано (корень `Desk`):

```
a3c8cf7d7726efa7e92b4bd33a135b46db7d00f64fc122c3180e4aaa036326b0  propdesk_engine_final.json
343c6020562bbad3d422c11e2e3051b303d5c1f6857372d5533bb2c355f94db5  scenes_engine_v4_simple.xlsx
8feeb34222016da97d75f4ab2e1f22e5df93c23498b8ae311cb1e4343664ab16  archive/reference/scripts/sync_scoring_weights_from_json.py
0fbc70c3142c7f864257070de21acbc7f3b54bc51c3d6e6f68afe0d0798071d9  archive/reference/scripts/full_regression_post_31a_38a.py
```

Обновить эту секцию после любого намеренного изменения baseline.

## Запрет без нового baseline

Не менять в этой линии:

- веса сцен  
- маршрут / branching  
- карту архетипов  
- confidence / пороги финала  
- тексты сцен и опций  

## Деплой фронта

Сервер движка (`admin-api` / Python):  
`PROPDESK_ENGINE_JSON` → путь к **`propdesk_engine_final.json`** в **корне репозитория Desk**.

Excel для редакторов: **`DESK_SCENES_XLSX`** → `scenes_engine_v4_simple.xlsx` (синк с JSON).
