# Материалы ревью v2

Здесь собраны фрагменты изменений между проверенными SDK 0.1.0 и 0.2.0. Контекст, параметры и фактические результаты приведены в основном отчёте. [Progress Report v2](../progress-v2.md)

| Материал | Оригинальный путь | Commits |
|---|---|---|
| [Дифф нативных метрик QA](geometry-quality.diff) | `sdk/src/quality/quality.cpp` | `2e983ee684a0d1d5eb2f0f4f7597cb6ce8933719` → `c6b7dcb7ecef31d06d5d28f533bae6525c90a461` |
| [Консервативный порядок ремонта](conservative-repair-excerpt.cpp) | `sdk/src/repair/repair.cpp`, функция `repair_conservatively` | `c6b7dcb7ecef31d06d5d28f533bae6525c90a461` |
| [Интерфейс подсказки и provenance](repair-interface.hpp) | `sdk/include/assetopt/repair.hpp` | `c6b7dcb7ecef31d06d5d28f533bae6525c90a461` |

Для ревью важны ограничения patch hints, устойчивость выборочных P95/P99 и разделение встроенного Geometry QA и внешнего Visual QA. Итоговый проверенный commit итерации `28a5a4145b8f255c5b1904bbe935631870e7840b`.
