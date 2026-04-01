# Скрипты

Запускать из **корня репозитория Desk** (`python3 archive/reference/scripts/<name>.py`), если в файле не указано иное.

| Скрипт | Назначение |
|--------|------------|
| `sync_scoring_weights_from_json.py` | Канон JSON → Excel: **Scoring_Weights**, **Short_Master**, **Scenes_Master** (существующие строки по id перезаписываются из JSON; `DESK_SYNC_NO_OVERWRITE=1` — только дописывать новые). После `apply_drifter_pack_v3.py` или правок сцен в JSON — запустить этот скрипт. |
| `full_regression_post_31a_38a.py` | Полный регресс baseline-пакета (зелёный статус по выводу) |
| `apply_drifter_pack_v3.py` | Влить сцены из `packs/drifter/drifter_scene_pack_v3_final.json` в движок |
| `sync_engine_scenes_from_pack.py` | Только замена сцен в JSON из пакета (без маршрута) |
| `drifter_pass_report.py`, `drifter_ablation_matrix.py`, `drifter_routing_weights_micro_ablation.py` | Отчёты DRIFTER (пишут `.md` в корень при запуске) |
| `narrow_audit_drifter_pack_v3.py` | Узкий аудит DRIFTER-пакета |
| `burnout_applied_weight_package.json` + `burnout_audit.py`, `burnout_narrow_route_audit.py` | Канон весов BURNOUT и аудиты |
| `burnout_comprehensive_audit.py` | BURNOUT: oracle (фикс. маршрут) / full clean / full noisy + buckets, drift-primary, 43–46 |
| `burnout_edge_attribution.py` | Таблица lift / wrong-top1 по рёбрам (noisy→BURNOUT, 100 сидов) |
| `burnout_freeze_validation.py` | OOS 5×100, aggregate, focused DRIFTER/SHARK/CF, LOEO, watchlist → `archive/reference/docs/audits/BURNOUT_FREEZE_REPORT.md` |
