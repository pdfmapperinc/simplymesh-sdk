# Воспроизведение v16

**Проверка архива без моделей, Blender, Git или сети.** Запустить `python3 code-review/verify-evidence.py` из полученной папки v16. Используется стандартная библиотека Python 3.9+. Программа проверяет хеши, все сохранённые статусы и бюджеты, заново сортирует shortlist по шести ракурсам и проверяет финальные решения. По двум настоящим RGBA-кадрам она пересчитывает IoU и linear MAE, по координатам 18 треугольников — перемещения, ближайшие точки и расстояния. Глобальное покрытие всей поверхности по этим 18 примерам подтвердить нельзя.

**Исходный код.** База `c1ff05d`, заморозка `e56b568`, проверенная реализация `f676aca`. Полный diff включает исходники C++/Python, fixtures, изменения путей и этапные материалы. В чистом checkout базы можно выполнить `git apply --check /path/to/implementation.patch`; в checkout реализации — `git apply --reverse --check /path/to/implementation.patch`. Для полного повтора используются локальные пользовательские модели из TEST_ASSET_ROOT. [Патч](implementation.patch)

## Сборка и проверка сферы

Команды выполняются из корня проекта на macOS ARM64. Нужны компилятор C++20, CMake, Ninja, pinned vcpkg проекта, Blender, и Python окружение с numpy, scipy, Pillow, psutil и trimesh. Переменная ASSETOPT_BLENDER выбирает Blender для QA. SDK не зависит от Python research stack.

```sh
export VCPKG_ROOT="$PWD/.deps/vcpkg"
export TEST_ASSET_ROOT="$PWD/3D Models For Tests"
export ASSETOPT_BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
mkdir -p out
export V16_WORK="$(mktemp -d "$PWD/out/v16-repeat.XXXXXX")"
export ASSETOPT_STUDY="$V16_WORK"
export V16_BASELINES="$V16_WORK/build/baseline_study/baselines"
export V16_PLACEMENT="$V16_WORK/build/placement"
py="$PWD/.deps/research-py/bin/python"
lab=research/adaptive_geometry
for mode in release debug; do
  cmake --preset "mac-arm64-cpu-$mode" &&
  cmake --build --preset "mac-arm64-cpu-$mode" &&
  ctest --preset "mac-arm64-cpu-$mode" || exit 1
done
cmake --preset mac-arm64-cpu-debug -B build/mac-arm64-cpu-sanitized \
  '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer' \
  '-DCMAKE_EXE_LINKER_FLAGS=-fsanitize=address,undefined'
cmake --build build/mac-arm64-cpu-sanitized
ctest --test-dir build/mac-arm64-cpu-sanitized --output-on-failure
cmake -S "$lab" -B "$V16_WORK/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx"
cmake --build "$V16_WORK/build" --target placement baselines
"$py" "$lab/fixtures16.py"
"$py" "$lab/bench.py" sphere sdk,raw,attr,endpoints,update,decimate 50
"$py" "$lab/bench.py" sphere update 75
"$py" "$lab/select16.py" sphere
```

При отсутствии предыдущего рабочего GLB runner генерирует историческую сферу с проверкой SHA из v15. Итог опыта находится в `$V16_WORK/select/sphere/result.json`. Exit 4 диагностического генератора означает отказ по указанной причине. Полученный файл из cases не предназначен для публикации в коллекцию Blender.

## Полные серии

Предварительно записаны выборка, split и budgets. Для точного повтора всех **139** строк можно прочитать только комбинации имён, методов и запросов из опубликованных таблиц. Метрики вычисляются заново. Программа продолжает уже выполненную серию в том же workspace, проверяя identity входа. Для чистого повторного замера выбрать новый каталог.

