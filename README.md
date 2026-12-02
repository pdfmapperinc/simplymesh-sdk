# AI Asset Optimizer SDK

Локальный CPU-прототип анализа, консервативного ремонта и оптимизации статических 3D-ассетов. Независимый C++20 CLI и worker читают GLB, строят LOD с сохранением материала и проверяют геометрию. Blender Extension создаёт GLB-снимок выделения и загружает принятые уровни в отдельную коллекцию. Требования к продукту зафиксированы в [ТЗ v1.1](docs/specification-v1.1.md).

## Запуск в Blender на macOS ARM64

1. Установите `out/dist/assetopt-0.2.0-macos_arm64.zip` через **Preferences → Get Extensions → Install from Disk**. Если ZIP ещё не собран, команды приведены ниже.
2. Выделите статический меш в **Object Mode**. В 3D View нажмите **N → Asset Optimizer → Optimize Asset**.
3. Расширение покажет прогресс и кнопку **Cancel**. Принятые уровни появятся в **Asset Optimizer Result**. Изначально виден первый принятый уровень. Кнопка **Open Report** открывает JSON с проверками и причинами пропусков.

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
  out/dist/assetopt-0.2.0-macos_arm64.zip
```

Тест устанавливает пакет в изолированный профиль Blender. Добавьте `--gui`, чтобы проверить модальный оператор в окне Blender.

## CLI

```sh
assetopt=./build/mac-arm64-cpu-release/assetopt
"$assetopt" version --json
"$assetopt" capabilities --json
"$assetopt" inspect input.glb
"$assetopt" validate input.glb
"$assetopt" roundtrip input.glb --out out/reference.glb
"$assetopt" optimize input.glb --preset quality --levels 1 --out out/first-run
"$assetopt" optimize input.glb --preset quality --out out/four-levels
"$assetopt" validate out/four-levels/manifest.json
"$assetopt" quality input.glb out/first-run/LOD0.glb
```

Подготовьте родительский каталог `out/` перед запуском. Для каждого задания нужен новый путь. `optimize` возвращает 0, если выполнены все запрошенные бюджеты, 2 для частичного результата, 3 для недопустимого или неподдерживаемого входа, 4 при сбое обработки, 130 при отмене. При статусе `partial` читайте `manifest.json` и `report.json`. Манифест частичного результата всегда содержит LOD0. Когда исходная совместимая поверхность используется как LOD0, уровень получает отметку `fallback: true`. При отсутствии валидного LOD0 worker завершает обработку со статусом `failed` и сохраняет доступную диагностику. Операции ремонта, защищённые участки и ограничения отражены в отчёте.

В пакете сохраняются исходный снимок, `source_repaired.glb`, карта граней и углов `mapping.json` и маска изменений `repair_mask.json`. Для визуального сравнения используйте отдельный запуск Blender.

```sh
python3 tools/visual_qa.py \
  --blender /Applications/Blender.app/Contents/MacOS/Blender \
  --source out/first-run/source_original.glb \
  --reference out/first-run/source_repaired.glb \
  --candidate out/first-run/LOD0.glb --out out/first-run-visual --gate
```

`--gate` возвращает 2 при отклонении хотя бы одного сравнения. Основной C++ worker выполняет собственные геометрические и структурные проверки. Внешний рендер запускается отдельным инструментом.

Результат измеряется в локальных координатах примитивов и проверяется по габаритам сцены. Манифест и GLB публикуются вместе после повторного чтения GLB. Документация форматов, проверки и ограничения описаны в [архитектуре](docs/architecture.md) и [отчёте этапа](PROGRESS.md). Сравнение с Decimate и результаты Low/Medium Pilot приведены в [benchmarks/m2.md](benchmarks/m2.md).
