# Воспроизведение v13

В отдельной копии папки v13 достаточно Python 3.9+ со стандартной библиотекой. Запуск из любой директории — `python3 /path/to/v13/code-review/verify-evidence.py`. Скрипт сверяет manifest, исходные SHA до/после, ошибки 256 probes, решения для 16 вариантов и пять ветвей выбора стратегии, раздельные linear gates, аналитически пересчитывает каналы 40 пикселей PNG, сверяет независимый renderer и регрессии. Из пяти 512² PNG заново выводятся количества всех correspondence-состояний; из сырых кадров двух WebGL-тестов пересчитываются покрытие, число изменённых пикселей и среднее RGB8. Локальная проверка оригинальных GLB и новые рендеры требуют отдельно предоставленного корпуса. [Полный Git diff от c20b06f до aa66407, включая промежуточные записи](implementation.patch)

## Сборка и рабочий каталог

Из корня checkout `aa66407` на проверенном Mac. Нужны закреплённые vcpkg dependencies SDK, xatlas f700c779, Eigen 5.0.1, libpng 1.6.50, libwebp 1.6.0; Python с numpy, scipy и Pillow; установленный Blender и модуль gltf-validator 2.0.0-dev.3.10 в локальных lab dependencies. Сценарий владельца даёт код 2 при проверенном partial и 4 при failed. Для повторов каждый runner использует **новый** каталог. Архив оригинального прогона служит входом для сравнения.

```sh
set -eu
export VCPKG_ROOT="$PWD/.deps/vcpkg"
for config in release debug sanitized; do
  cmake --build "build/mac-arm64-cpu-$config"
  ctest --test-dir "build/mac-arm64-cpu-$config" --output-on-failure
done
lab=research/material
py=.deps/research-py/bin/python
work=$(mktemp -d "$PWD/out/v13-repeat.XXXXXX")
export PYTHONPATH="$PWD/$lab:$PWD/$lab/reliability"
export ASSETOPT_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
cmake -S "$lab" -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx;/opt/homebrew"
cmake --build "$work/build" --target material
export ASSETOPT_MATERIAL="$work/build/material"
source_models='Test AI glb models/Textures models'
archive="$work/archive"
mkdir -p "$archive/reports" "$archive/benchmarks" "$archive/comparisons"
cp progress/v13/reports/selection.json "$archive/reports/"
"$py" "$lab/real/inventory.py" "$source_models" "$archive/reports/corpus-inventory.json" "$archive/benchmarks/corpus-summary.csv"
for split in development validation; do
  "$py" "$lab/real/pilot.py" baseline "$archive/reports/selection.json" "$source_models" "$work" --split "$split"
  "$py" "$lab/real/pilot.py" cast "$archive/reports/selection.json" "$source_models" "$work" --split "$split"
done
"$py" "$lab/real/assessment.py" "$source_models" "$work" "$archive/reports/selection.json"
"$py" "$lab/real/profile.py" "$source_models" "$work" "$archive"
"$py" "$lab/pbr/controls.py" "$work/pbr-dev"
"$py" "$lab/pbr/controls.py" "$work/pbr-validation" --holdout
"$py" "$lab/pbr/cleanup_test.py" "$work"
```

## Независимый renderer и производные изображения

Нужны Chrome с WebGL2, node и npm. Для загрузки двух публичных наборов и npm достаточно сети при подготовке. Web-сервер слушает loopback, каталог содержит только публичные и синтетические assets. Параметр CHROME может задать путь к исполняемому файлу. WebGL запущен через программный SwiftShader.

```sh
mkdir "$work/renderer"
npm install --prefix "$work/renderer" --no-audit --no-fund --save-exact three@0.180.0 puppeteer-core@24.32.0
"$py" "$lab/real/renderer_assets.py" "$work/renderer"
node "$lab/real/renderer.cjs" "$work/renderer" "$work/renderer-final" TextureTransformTest/TextureTransformTest.gltf TextureTransformMultiTest/TextureTransformMultiTest.gltf signed.glb axis.glb uniform.glb positive.glb
"$py" "$lab/real/evidence.py" "$source_models" "$work" "$archive"
"$py" "$lab/real/plates.py" "$source_models" "$work" "$archive"
"$py" progress/v13/code-review/export-witnesses.py "$work" "$archive"
```