```sh
mkdir -p "$V16_WORK/evidence/reports" "$V16_WORK/evidence/benchmarks" "$V16_WORK/evidence/comparisons"
"$py" "$lab/inventory.py" "$V16_WORK/evidence"
for subject in fixture "$TEST_ASSET_ROOT/Models/robot.FBX"; do
  name=fixture
  [ "$subject" = fixture ] || name=robot
  mkdir -p "$V16_WORK/fbx/$name"
  /usr/bin/time -l "$ASSETOPT_BLENDER" -b --factory-startup --python-exit-code 1 \
    --python "$lab/fbx.py" -- "$subject" "$V16_WORK/fbx/$name" >"$V16_WORK/fbx/$name/console.log" 2>&1 || exit 1
done
PYTHONPATH="$lab" "$py" - <<'PY'
import json
from pathlib import Path
from bench import case, source, WORK, visual_job
from select16 import select
root = Path("progress/v16/benchmarks")
for table in ("synthetic", "professional"):
    for name, rows in json.loads((root / (table + ".json")).read_text()).items():
        for key in rows:
            method, p = key.rsplit("-", 1)
            case(source(name), name, method, float(p) if "." in p else int(p))
        select(name)
for name, folder in (("pet_bed", "lods"), ("mauser", "lods-mauser")):
    for mode in ("independent", "staged"):
        visual_job(source(name), WORK/folder/mode, "--levels", 4, "--lod-strategy", mode)
PY
"$py" "$lab/profile16.py"
"$py" "$lab/evidence16.py" "$V16_WORK/evidence"
```

Структура mixed-case имён, права на файлы и цены конверсии влияют на доступность отдельных методов. В последовательной серии кандидатов сравниваются одинаковый original, QA и decoded validation. Для fresh-process RSS повторяются 15 заранее определённых случаев. Доступный output и статус сверяются с первой серией. Этапы native и рендеринга записаны отдельно. Исходное время включает запуск инструментов и повторное чтение данных.

## Регрессии SDK 0.6.0

Ниже команды для основных повторов. Для отдельных лабораторных material controls нужен ранее собранный CPU executable из v14. Расширение тестируется существующим установочным пакетом. Для GUI smoke требуется графический сеанс и установленный Blender соответствующей версии.

```sh
export ASSETOPT_MATERIAL="$PWD/out/v14/build/material"
export PYTHONPATH="$PWD/research/material:$PWD/research/material/real:$PWD/research/material/reliability"
"$py" research/geometry_benchmark/sdk_jobs.py ai
"$py" tests/staged_package.py "$ASSETOPT_CLI" "$V16_WORK/ai/Scoop/staged"
build/mac-arm64-cpu-release/assetopt_replay_tests out/v6/release/shell.glb
"$py" tests/visual_regression.py --worker build/mac-arm64-cpu-release/assetopt_worker \
    --blender "$ASSETOPT_BLENDER" --out "$V16_WORK/regress/webp"
"$py" - "$V16_WORK" <<'PY'
from pathlib import Path
import sys
from study import one
w = Path(sys.argv[1])
q = w / "regress/webp/result"
d = w / "variants/projected512"
d.parent.mkdir(exist_ok=True)
one(w/"regress/webp/webp.glb", q/"LOD0.glb", d, "new", 512, True, q)
PY
"$py" research/material/reliability/cleanup.py "$V16_WORK"
src="$V16_WORK/ai/rock-3/independent/source_original.glb"
for target in source_original LOD0; do
  "$py" research/material/density/replay_job.py "$src" "$V16_WORK/ai/rock-3/independent/$target.glb" \
    "$V16_WORK/repack-$target" 2048 lattice || exit 1
done
"$py" research/material/pbr/controls.py "$V16_WORK/pbr-dev"
"$py" research/material/pbr/controls.py "$V16_WORK/pbr-validation" --holdout
"$py" research/material/pbr/cleanup_test.py "$V16_WORK"
"$py" research/material/reliability/walls.py "$V16_WORK"
"$py" tools/test_extension.py "$ASSETOPT_BLENDER" out/dist/assetopt-0.6.0-macos_arm64.zip
"$py" tools/test_extension.py "$ASSETOPT_BLENDER" out/dist/assetopt-0.6.0-macos_arm64.zip --gui
```

Повторить две последние команды с Blender 4.5.17 и 5.2.0. Отрицательные weld fixtures `gap` и `layers` создаются функцией `negative` из research/geometry_benchmark/repair_jobs.py, проходят через blender_repair.py в отдельных каталогах, затем сравниваются вершины, материалы и индексы B/C/D с v15. Проверки provenance, resource limits и cancellation входят также в CTest и tests/staged_package.py. Предыдущие пространственные эксперименты по AO-026 в v16 не входят. [Регрессии и хеши](../reports/regressions.json) · [Журналы](../logs/)
