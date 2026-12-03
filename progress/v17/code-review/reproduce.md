# Воспроизведение v17

## Проверка архива без установки SDK

Нужен Python 3.9 или новее. Из каталога распакованного отчёта выполните `python3 code-review/verify-evidence.py`. Проверка читает только эту папку и сверяет хеши, покрытие граней компонентами, фактически изменённые участки, выбор финалистов, метрики, контактный контрпример и одну пару исходных RGBA. В checkout доступна дополнительная команда `python3 tools/check_progress.py progress/v17`. [Манифест](../reports/digests.json)

База Git — `2a6fe06`, проверенная реализация — `5b5f8ca`. Патч охватывает всю разницу деревьев этих двух commits, включая первоначальную постановку и промежуточные материалы. Для проверки в checkout базы выполните `git apply --check /path/to/implementation.patch`. В копиях консольных журналов удалены абсолютные пользовательские пути и концевые пробелы. Манифест охватывает все файлы кроме самого манифеста и журнала итогового аудита. Исходники моделей предоставляет владелец отдельно. [Полный diff](implementation.patch)

## Запуск одного объекта на Mac

Из корня checkout. Нужны Apple Clang, CMake 3.25+, Ninja, vcpkg проекта, Blender для Cycles и Python research environment (numpy, scipy, trimesh и Pillow). Для версий используйте окружение исследовательских тестов SDK. В полном воспроизведении material-регрессий также нужны зависимости прежнего material lab. Переменная `TEST_ASSET_ROOT` указывает на каталог с тремя исходными подкаталогами.

```sh
export VCPKG_ROOT="$PWD/.deps/vcpkg"
export TEST_ASSET_ROOT="$PWD/3D Models For Tests"
export ASSETOPT_BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
cmake --preset mac-arm64-cpu-release
cmake --build --preset mac-arm64-cpu-release
mkdir -p out
dest="$(mktemp -d "$PWD/out/v17-one.XXXXXX")"
cmake -S research/components -B "$dest/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx"
cmake --build "$dest/build" --target component_study
py="$PWD/.deps/research-py/bin/python"
bin="$dest/build/component_study"
src="$TEST_ASSET_ROOT/Models/buterfly.glb"
"$py" research/components/smoke.py "$bin"
"$py" research/components/run.py "$bin" endpoint "$src" "$dest/endpoint"
cat "$dest/endpoint/result.json"
```

В ожидаемом результате `status=verified_reduction`, `triangles=474`, `changed=1`. Native-only команда пишет диагностический файл перед внешним visual QA. Принимать результат одиночного испытания можно только после проверки result.json, а выбранный вариант сравнительной серии указывает decision.json. Для модели без допустимого изменения ожидается no_change и отсутствие нового GLB.

## Полный сравнительный опыт

Команда `sh progress/v17/code-review/repeat-components.sh` выполняет из корня checkout сборку, тест, генерацию fixtures, две стратегии, повторный рендер финалистов, короткий scan metla, контроль specular и weld, три v16 placement-регрессии, а также свежие SDK и Blender baselines. Скрипт создаёт уникальный рабочий каталог в out и печатает его первой строкой. Метрики времени и sampled RSS зависят от машины. Сравнивайте исходные и кандидатные SHA, причины отказов и показатели QA. Состав корпуса и версии исходников фиксированы. [Исполняемые команды](repeat-components.sh) · [Исходные SHA](../reports/source-before.json)

## Регрессии SDK и Blender

В следующем блоке V17_WORK — абсолютный путь из первой строки скрипта. Результаты пишутся рядом с полной серией. Для исторического теста shell при первом воспроизведении создайте синтетический fixture. В каталоге out/dist должен лежать локально собранный пакет 0.6.0. Для отдельной проверки в Blender 4.5 установите ASSETOPT_BLENDER_45 в путь к установленному исполняемому файлу 4.5.17.

```sh
export VCPKG_ROOT="$PWD/.deps/vcpkg"
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
export ASSETOPT_BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
export ASSETOPT_MATERIAL="$PWD/out/v14/build/material"
py="$PWD/.deps/research-py/bin/python"
for mode in release debug; do
  cmake --preset "mac-arm64-cpu-$mode" && cmake --build --preset "mac-arm64-cpu-$mode" || exit 1
  ctest --preset "mac-arm64-cpu-$mode" --output-on-failure >"$V17_WORK/ctest-$mode.log" || exit 1
done
cmake --preset mac-arm64-cpu-debug -B build/mac-arm64-cpu-sanitized \
  '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer' \
  '-DCMAKE_EXE_LINKER_FLAGS=-fsanitize=address,undefined'
cmake --build build/mac-arm64-cpu-sanitized
ctest --test-dir build/mac-arm64-cpu-sanitized --output-on-failure >"$V17_WORK/ctest-sanitized.log"
mkdir -p out/v6/release
test -f out/v6/release/shell.glb || PYTHONPATH=tests "$py" -c 'from pathlib import Path; from intersections_test import folded; folded(Path("out/v6/release/shell.glb"),20,.00025)'
sh research/components/regress-mac.sh >"$V17_WORK/regress.log" 2>&1
"$py" tools/test_extension.py "$ASSETOPT_BLENDER_45" out/dist/assetopt-0.6.0-macos_arm64.zip >"$V17_WORK/blender45.log"
"$py" tools/test_extension.py "$ASSETOPT_BLENDER_45" out/dist/assetopt-0.6.0-macos_arm64.zip --gui >>"$V17_WORK/blender45.log"
archive="$V17_WORK/evidence"
mkdir -p "$archive/reports" "$archive/benchmarks" "$archive/comparisons"
cp progress/v17/reports/source-before.json "$archive/reports/"
"$py" research/components/collect.py "$V17_WORK" "$archive"
"$py" research/components/figures.py "$V17_WORK" "$archive" "$V17_WORK/build/component_study"
```

В новом checkout подготовьте checked-out xatlas f700c779, Eigen 5.0.1, PNG и WebP по CMakeLists.txt существующего research/material и соберите target material. ASSETOPT_MATERIAL может указывать на его новый путь. Пакет расширения собирает tools/package_extension.py. Нативные результаты Windows в архиве отсутствуют. [Инструкция Windows](../reports/windows-first-run.md) · [Логи регрессий](../logs/regress.log)
