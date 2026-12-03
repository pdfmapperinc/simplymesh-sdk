# AI Asset Optimizer SDK

Локальный CPU-прототип анализа, консервативного ремонта и оптимизации статических 3D-ассетов. Независимый C++20 CLI и worker читают GLB, строят LOD с сохранением материала и проверяют геометрию. Blender Extension создаёт GLB-снимок выделения и загружает принятые уровни в отдельную коллекцию. Требования к продукту зафиксированы в [ТЗ v1.1](docs/specification-v1.1.md).

## Исследовательский режим v17

Стенд `research/components` позволяет проверить, какие детали многокомпонентного GLB можно упростить при сохранении контактов, UV и материала. На buterfly получен проверенный вариант 474 из 476 треугольников. Быстрый пример выводит причины решений и записывает кандидат в новый каталог. Штатная кнопка Blender использует SDK 0.6.0. [Запуск и проверка](progress/v17/code-review/reproduce.md) · [Сборка и тесты на Windows](docs/windows-first-run.md)

## Запуск в Blender на macOS ARM64

1. Установите `out/dist/assetopt-0.6.0-macos_arm64.zip` через **Preferences → Get Extensions → Install from Disk**. Если ZIP ещё не собран, команды приведены ниже.
2. Выделите статический меш в **Object Mode**. В 3D View нажмите **N → Asset Optimizer → Optimize Asset**.
3. Расширение покажет прогресс и кнопку **Cancel**. Одна фоновая копия Blender автоматически проверит внешний вид через Cycles CPU. Принятые уровни появятся в **Asset Optimizer Result**. Если выбран проверенный резервный LOD0, расширение покажет предупреждение. Изначально виден первый принятый уровень. Кнопка **Open Report** открывает JSON с проверками и причинами пропусков.

Папку результатов можно установить в настройках расширения. По умолчанию она находится рядом с сохранённым `.blend`, либо в `~/Asset Optimizer` для новой сцены. Снимок выделения и импорт используют операторы Blender в основном потоке. Вычислительная обработка выполняется в отдельном процессе.

## Сборка и тесты на Mac

Нужны Xcode/Apple Clang, Git, CMake 3.25+, Ninja и Python 3.9+ для тестов. Расширение использует Python, встроенный в Blender. Сборка vcpkg из чистого checkout получает зависимости из сети. CLI и worker после сборки работают локально.

```sh
git clone --depth 1 --branch 2026.10.16 https://github.com/microsoft/vcpkg.git .deps/vcpkg
.deps/vcpkg/bootstrap-vcpkg.sh -disableMetrics
export VCPKG_ROOT="$PWD/.deps/vcpkg"
cmake --preset mac-arm64-cpu-release
cmake --build --preset mac-arm64-cpu-release
ctest --preset mac-arm64-cpu-release
```

В текущей рабочей папке vcpkg уже подготовлен в `.deps/vcpkg`. Для Debug используйте пресет `mac-arm64-cpu-debug`. Для Windows x64 подготовлен `win-x64-cpu-release` под **x64 Native Tools Command Prompt for VS 2022**, с `bootstrap-vcpkg.bat` и `VCPKG_ROOT` на том же коммите. Результаты по платформам указаны в [матрице поддержки](docs/support-matrix.md).

```sh
python3 tools/package_extension.py \
  --blender /Applications/Blender.app/Contents/MacOS/Blender \
  --worker build/mac-arm64-cpu-release/assetopt_worker \
  --platform macos-arm64 --out out/dist

python3 tools/test_extension.py /Applications/Blender.app/Contents/MacOS/Blender \
  out/dist/assetopt-0.6.0-macos_arm64.zip
```

Тест устанавливает пакет в изолированный профиль Blender. Добавьте `--gui`, чтобы проверить модальный оператор в окне Blender.

## CLI

```sh
assetopt=./build/mac-arm64-cpu-release/assetopt
"$assetopt" version --json
"$assetopt" capabilities --json
"$assetopt" inspect input.glb
"$assetopt" intersections input.glb
"$assetopt" intersections input.glb previous-LOD0.glb
"$assetopt" validate input.glb
"$assetopt" roundtrip input.glb --out out/reference.glb
"$assetopt" optimize input.glb --preset quality --levels 1 --out out/first-run
"$assetopt" optimize input.glb --preset quality --out out/four-levels
"$assetopt" validate out/four-levels/manifest.json
"$assetopt" quality input.glb out/first-run/LOD0.glb
```

