# Лаборатория P04

Исследовательский стенд работает отдельно от SDK 0.6.0. CLI и расширение Blender собираются из корня прежними командами. Лаборатория принимает только один позиционный треугольный примитив; для реального эксперимента используется сохраняющий размещение snapshot Scoop v6. Обработка текстур, UV и нескольких инстансов в адаптере отсутствует.

## Воспроизведение на macOS ARM64

Команды выполняются из корня репозитория. Настройте `VCPKG_ROOT` по основному README и соберите нативный Release SDK. Для Python использовалась 3.9.6. CGAL должен быть доступен только для локальной исследовательской сборки. Проверенный релиз — 6.2.1, Boost 1.92.0 (заголовки), GMP 6.3.0, MPFR 4.2.2. Архив CGAL и точные зависимости описаны в отчёте v7. Для запуска на Windows требуется отдельная нативная проверка.

```sh
mkdir -p out/v7
python3 -m venv .deps/research-py
.deps/research-py/bin/python -m pip install -r research/reconstruction/requirements.txt
c++ -std=c++20 -O2 -DNDEBUG -fno-fast-math -ffp-contract=off \
  -I.deps/reconstruction-v7/CGAL-6.2.1/include -I.deps/reconstruction-v7/boost/1.92.0_1/include \
  -I/opt/homebrew/opt/gmp/include -I/opt/homebrew/opt/mpfr/include \
  research/reconstruction/probe.cpp -L/opt/homebrew/opt/gmp/lib -lgmp \
  -L/opt/homebrew/opt/mpfr/lib -lmpfr -o out/v7/reconstruction_probe
c++ -std=c++20 -O2 -Isdk/include -Ibuild/mac-arm64-cpu-release/vcpkg_installed/arm64-osx/include \
  research/reconstruction/audit.cpp build/mac-arm64-cpu-release/libassetopt_core.a -o out/v7/lineage_audit
py=.deps/research-py/bin/python
cli=build/mac-arm64-cpu-release/assetopt
probe=out/v7/reconstruction_probe
"$py" research/reconstruction/corpus.py out/v7/corpus
for split in development validation; do
  "$py" research/reconstruction/run_corpus.py out/v7/corpus out/v7/experiments --split "$split" --probe "$probe" --cli "$cli"
done
```

Итог каждой комбинации находится в `evaluation.json`. Для отдельного случая добавьте `--one mug patch`. Вход генератора кандидата — только `input.glb`, параметры метода и, для Scoop, существующая карта v6. `oracle/` содержит ground truth и разметку только для оценщика. Параметр feature включается отдельно для дополнительного эксперимента. При настоящем использовании CGAL правовой режим поставки нужно согласовать до интеграции с SDK. В архиве исследования и расширении отсутствуют библиотеки и бинарники CGAL.

Для повторения Scoop используйте `source_repaired.glb` и `mapping.json` одного и того же проверенного задания v6. Полная последовательность экспериментов и установки прежнего расширения указана в отчёте. [Отчёт v7](../progress-v7.md)


## Источник зависимостей

