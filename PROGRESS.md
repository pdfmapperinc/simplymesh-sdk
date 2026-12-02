# Отчёт M0 и первого среза M1

**2 декабря 2026 года.** В проекте создан локальный Git и собран нативный CPU-прототип. На macOS ARM64 прошли Debug, Release и проверка расширения в Blender. Windows x64 остаётся целью M1. Рабочий процесс GitHub Actions подготовлен и проверен синтаксически. Для фактического запуска Windows нужен Windows runner или GitHub remote.

## Реализовано

- `CMakeLists.txt`, `CMakePresets.json`, `vcpkg.json`, `cmake/`, `.github/workflows/native.yml`. Пять основных build targets, пресеты ARM64 и x64, фиксированный vcpkg и зависимости, нативная матрица CI.
- `sdk/include/assetopt/`, `sdk/src/`, `cli/`, `worker/`. SceneAsset с отдельными индексами топологии и угловых атрибутов, GLB import/export, CPU/meshoptimizer, независимая BVH-проверка, отчёт, атомарная публикация, команды `version`, `capabilities`, `inspect`, `validate`, `optimize`, `roundtrip` и `quality`.
- `blender_addon/`, `tools/package_extension.py`, `tools/test_extension.py`. ZIP расширения с worker, кнопка, JSONL-прогресс, Cancel, импорт результата в отдельную коллекцию и ссылка на отчёт. Установленный Blender использует встроенный Python.
- `schemas/`, `tests/`, `benchmarks/`, `tools/validate_glb.cjs`, `tools/validate_reports.py`. Схемы, генерируемые тестовые меши, сравнение с Decimate и внешняя валидация.
- `README.md`, `AGENTS.md`, `ROADMAP.md`, `docs/`, `THIRD_PARTY_NOTICES.md`. В `docs/specification-v1.1.md` находится проверенная через `cmp` копия входного ТЗ.

## Выполненные проверки

| Команда или набор | Результат |
|---|---|
| `.deps/vcpkg/bootstrap-vcpkg.sh -disableMetrics` и нативные CMake presets | Зависимости собраны для ARM64. Для проверок установлены actionlint через Homebrew и валидаторы в `.deps/`. Установок Blender, CMake и Ninja в системные каталоги для этого этапа не потребовалось |
| `cmake --build --preset mac-arm64-cpu-{debug,release}`, `ctest --preset mac-arm64-cpu-{debug,release}` поочерёдно | `core` и `cli_roundtrip_lods` прошли в каждой конфигурации |
| ASan + UBSan с отдельной Debug-сборкой и `ctest --test-dir build/mac-arm64-cpu-sanitized` | Обе тестовые группы прошли |
| `python3 tools/test_extension.py BLENDER ZIP` и повтор с `--gui` | Blender 4.5.17 и 5.2.0 LTS. Установка ZIP в изолированный профиль, snapshot, worker, импорт четырёх LOD, сохранение исходного объекта, активного выделения и transform, отмена в фоновом тесте и из GUI |
| `node tools/validate_glb.cjs .deps/glb-validator FILES...` | Khronos glTF Validator 2.0.0-dev.3.10. Ноль ошибок и предупреждений на восьми проверенных GLB |
| `.deps/qa/bin/python tools/validate_reports.py PACKAGE... --events EVENTS` | JSON Schema draft 2020-12. Прошли четырёхуровневый пакет, три частичных пакета Meshy и поток JSONL |
| `actionlint`, `otool -L`, `xcrun vtool -show-build`, `codesign --verify` | CI синтаксически валиден. Worker связан с системными библиотеками. Бинарник ARM64 с deployment target 14.0 и действующей локальной подписью |
| `python3 benchmarks/compare.py --cli CLI --blender BLENDER --out OUT --scan-quality` | Matched-budget сравнение на Curved Checker и BoomBox. Скан одинаковых ограничений качества выполнен для Curved Checker |

Тесты покрывают GLB roundtrip со швом и отрицательным масштабом, сохранение текстур и двух материалов, квантованный вход, отказ на ошибочных индексах и смещениях, четыре независимых LOD, частичный результат с заморозкой существующего дефекта, Unicode-пути и отмену. Данные теста, журналы и JSON в текущем checkout находятся в `out/verification/`.

Текстурированный Curved Checker дал **8 192 → 3 276 → 2 048 → 984 → 410** треугольников. На плоской сетке вырожденные кандидаты отклонялись независимой проверкой. Материалы и встроенные изображения проходят точное сравнение после экспорта.

## Корпус пользователя

Проверены 12 GLB из `Test AI glb models/`. SHA-256 каждого входа до и после одинаков. 11 входов прочитаны. Три дали хотя бы один принятый уровень, восемь получили `partial` с пустым списком LOD. Все три принятых пакета также имеют статус `partial` из-за существующей топологии или пропущенных бюджетов.

| Модель | Исходные треугольники | Принятые уровни |
|---|---:|---|
| Woodshed 1 | 30 764 | LOD0 26 150 |
| Fish-drying rack | 30 226 | LOD0 29 864 |
| Ships 2 | 30 831 | LOD0 30 461, LOD1 30 369 |

Большинство входов из этого корпуса содержит геометрию без встроенных материалов и текстур. `alcove` содержит `KHR_texture_transform` и `EXT_texture_webp` и отклонён на preflight. Потоки `KHR_mesh_quantization` поддержаны для остальных квантованных входов. Детали находятся в `out/meshy-v2/summary.json` и в индивидуальных отчётах. Типичные причины отказа кандидатов включают новые non-manifold рёбра, изменение границы и превышение локальной ошибки.

## Открыто

Windows x64 и macOS 14 ещё требуют нативной проверки. Нативный GUI на macOS сейчас проверен на синтетическом текстурированном входе. Автоматический ремонт, проверка рендеров, способность безопасно обработать большинство текущих Meshy-ассетов, поддержка их WebP/texture transforms и релизная поставка остаются вне выполненного среза. Подробные границы этапа приведены в [архитектуре](docs/architecture.md). Команды запуска приведены в [README](README.md).
