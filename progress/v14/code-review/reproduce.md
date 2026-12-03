# Воспроизведение и границы проверки

Для отдельно полученной папки v14 достаточно Python 3.9+ со стандартной библиотекой. Запуск из любого рабочего каталога:

```sh
python3 /path/to/v14/code-review/verify-evidence.py
```

Проверка заново вычисляет bilinear RGBA грани 4113, классификацию 49 лучей, стоимость двух GLB, метрики трёх пар исходных framebuffer, ожидаемые RGBA каждого покрытого texel синтетического острова и 256 реальных landmarks из отдельных строк source/output. Полный проход по 2 615 101 taps каждого реального файла требует локальных GLB. Их SHA, компактные свидетели и методы проверки приведены в [сертификатах](../benchmarks/repack.json). [Полный Git diff](implementation.patch) относится к 8d99e44..d0a00a9, включает исходный план и промежуточные записи, применим поверх v13. Алгоритм и пределы заморожены на 3d87ca4. Последующий commit дополняет только измерения, сбор свидетельств и воспроизводимый запуск.

## Полный повтор rock-3

Из корня d0a00a9 с установленными per-project зависимостями и локальными файлами владельца. ARM64 macOS, Python с NumPy/SciPy/Pillow, xatlas f700c779, Eigen 5.0.1, libpng 1.6.50, WebP 1.6.0, gltf-validator 2.0.0-dev.3.10, Blender 5.2 и CPU SDK. Нужны новый выходной каталог и несколько GiB временного места для растров. Фазы исполняются последовательно.

```sh
export VCPKG_ROOT="$PWD/.deps/vcpkg"
for config in release debug sanitized; do
  cmake --build "build/mac-arm64-cpu-$config"
  ctest --test-dir "build/mac-arm64-cpu-$config" --output-on-failure
done
lab=research/material
py="$PWD/.deps/research-py/bin/python"
export PYTHONPATH="$PWD/$lab:$PWD/$lab/real:$PWD/$lab/reliability"
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
export ASSETOPT_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
cmake -S "$lab" -B out/v14/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx;/opt/homebrew"
cmake --build out/v14/build --target material
export ASSETOPT_MATERIAL="$PWD/out/v14/build/material"
src=$(find 'Test AI glb models/Textures models/rock - 3' -name '*.glb')
lod=out/v13/baseline/rock-3/LOD0.glb
sh progress/v14/code-review/reproduce-rock.sh "$src" "$lod" out/v14-review-repeat
```

Сценарий сначала проверяет SHA обеих геометрий. При отсутствии ранее принятого LOD0 потребуется весь v13 baseline package rock-3 с manifest, исходным snapshot и report. Сценарий повторяет E512/1024/2048, трассирует все 49 проблемных texels, строит исходный и LOD REPACK, повторяет проверки до и после dependency cleanup и затем исследует снижение разрешения. Принятый GLB находится в `out/v14-review-repeat/repack-LOD0/cleanup/verified.glb`. Выходные GLB в stage могут быть отвергнуты поздней QA, включая файлы с названием candidate. [Фактический вывод полного повтора](../logs/archive-replay.log)

## Дополнительные опыты

```sh
work=$(mktemp -d "$PWD/out/v14-lab.XXXXXX")
"$py" "$lab/pbr/controls.py" "$work/pbr-dev"
"$py" "$lab/pbr/controls.py" "$work/pbr-validation" --holdout
"$py" "$lab/pbr/cleanup_test.py" "$work"
"$py" "$lab/density/controls.py" "$work" "$ASSETOPT_MATERIAL" "$src"
"$py" "$lab/density/transforms.py" "$src" "$work/rock-flat.glb"
# Раскладка 1024, растр 1024, radius 3, pack padding 3
"$py" "$lab/density/trial.py" "$src" "$lod" "$work/E-repack1024" 1024 1024 3 3
"$py" "$lab/density/analyze.py" "$src" "$lod" "$work/E-repack1024" "$work/E-repack1024/qa.json"
```

Стоимость cleanup на отклонённых E измерялась отдельным скриптом `PYTHONPATH="$PWD/$lab/density:$PYTHONPATH" "$py" progress/v14/code-review/diagnostic-cost.py "$src" "$lod" out/v14/rock "$work/clean-cost"`. Повторная проверка сравнивает 66 332 probes и active image bytes с родителем.

Для C использовать source в обеих позициях, для E сохранять target LOD. Для fixed использовать layout=512 и размер растра 512/1024/2048. Для E512 повторить radius=1/3/6 при pack padding=3. Параметры каждого из 12 запусков сохранены в [лестнице](../benchmarks/resolution-ladder.json). Один отложенный rock-4 задан SHA и путём в [плане](../reports/holdout-selection.json). На нём команды trial и analyze повторяются в exact new 512/2048 fixed, 2048 lattice с одинаковым исходным и целевым GLB. Для bounded lattice veto ожидается ошибка placer и отсутствует кандидат. Синтетический 2048 контроль отмены требует именно исходный development GLB для рабочего задания.

Внешний renderer использует Chrome и Node. Для повторения четырёх групп:

```sh
npm install --prefix "$work/renderer" --no-audit --no-fund --save-exact babylonjs@8.38.0 babylonjs-loaders@8.38.0 puppeteer-core@24.32.0
"$py" "$lab/real/renderer_assets.py" "$work/renderer"
for name in signed positive axis uniform; do
  for mode in normative after opposite ignore; do
    "$py" "$lab/density/transforms.py" "$work/renderer/$name.glb" "$work/renderer/$name-$mode.glb" "$mode"
  done
done
node "$lab/density/babylon.cjs" "$work/renderer" "$work/babylon" signed signed-normative signed-after signed-opposite signed-ignore positive positive-normative positive-after positive-opposite positive-ignore axis axis-normative axis-after axis-opposite axis-ignore uniform uniform-normative uniform-after uniform-opposite uniform-ignore
```

Production Scoop проверялся `tools/run_visual_job.py --worker WORKER --blender BLENDER SCOOP --levels 2 --out NEW_DIR` в independent и `--lod-strategy staged`. Затем `python3 tests/staged_package.py CLI STAGED_DIR`. Для WebP — `python3 tests/visual_regression.py --worker WORKER --blender BLENDER --out NEW_DIR`. Для двух Blender — `python3 tools/test_extension.py BLENDER EXISTING_ZIP` в фоне и с `--gui`. Для строгой лабораторной сборки — `ASSETOPT_BUILD_DIR=out/v14/strict sh research/material/build.sh release`, затем debug и sanitized, реальный cast в каждой конфигурации с одними и теми же планами ORM и lattice. PBR development, validation, cleanup и два rig сохраняют команды из лаборатории v13. Логи, число тестов и хеши всех трёх конфигураций приложены. [Регрессии](../reports/regressions.json) · [Журналы](../logs/)

Компактные изображения rock-3 созданы из разрешённой выборки. Source GLB, целые исходные изображения, зависимости и бинарные файлы в архив не входят. Сравнения Cycles выполнены при 256² и содержат шесть основных и два отложенных вида. Маски имеют зелёный EXACT, синий PROJECTED, оранжевый AMBIGUOUS, розовый UNMAPPED, серо-фиолетовый padding, красный overlap и тёмный outside. Heatmap краснеет при max 0,08 по семи probes грани. Превью уменьшены, метрики рассчитаны на оригинальных числах.