Команда `intersections` с одним GLB выводит инвентаризацию исходных контактов. Со вторым GLB она проверяет происхождение пересечений и возвращает 4 при отказе или неполном анализе. В Optimize проверка обязательна и для резерва. В 0.6.0 Scoop LOD0 прошёл с 23 454 треугольниками. WebP сохранил 2 560. Защита берёт полный каталог исключительных контактов, локально проверяет изменения и сохраняет происхождение неизменённых граней. [Отчёт v6](progress/v6/progress-v6.md)

Подготовьте родительский каталог `out/` перед запуском. Для каждого задания нужен новый путь. `optimize` возвращает 0, если выполнены все запрошенные бюджеты и визуальные проверки, 2 для частичного результата, 3 для недопустимого или неподдерживаемого входа, 4 при сбое обработки, 5 при превышении лимита ресурсов, 130 при отмене. При статусе `partial` читайте `manifest.json` и `report.json`. Манифест частичного результата всегда содержит LOD0. Проверенный резервный LOD0 получает отметку `fallback: true`, тип поверхности и причину выбора. SHA-256 связывает опубликованный файл с проверками. При отсутствии валидного LOD0 worker завершает обработку со статусом `failed` и сохраняет доступную диагностику. Операции ремонта, защищённые участки и ограничения отражены в отчёте.

В пакете сохраняются исходный снимок, `source_repaired.glb`, карта граней и углов `mapping.json` и маска изменений `repair_mask.json`. Standalone без renderer выдаёт геометрически проверенный пакет со статусом `partial` и `verification=geometry_only`. Для того же выбора кандидата, что и на кнопке Blender, запустите команду из корня проекта.

```sh
python3 tools/run_visual_job.py --worker build/mac-arm64-cpu-release/assetopt_worker \
  --blender /Applications/Blender.app/Contents/MacOS/Blender input.glb --out out/visual-run
```

Режим `assetopt diagnose input.glb --out out/trace.json --strategy baseline --ratio 0.4 --lod 0` сохраняет восемь стадий выбранного эксперимента, идентификаторы дефектных рёбер и соседние грани. Отдельный `tools/visual_qa.py` также доступен для сравнения готовых файлов. Версии протокола и политика чтения старых пакетов описаны в [контракте worker](docs/visual-contract.md).

Результат измеряется в локальных координатах примитивов и проверяется по габаритам сцены. Манифест и GLB публикуются вместе после повторного чтения GLB. Документация форматов, проверки и ограничения описаны в [архитектуре](docs/architecture.md) и [отчёте этапа](PROGRESS.md). Сравнение с Decimate и результаты Low/Medium Pilot приведены в [benchmarks/m2.md](benchmarks/m2.md).

### Проверка последовательного LOD1 на macOS

Следующая команда запускает оба этапа Cycles и записывает принятые GLB, метрики и причины отказа в новую папку. По умолчанию уровни в CLI и Blender независимы. Для эксперимента нужны визуально проверенный LOD0 и подтверждённое происхождение его граней.

```sh
python3 tools/run_visual_job.py \
  --worker build/mac-arm64-cpu-release/assetopt_worker \
  --blender /Applications/Blender.app/Contents/MacOS/Blender \
  "$(python3 tools/asset_corpus.py Scoop)" \
  --levels 2 --lod-strategy staged --out out/scoop-staged
build/mac-arm64-cpu-release/assetopt validate out/scoop-staged/manifest.json
```

Код выхода 2 у worker означает частичный результат. В частности, Scoop сохраняет подтверждённые исходные дефекты и превышает целевой бюджет. Проверенные файлы перечислены в `manifest.json`.

## Исследование реконструкции

Итерация v7 проверила два способа восстановления поверхности до упрощения. На отложенных примерах локальная триангуляция восстановила четыре дефекта. На модели Scoop ни один кандидат не прошёл допуск в качестве новой опорной поверхности. Кнопка **Optimize Asset** по-прежнему запускает SDK 0.6.0. Для работы в Blender дополнительные библиотеки не требуются. [Воспроизведение исследования](research/reconstruction/README.md) · [Измерения и визуальные сравнения](progress/v7/progress-v7.md)

