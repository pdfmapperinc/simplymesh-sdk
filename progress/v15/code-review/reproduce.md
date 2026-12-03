# Воспроизведение v15

Для проверки переданной папки нужны Python 3.9+ и стандартная библиотека. Запуск `python3 code-review/verify-evidence.py` из v15 проверяет SHA, 60 сравнений, 36 независимых измерений, контрольные PNG, зазоры, ориентацию и bilinear footprint. Команда из checkout — `python3 tools/check_progress.py progress/v15`. Полный повтор работает с локальными GLB владельца вне архива.

## Native SDK и исследовательские адаптеры

Рабочие команды выполнены на macOS ARM64 из корня checkout с установленными зависимостями проекта. Повтор использует отдельный каталог вывода. `.deps/research-py/bin/python` содержит NumPy, SciPy, Pillow и trimesh. Для material replay требуется существующая лабораторная сборка material из v14. Параметры операторов получены из RNA установленного Blender. [RNA](../logs/operator-rna.log) · [Upstream API meshoptimizer 1.3](https://github.com/zeux/meshoptimizer/blob/v1.3/src/meshoptimizer.h)

```sh
export VCPKG_ROOT="$PWD/.deps/vcpkg"
for c in release debug sanitized; do
  cmake --build "build/mac-arm64-cpu-$c" &&
  ctest --test-dir "build/mac-arm64-cpu-$c" --output-on-failure || exit 1
done
export ASSETOPT_STUDY="$(mktemp -d "$PWD/out/v15-review.XXXXXX")"
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
export ASSETOPT_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
export ASSETOPT_MATERIAL="$PWD/out/v14/build/material"
export PYTHONPATH="$PWD/research/material:$PWD/research/material/real:$PWD/research/material/reliability"
py="$PWD/.deps/research-py/bin/python"
lab=research/geometry_benchmark
measure=research/material/density/measure.py
cmake -S "$lab" -B "$ASSETOPT_STUDY/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx"
cmake --build "$ASSETOPT_STUDY/build" --target baselines lineage
cp "$ASSETOPT_STUDY/build/baselines" "$ASSETOPT_STUDY/baselines"
"$py" "$lab/sdk_jobs.py" clean
"$py" "$lab/compare.py" plane relief sphere
mkdir -p "$ASSETOPT_STUDY/resources"
for name in plane relief sphere; do
  for method in sdk decimate raw; do
    for pct in 75 50 25 10; do
      "$py" "$measure" "$ASSETOPT_STUDY/resources/$name-$method-$pct.json" "$py" "$lab/repeat.py" "$name" "$method" "$pct" || exit 1
    done
  done
done
```

В исходном опыте плоскость и рельеф были запущены первыми, замкнутая сфера добавлена после диагностики границы. При заполненном владельцем clean corpus инвентаризация сохраняет SHA и останавливает автоматический полный обход. Экспорт в тестах не изменяет originals. Код 2 worker означает partial и требует проверки manifest, код 4 может означать отсутствие допустимого результата. Baselines используют общий native reader/writer и один renderer 256². На raw выставлены flags 0 и target_error 1. Время генератора и общее время с QA приведены отдельно.

## Аудит A–E и опыт по casting

```sh
"$py" "$lab/sdk_jobs.py" ai
"$py" "$lab/repair_jobs.py"
"$py" "$lab/units.py"
"$py" "$lab/downstream.py"
"$py" "$lab/repair_metrics.py"
"$py" "$lab/admission.py"
src="$ASSETOPT_STUDY/ai/rock-3/independent/source_original.glb"
lod="$ASSETOPT_STUDY/ai/rock-3/independent/LOD0.glb"
mkdir "$ASSETOPT_STUDY/provenance"
sh progress/v14/code-review/reproduce-rock.sh "$src" "$lod" "$ASSETOPT_STUDY/material"
"$ASSETOPT_STUDY/build/lineage" "$src" 9477 "$ASSETOPT_STUDY/provenance/replay.glb" "$ASSETOPT_STUDY/provenance/corners.u32"
cmp "$lod" "$ASSETOPT_STUDY/provenance/replay.glb"
for mode in A B C; do
  "$py" "$measure" "$ASSETOPT_STUDY/provenance/$mode-tree.json" "$py" "$lab/provenance.py" "$mode" || exit 1
done
```

Нужны именно Scoop Low, rock-3 и bottle-3 из текстурированного подраздела. P04 читает зафиксированные маски v7/8 по SHA. `staged` дополнительно проверен командой `python3 tests/staged_package.py "$ASSETOPT_CLI" "$ASSETOPT_STUDY/ai/Scoop/staged"`. Визуальный WebP-повтор — `python3 tests/visual_regression.py --worker build/mac-arm64-cpu-release/assetopt_worker --blender "$ASSETOPT_BLENDER" --out "$ASSETOPT_STUDY/regress/webp"`. Shell контроль использовал `build/mac-arm64-cpu-release/assetopt_replay_tests out/v6/release/shell.glb`.

Для фонового и модального теста запускали `python3 tools/test_extension.py BLENDER out/dist/assetopt-0.6.0-macos_arm64.zip` с каждым из Blender 4.5.17 и 5.2.0, затем с флагом `--gui` в графическом сеансе. Использовался существующий ZIP. Для PBR выполнены `research/material/pbr/controls.py "$ASSETOPT_STUDY/pbr-dev"`, вторая серия с каталогом pbr-validation и `--holdout`, затем `pbr/cleanup_test.py "$ASSETOPT_STUDY"`. Для тонких стенок используется `"$py" research/material/reliability/walls.py "$ASSETOPT_STUDY"`. Один WebP projected512 воспроизводится следующим вызовом существующего API после создания источника и принятого WebP LOD0.

```sh
"$py" - "$ASSETOPT_STUDY" <<'PY'
from pathlib import Path
import sys
from study import one
w=Path(sys.argv[1])
job=w/"regress/webp/result"
dest=w/"variants/projected512"
dest.parent.mkdir(exist_ok=True)
one(w/"regress/webp/webp.glb",job/"LOD0.glb",dest,"new",512,True,job)
PY
"$py" research/material/reliability/cleanup.py "$ASSETOPT_STUDY"
python3 progress/v15/code-review/collect-decoded.py "$ASSETOPT_CLI" "$ASSETOPT_STUDY" "$ASSETOPT_STUDY/decoded.json"
```

Измерения, SHA, фактические результаты CTest и Blender приложены. [Регрессии](../reports/regressions.json) · [Журналы](../logs/)

Патч охватывает коммиты `fc238b9..0e01389`, включая первый план и обе проверяемые стадии реализации. Для проверки относительно исходной базы в чистом checkout — `git apply --check /path/to/implementation.patch`. На commit реализации — `git apply --reverse --check /path/to/implementation.patch`. Автономный verifier работает и без Git или этих зависимостей.