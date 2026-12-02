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

Для повторения Scoop используйте `source_repaired.glb` и `mapping.json` одного и того же проверенного задания v6. Полная последовательность экспериментов и установки прежнего расширения указана в отчёте. [Отчёт v7](../../progress/v7/progress-v7.md)