Исходный архив CGAL 6.2.1 загружен из официального release, SHA-256 b6be77c60765a8456335de991eeaf6ffec55256984e4a9ecc6a97c37bbfe85bf. В эксперименте для Boost использованы заголовки из распакованной бутылки Homebrew 1.92.0_1. Исходный SDK уже имел настроенный vcpkg и три native build trees. Версии и результат otool сохранены в журнале. Исследовательский код можно восстановить из diff относительно 19244bb или взять checkout 551e658. [Исходный архив CGAL](https://github.com/CGAL/cgal/releases/download/v6.2.1/CGAL-6.2.1.tar.xz) · [Toolchain](../logs/toolchain.log)

## Реальный Low и ресурсные измерения

Ниже команды для отдельного повторного запуска в новом рабочем каталоге внутри checkout. Переменные py, cli и probe устанавливаются в первом блоке. Структура каталогов corpus и experiments должна лежать в том же work, который принимает summarize. Для нового прогона задайте этот каталог также в командах генерации корпуса выше. Оригинальный прогон использовал out/v7. Архивные доказательства читаются только для сверки, новые сохраняются отдельно. У Scoop использованы source_original.glb, source_repaired.glb, protection.json и mapping.json одного и того же задания v6. Копия ZIP 0.6.0 и локальные пользовательские входы доступны на стенде владельца. Для повторения только синтетики они не нужны.

```sh
work=out/v7-repeat
evidence="$work/evidence"
ref=out/v6/release/staged
blender=/Applications/Blender.app/Contents/MacOS/Blender
worker=build/mac-arm64-cpu-release/assetopt_worker
mkdir -p "$evidence"/{reports,benchmarks,logs,comparisons}
cp progress/v7/reports/baseline-sha.json "$evidence/reports/"
"$py" research/reconstruction/corpus.py "$work/corpus"
for split in development validation; do
  "$py" research/reconstruction/run_corpus.py "$work/corpus" "$work/experiments" --split "$split" --probe "$probe" --cli "$cli"
done
for case_name in sphere_face mug near_parts; do
  "$py" research/reconstruction/run_corpus.py "$work/corpus" "$work/experiments" --split development --one "$case_name" feature --probe "$probe" --cli "$cli"
done
for method in patch coarse fine tight feature; do
  dest="$work/scoop/$method"
  /usr/bin/time -l "$py" research/reconstruction/reconstruct.py "$ref/source_repaired.glb" "$dest" "$method" --probe "$probe" --inventory "$ref/protection.json" 2>"$evidence/logs/scoop-$method.log"
  mode=generated
  if [ "$method" = patch ]; then mode=prefix; fi
  out/v7/lineage_audit "$ref/source_original.glb" "$ref/source_repaired.glb" "$ref/mapping.json" "$dest/candidate.glb" "$mode" >"$dest/intersections.json"
  "$cli" quality "$ref/source_repaired.glb" "$dest/candidate.glb" >"$dest/quality.json"
done
python3 tools/visual_qa.py --blender "$blender" --source "$ref/source_original.glb" --reference "$ref/source_repaired.glb" --size 256 --candidate "$work/scoop/patch/candidate.glb" --candidate "$work/scoop/coarse/candidate.glb" --candidate "$work/scoop/fine/candidate.glb" --candidate "$work/scoop/tight/candidate.glb" --out "$work/scoop-visual"
python3 tools/visual_qa.py --blender "$blender" --source "$ref/source_original.glb" --reference "$ref/source_repaired.glb" --size 256 --candidate "$work/scoop/feature/candidate.glb" --out "$work/scoop-feature-visual"
"$py" research/reconstruction/summarize.py "$work" "$evidence" --reference "$ref" --cli "$cli"
```

## Регрессии SDK и независимые проверки

Каждое рабочее задание использует новую папку публикации. Ожидаемый exit code для независимого и staged заданий Scoop с двумя запрошенными уровнями — 2 (partial). Принятые LOD и причина частичного результата находятся в report.json. Для проверки Blender 4.5.17 использовался executable из смонтированного read-only DMG. Для каждой версии выполнялись background и GUI.

```sh
for config in release debug sanitized; do
  cmake --build "build/mac-arm64-cpu-$config"
  ctest --test-dir "build/mac-arm64-cpu-$config" --output-on-failure
done
scoop="Test AI glb models/Low level/Scoop/meshy-2026-11-30T16-09-31-033Z.glb"
mkdir -p "$work/regress"
for strategy in independent staged; do
  status_code=0
  python3 tools/run_visual_job.py --worker "$worker" --blender "$blender" "$scoop" --levels 2 --lod-strategy "$strategy" --out "$work/regress/$strategy" || status_code=$?
  test "$status_code" = 2 || exit 1
done
python3 tests/staged_package.py "$cli" "$work/regress/staged"
python3 tests/visual_regression.py --worker "$worker" --blender "$blender" --out "$work/regress/webp"
build/mac-arm64-cpu-release/assetopt_replay_tests out/v6/release/shell.glb
python3 tools/test_extension.py "$blender" out/dist/assetopt-0.6.0-macos_arm64.zip
python3 tools/test_extension.py "$blender" out/dist/assetopt-0.6.0-macos_arm64.zip --gui
"$py" research/reconstruction/verify.py "$work" "$evidence" --cli "$cli"
"$py" research/reconstruction/figures.py "$work" "$evidence"
python3 tools/check_progress.py progress/v7
```

Для двоичного сравнения используются исходные входы и ZIP стенда v6. Синтетический корпус автономен. Рендеры Cycles требуют локальной установки Blender. Время и пиковая память зависят от хоста.
