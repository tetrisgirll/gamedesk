# BURNOUT freeze validation report

- Engine: `/root/Desk/propdesk_engine_final.json`
- OOS bands: [430000, 431000, 432000, 433000, 434000] × 100 seeds (formula: `band + i*31 + salt`)

## A. Out-of-sample BURNOUT

| band_base | clean | noisy | wrong-top1 (miss, top-5) |
|-----------|-------|-------|----------------------------|
| 430000 | 100/100 (100%) | 88/100 (88%) | LONE_WOLF×5, UNSINKABLE×4, DRIFTER×2, GUARDIAN×1 |
| 431000 | 99/100 (99%) | 91/100 (91%) | LONE_WOLF×3, GAMBLER×2, DRIFTER×2, UNSINKABLE×2 |
| 432000 | 98/100 (98%) | 88/100 (88%) | DRIFTER×4, UNSINKABLE×3, LONE_WOLF×3, GAMBLER×2 |
| 433000 | 98/100 (98%) | 87/100 (87%) | LONE_WOLF×5, UNSINKABLE×4, DRIFTER×2, GAMBLER×1, GUARDIAN×1 |
| 434000 | 98/100 (98%) | 85/100 (85%) | LONE_WOLF×10, GUARDIAN×2, DRIFTER×1, UNSINKABLE×1, GAMBLER×1 |

## B. Aggregate

- **Clean** total: 493/500 = **98.60%**
- **Noisy** total: 439/500 = **87.80%**
- **Clean** mean/min/max across bands: 98.60% / 98.00% / 100.00%
- **Noisy** mean/min/max across bands: 87.80% / 85.00% / 91.00%

### Wrong-top1 (noisy misses, all 500)

- **LONE_WOLF**: 26
- **UNSINKABLE**: 14
- **DRIFTER**: 11
- **GAMBLER**: 6
- **GUARDIAN**: 4

- DRIFTER as wrong-top1: **11** / **61** misses (18.0% of misses)

## C. Focused noisy regression (same 5×100 seeds)

| band_base | BURNOUT | DRIFTER | SHARK | CONTROL_FREAK |
|-----------|---------|---------|-------|---------------|
| 430000 | 88/100 | 80/100 | 96/100 | 96/100 |
| 431000 | 91/100 | 81/100 | 99/100 | 96/100 |
| 432000 | 88/100 | 90/100 | 95/100 | 98/100 |
| 433000 | 87/100 | 89/100 | 95/100 | 95/100 |
| 434000 | 85/100 | 84/100 | 98/100 | 97/100 |

| target | aggregate 500 |
|--------|-----------------|
| BURNOUT | 439/500 (87.80%) |
| DRIFTER | 424/500 (84.80%) |
| SHARK | 483/500 (96.60%) |
| CONTROL_FREAK | 482/500 (96.40%) |

## D. Leave-one-edge-out (200 seeds, base 435000)

- **minus 24:B**: PAT/RES −1 each (weaker vs baseline −2), SYS/DPT/ADP keep −1.
- **minus 37:D**: all traits 0 for D.
- **minus 41:C**: PAT and RES set to 0 (rest unchanged).

| variant | hits/200 |
|---------|----------|
| baseline | 167/200 (83.5%) |
| minus 24:B | 163/200 (81.5%) |
| minus 37:D | 160/200 (80.0%) |
| minus 41:C | 168/200 (84.0%) |

## E. Post-patch edge watchlist (500 noisy BURNOUT runs)