Для локальных складок лаборатория v8 проверяет положительный эффект по конкретным пересечениям. На отложенном наборе прошли три из четырёх повреждённых участков. Для Scoop получена воспроизводимая карта 124 регионов и причины отказа. [Стенд и запуск](research/reconstruction/local/README.md) · [Отчёт v8](progress/v8/progress-v8.md)

В лаборатории v9 исследован прямолинейный перегиб двух плоских сторон. На отложенных примерах устранены 288 подтверждённых пар, на Scoop допуск для выбранного участка отклонён. [Запуск исследования](research/reconstruction/feature/README.md) · [Отчёт v9](progress/v9/progress-v9.md)

В v10 проверено локальное объёмное поле с неподвижным внешним контуром. Исследование включает два разрешения, контрольные полости, тонкие стенки, зазоры и 124 региона Scoop. [Стенд](research/reconstruction/volume/README.md) · [Отчёт v10](progress/v10/progress-v10.md)

## Исследовательский перенос Base Color

На macOS ARM64 отдельный CPU-стенд переносит Base Color с original на проверенный статический target, включая новую UV от xatlas. Проверенный выход — `verified.glb`. Поддержаны ограниченные профили OPAQUE и MASK. Кнопка Blender использует штатный pass-through SDK 0.6.0. Инструкция включает запуск одного опыта и полного корпуса. [Запуск v11](progress/v11/code-review/reproduce.md) · [Измерения](progress/v11/progress-v11.md)

Для воспроизведения актуального опыта с WebP используйте отдельную сборку `research/material`. На macOS ARM64 при 512² новая UV и Base Color прошли проверку. Очищенный GLB занимает 137 828 байт при 60 664 байтах у LOD0 с исходным материалом. [Запуск лаборатории v12](progress/v12/code-review/reproduce.md) · [Причина ошибки и результаты](progress/v12/reports/AO-026.md)

### Реальные текстурированные модели и линейный PBR

На четырёх компактных моделях из локального корпуса штатный SDK сохранил материал на уменьшенном LOD0 камня. Для трёх других моделей получены один проверенный резерв и два обоснованных отказа. Исследовательская команда отдельно проверяет исходную UV, xatlas и линейные Roughness/Metallic/Occlusion. Для повторного запуска на выбранных SHA, сборки лаборатории и автономной проверки архива используйте [команды v13](progress/v13/code-review/reproduce.md). [Сравнение рендеров](progress/v13/comparisons/real-renders.png)

### Атлас rock-3 на новой UV

Для macOS ARM64 исследовательский режим переносит существующие UV-острова на целое число texels и проверяет весь footprint билинейного фильтра. На ранее принятом rock-3 LOD0 получен GLB с 9476 гранями, атласом 2048² и 2 615 101 проверенным texel. Размер 3 413 568 байт, исходный pass-through LOD0 занимает 513 264 байта. Кнопка Optimize Asset использует SDK 0.6.0. Лабораторный результат воспроизводится отдельной командой из корня checkout.

```sh
sh progress/v14/code-review/reproduce-rock.sh "путь/к/rock-3.glb" out/v13/baseline/rock-3/LOD0.glb out/my-material-run
```

[Сборка и запуск](progress/v14/code-review/reproduce.md) · [Сравнение исходника и обоих принятых результатов](progress/v14/comparisons/accepted-repacks.png)

### Сравнение упрощения и первоначального ремонта

Лаборатория сравнивает SDK, Blender Decimate и upstream meshoptimizer на одном входе при бюджетах 75/50/25/10% и одинаковой QA. На синтетической плоскости SDK принял 204 из 2048 треугольников, на сфере при запросе 50% принял 4694 из 5120, Decimate прошёл с 2560. На момент v15 профессиональный корпус был пуст. Действующий корпус v16 находится в `3D Models For Tests/Models/`. [Отчёт и измерения](progress/v15/progress-v15.md) · [Команды запуска](progress/v15/code-review/reproduce.md)

### Экспериментальное упрощение v16

Для повторения sphere 5120 → 2560 используйте отдельный CMake target `placement`. Данные и команды включают внешнюю проверку после записи GLB и два независимых ракурса. Для пользовательских входов путь задаёт `TEST_ASSET_ROOT`. [Инструкция](progress/v16/code-review/reproduce.md) · [Результаты на профессиональных моделях](progress/v16/reports/corpus-classification.md)
