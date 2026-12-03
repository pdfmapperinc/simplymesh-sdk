# Независимое воспроизведение v12

Архив проверяется автономно Python 3.9+ стандартной библиотеки. Из папки v12 запустите `python3 code-review/verify-evidence.py`. Проверка заново строит синтетический original GLB, сверяет хеши, вручную декодирует PNG, повторяет взвешивание taps, подсчёт масок и применение числовых порогов к приложенным результатам. Отдельная команда `python3 code-review/make-webp.py /tmp/assetopt-example.glb` создаёт этот исходник в новом файле. Приложенный [полный diff](implementation.patch) построен командой `git diff --full-index a8041a4 d750125 -- research/material`. Вся реализация, включая oracle tests и cleanup, находится в этом diff. Отчётный commit хранится отдельно.

### Новый эксперимент в checkout

Проверенный стенд использует macOS ARM64, CMake/Ninja, SDK 0.6.0 с vcpkg manifest, Python 3.9.6 с NumPy 1.26.4, SciPy 1.13.1, trimesh 4.6.13, Pillow 11.3.0. Для isolated research target нужны Eigen 5.0.1, clean xatlas f700c7790aaa030e794b52ba7791a05c085faf0c, libpng 1.6.50 и libwebp 1.6.0; native Blender и Node с Khronos gltf-validator 2.0.0-dev.3.10 для внешней проверки. На рабочем Mac зависимости уже подготовлены. Переменная ASSETOPT_GLTF_VALIDATOR допускает абсолютный путь к другому установленному экземпляру этого же модуля. Ни одна команда не требует копирования частного корпуса. Из корня проекта в обычной оболочке:

```sh
set -eu
py=.deps/research-py/bin/python
lab=research/material
suite=$lab/reliability
work=$(mktemp -d "$PWD/out/v12-repeat.XXXXXX")
export ASSETOPT_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
cmake -S "$lab" -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx;/opt/homebrew"
cmake --build "$work/build" --target material
export ASSETOPT_MATERIAL="$work/build/material"
python3 tests/visual_regression.py --worker build/mac-arm64-cpu-release/assetopt_worker --blender "$ASSETOPT_BLENDER" --out "$work/regress/webp"
"$py" "$suite/analytic.py" "$work/landmarks" "$ASSETOPT_MATERIAL"
"$py" "$suite/analytic.py" "$work/holdout" "$ASSETOPT_MATERIAL" --holdout
"$py" "$suite/ab.py" "$work"
"$py" "$suite/admission.py" "$work/admission"
"$py" "$suite/walls.py" "$work"
"$py" "$suite/resolution.py" "$work"
"$py" "$suite/cleanup.py" "$work"
python3 -c 'import json,sys;from pathlib import Path;print(json.loads((Path(sys.argv[1])/"cleanup/result.json").read_text())["cost"])' "$work"
```

Проверенные файлы появляются как `$work/variants/projected512/verified.glb` и `$work/cleanup/verified.glb`. На этом стенде ожидаемые SHA-256 strict CMake начинаются на bc413308 и e6c72d5e. Исторический freeze использовал отдельную компиляцию xatlas с другими FP-флагами, поэтому его B и C имеют свои идентификаторы. На другом компиляторе проверяйте полные A–F и размеры по факту. Параметры geom gates, quality, projection и разрешения зафиксированы в планах. Отказ stage сам по себе не является опубликованной моделью.

### Диагностика UV и рендера

```sh
"$ASSETOPT_BLENDER" -b --factory-startup -P "$suite/blender_probe.py" -- "$work/unlit" "baseline=$work/ab/baseline.glb" "png=$work/ab/png.glb" "flat_ccw=$work/ab/flat_ccw.glb" "flat_opposite=$work/ab/flat_opposite.glb" "fixed512=$work/variants/projected512/verified.glb"
"$py" "$suite/filter_control.py" generate "$work/filter"
"$ASSETOPT_BLENDER" -b --factory-startup -P "$suite/blender_probe.py" -- "$work/filter/current" "image=$work/filter/image.glb" "linear_reference=$work/filter/linear_reference.glb" "encoded_reference=$work/filter/encoded_reference.glb"
```

Повторить последнюю команду с исполняемым файлом Blender 4.5.17 и новым каталогом `$work/filter/lts`, затем `"$py" "$suite/filter_control.py" collect "$work/filter"`. Полный standard Visual QA вызывается из resolution/cleanup и включает пары original, target и atlas. Trace принимает массив объектов с id target face и тремя barycentric weights. Например для точки перехода используйте веса из [samples.json](../reports/samples.json). Команда `"$ASSETOPT_MATERIAL" trace "$work/regress/webp/webp.glb" "$work/regress/webp/result/LOD0.glb" requests.json` возвращает в том числе исходную грань и преобразованные UV.

Для проверки лимитов на реальном WebP с native release:

```sh
python3 progress/v12/code-review/check-limits.py "$ASSETOPT_MATERIAL" "$work/regress/webp/webp.glb" "$work/regress/webp/result/LOD0.glb"
```

### Исторический отказ и проверки SDK

Для исторического теста нужны и код v11, и его прежний Python oracle. На том же Mac можно извлечь только каталог лаборатории из родительского commit в отдельное место, построить старый native из прежних исходников и использовать текущие неизменённые release libraries SDK. Следующие команды выполняются из корня; запись под `$work`:

```sh
mkdir "$work/old"
git archive a8041a4 research/material tests | tar -x -C "$work/old"
sed "s#^lab=research/material#lab=\"\$ASSETOPT_OLD_LAB\"#;s#^out=out/v11#out=\"\$ASSETOPT_OLD_OUT\"#" "$work/old/research/material/build.sh" > "$work/build-old.sh"
export ASSETOPT_OLD_LAB="$work/old/research/material" ASSETOPT_OLD_OUT="$work/old-bin"
sh "$work/build-old.sh" release
"$py" "$suite/analytic.py" "$work/legacy-probes" "$work/old-bin/material" --legacy
```

Для полного исторического повтора из этого дерева `study.py` v11 ожидает бинарник по локальному `out/v11/material` и `tools/visual_qa.py` относительно cwd. В независимом scratch checkout обеспечьте эти пути, SDK release CLI, дерево tools/blender_headless/tests и доступ к тому же synthetic `regress/webp`, затем запустите `study.py WORK validation --case webp`. Старый прогон должен выставить оба veto.

Для SDK из корня выполнены `cmake --build --preset mac-arm64-cpu-release`, `ctest --preset mac-arm64-cpu-release` и соответствующий debug preset. Итоговый повтор на уже сконфигурированных деревьях использовал `cmake --build build/mac-arm64-cpu-release` и `ctest --test-dir build/mac-arm64-cpu-release --output-on-failure` (аналогично debug). Для отдельной инструментированной конфигурации использованы `cmake --build build/mac-arm64-cpu-sanitized` и `ctest --test-dir build/mac-arm64-cpu-sanitized --output-on-failure`. Для лабораторных версий также `ASSETOPT_BUILD_DIR=out/v12/strict sh research/material/build.sh debug` и вариант `sanitized`; передавались один source/target и один 512² план. Для пакетных GUI/background тестов нужен установленный Blender. В штатном регрессионном опыте Scoop использовались команды `tools/run_visual_job.py` и ранее зафиксированные independent/staged настройки. Их результаты отделены от синтетических проверок материала. [Журналы](../logs/) · [Регрессии SDK](../reports/sdk-regressions.json)