На стенде основной каталог — `out/v13`. Принятый реальный результат находится в `baseline/rock-3/LOD0.glb`, очищенный синтетический — `pbr-cleanup/verified.glb`. Диагностики находятся только в `cast/*/*/stage/diagnostic-only.glb`. Для навигации по визуальным результатам см. [сравнения](../comparisons/).

## Регрессии, запущенные в этой итерации

Production Scoop — `python3 tools/run_visual_job.py --worker build/mac-arm64-cpu-release/assetopt_worker --blender "$ASSETOPT_BLENDER" "$scoop" --out "$work/regress/independent" --levels 2`, повтор с отдельным `--out` и `--lod-strategy staged`. В качестве scoop нужен разрешённый владельцем прежний Low Level GLB, SHA записан в [регрессиях](../reports/regressions.json). Проверка staged — `python3 tests/staged_package.py "$ASSETOPT_CLI" "$work/regress/staged"`. WebP — `python3 tests/visual_regression.py --worker build/mac-arm64-cpu-release/assetopt_worker --blender "$ASSETOPT_BLENDER" --out "$work/regress/webp"`; старые atlas и очистка — `research/material/reliability/resolution.py` и `cleanup.py` с аргументом work. В v13 проверенный 512² план также повторён напрямую через `study.one` и сравнение SHA. Thin sheets — `"$py" "$lab/reliability/walls.py" "$work"`, формулы — `analytic.py FRESH_DIR "$ASSETOPT_MATERIAL" --holdout`. Жёсткий отказ до начала работы и отмена — `progress/v12/code-review/check-limits.py` и `research/material/interrupt_test.py`; tamper, cube, nearest/override и Shell Guard имеют результаты в [журналах](../logs/) и [сводке](../reports/regressions.json).

Проверка формата на каждом выбранном original, опубликованном LOD0 и 512² диагностическом GLB выполнена командой `node research/material/reliability/validate.cjs FILE.glb`. [Результаты для 11 файлов](../reports/real-gltf-validator.json)

Лабораторные бинарники отдельно собраны `ASSETOPT_BUILD_DIR=out/v13/strict sh research/material/build.sh release` и тем же скриптом для debug/sanitized. Команда `material cast SOURCE TARGET PLAN FRESH_DIR` на одном holdout дала тот же digest кандидата во всех трёх конфигурациях. Для Blender применялся существующий SDK ZIP и `python3 tools/test_extension.py BLENDER ZIP` с повтором `--gui` на 4.5.17 и 5.2.0. Параметры, времена и завершение зафиксированы в [логах](../logs/).

## Происхождение иллюстраций

Реальные рендеры и уменьшенные до 160² текстурные миниатюры получены локально из разрешённой выборки. Цвета correspondence — зелёный EXACT, синий PROJECTED, оранжевый AMBIGUOUS, розовый UNMAPPED, серо-фиолетовый padding, красный overlap, тёмный outside. В UV-схеме золотым выделены открытые границы и видимые разрывы координат; точный счётчик использует исходные углы. Дифференциальные изображения визуализируют отличие, пороги применяются к числам из декодированных GLB и masked linear RGB.

Для независимой иллюстрации выполнены новые unlit-рендеры и компоновка, включая варианты преобразований. TextureTransformTest © 2018 Microsoft, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). TextureTransformMultiTest © 2020 Analytical Graphics, Inc., автор Ed Mackey, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Источники и фиксированная ревизия приведены в [заметке об интероперабельности](../reports/issues.md).

Проверка всего архива выполнена на чистой копии Git index. В рабочей папке владельца в исторических v1–v10 есть игнорируемые Finder .DS_Store; валидатор всего дерева сообщает их как служебные файлы. Для текущей итерации непосредственно в этом checkout проходит `python3 tools/check_progress.py progress/v13`.