Top edges by lift (≥3 miss-runs):
- **24:A** lift=10.40 mruns=13 hruns=9
- **24:C** lift=9.00 mruns=5 hruns=4
- **15:D** lift=7.20 mruns=6 hruns=6
- **9:B** lift=6.45 mruns=26 hruns=29
- **15:A** lift=5.93 mruns=28 hruns=34
- **29:C** lift=5.89 mruns=9 hruns=11
- **15:B** lift=4.58 mruns=7 hruns=11
- **37:B** lift=4.00 mruns=5 hruns=9
- **8:A** lift=3.60 mruns=5 hruns=10
- **46:B** lift=3.41 mruns=9 hruns=19
- **42:A** lift=3.39 mruns=8 hruns=17
- **38:A** lift=3.15 mruns=7 hruns=16
- **6:B** lift=3.08 mruns=3 hruns=7
- **44:D** lift=3.08 mruns=3 hruns=7
- **29:D** lift=2.86 mruns=25 hruns=63
- **45:A** lift=2.65 mruns=7 hruns=19
- **12:D** lift=2.57 mruns=15 hruns=42
- **40:A** lift=2.48 mruns=20 hruns=58
- **12:A** lift=2.40 mruns=11 hruns=33
- **37:A** lift=2.40 mruns=7 hruns=21
- **7:B** lift=2.40 mruns=5 hruns=15
- **41:B** lift=2.40 mruns=3 hruns=9
- **24:D** lift=2.40 mruns=3 hruns=9
- **18:C** lift=2.25 mruns=5 hruns=16
- **7:C** lift=2.21 mruns=4 hruns=13
- **2:B** lift=2.06 mruns=4 hruns=14
- **16:C** lift=1.96 mruns=6 hruns=22
- **7:A** lift=1.96 mruns=3 hruns=11
- **29:B** lift=1.89 mruns=10 hruns=38
- **40:B** lift=1.89 mruns=5 hruns=19
- **38:C** lift=1.85 mruns=18 hruns=70
- **12:C** lift=1.76 mruns=11 hruns=45
- **4:A** lift=1.73 mruns=12 hruns=50
- **39:C** lift=1.69 mruns=4 hruns=17
- **29:A** lift=1.66 mruns=3 hruns=13
- **45:D** lift=1.59 mruns=15 hruns=68
- **44:C** lift=1.56 mruns=13 hruns=60
- **46:C** lift=1.53 mruns=30 hruns=141
- **9:A** lift=1.52 mruns=4 hruns=19
- **18:D** lift=1.31 mruns=14 hruns=77
- **41:C** lift=1.31 mruns=26 hruns=143
- **45:C** lift=1.28 mruns=28 hruns=157
- **37:D** lift=1.28 mruns=40 hruns=225
- **45:B** lift=1.27 mruns=3 hruns=17
- **43:B** lift=1.27 mruns=3 hruns=17
- **12:B** lift=1.26 mruns=7 hruns=40
- **14:A** lift=1.25 mruns=4 hruns=23
- **40:D** lift=1.15 mruns=4 hruns=25
- **43:C** lift=1.07 mruns=42 hruns=283
- **14:D** lift=1.07 mruns=12 hruns=81
- **38:D** lift=1.06 mruns=21 hruns=143
- **24:B** lift=1.00 mruns=22 hruns=159
- **42:D** lift=0.98 mruns=11 hruns=81
- **6:D** lift=0.98 mruns=8 hruns=59
- **6:A** lift=0.95 mruns=48 hruns=365
- **18:B** lift=0.92 mruns=19 hruns=149
- **43:D** lift=0.89 mruns=13 hruns=105
- **1:A** lift=0.85 mruns=9 hruns=76
- **46:D** lift=0.80 mruns=6 hruns=54
- **8:C** lift=0.78 mruns=5 hruns=46
- **42:B** lift=0.77 mruns=3 hruns=28
- **14:B** lift=0.76 mruns=4 hruns=38
- **42:C** lift=0.72 mruns=12 hruns=120
- **1:D** lift=0.70 mruns=18 hruns=185
- **14:C** lift=0.70 mruns=3 hruns=31
- **40:C** lift=0.68 mruns=32 hruns=337
- **8:B** lift=0.68 mruns=26 hruns=275
- **43:A** lift=0.64 mruns=3 hruns=34
- **18:A** lift=0.60 mruns=15 hruns=179
- **4:D** lift=0.51 mruns=4 hruns=56
- **9:D** lift=0.31 mruns=16 hruns=370
- **31:C** lift=0.31 mruns=4 hruns=94
- **25:A** lift=0.27 mruns=4 hruns=107
- **27:C** lift=0.25 mruns=3 hruns=86
- **32:B** lift=0.23 mruns=4 hruns=124
- **32:D** lift=0.22 mruns=3 hruns=96

Watchlist:
- **43:C**: miss_runs=42, hit_runs=283, P_miss=0.689, P_hit=0.645, lift=1.07
- **45:C**: miss_runs=28, hit_runs=157, P_miss=0.459, P_hit=0.358, lift=1.28
- **46:C**: miss_runs=30, hit_runs=141, P_miss=0.492, P_hit=0.321, lift=1.53
- **40:C**: miss_runs=32, hit_runs=337, P_miss=0.525, P_hit=0.768, lift=0.68

## F. Acceptance & verdict

- BURNOUT noisy aggregate ≥ 80%: **87.80%** → **PASS**
- Each noisy band ≥ 72%: min **85.00%** → **PASS**
- BURNOUT clean aggregate ≥ 93%: **98.60%** → **PASS**
- DRIFTER share among wrong-top1 (misses): **18.0%** → flag if dominant (heuristic **PASS**)

### Verdict: **FREEZE**

---

## G. Пояснения

### Leave-one-edge-out

После исправления загрузки JSON (`set_engine_source`) видно разделение вкладов на 200 сидах `435000+i*31`:

- **minus 37:D** (−7 hits) — наибольшая чувствительность: опция D на сцене 37 даёт ощутимый вклад в BURNOUT noisy.
- **minus 24:B** (−4 hits) — второй по величине эффект.
- **minus 41:C** (+1 hit) — на этом срезе ослабление PAT/RES у **41:C** слегка *улучшает* счёт; это не отменяет каузальный выбор ребра на полной выборке, но показывает, что вклад **41:C** не единственный драйвер и эффект сид-зависим.

Ни один из трёх ревертов не «ломает» метрику полностью — нет одного хрупкого ребра на 100%.

### Сравнение с регрессом 50×10 (ориентир)

Агрегат по 500 OOS сидам для **DRIFTER / SHARK / CONTROL_FREAK** (noisy) согласуется с масштабом полного регресса (типично ~84–97% для этих целей). Точное сравнение «−2 п.п.» к прошлому отчёту требует тех же 500 сидов в старой сборке; текущий прогон принимается как **новый референс freeze**.

### 40:C / 43–46

- **40:C**: lift **0.68** (\<1) — не выглядит как драйвер промахов относительно hit-прогонов.
- **43:C / 45:C / 46:C**: lift умеренный (1.07–1.53); **46:C** чаще на miss, но не доминирует над **LONE_WOLF** в aggregate wrong-top1.

