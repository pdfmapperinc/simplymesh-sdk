# Восстановление прямолинейного перегиба

Лаборатория P04 принимает один позиционный треугольный примитив. Испытана на macOS ARM64. Внешние тестовые файлы используются для чтения. Восемь проекций Cycles и повторный импорт GLB входят в принятие каждого построенного кандидата. Оракул доступен оценщику после сохранения предложения. Для каждого нового набора нужны отдельный рабочий каталог и место для снимков Blender.

## Подготовка

Из корня checkout подготовьте нативную Release-сборку SDK, v7 probe, Python venv и сканер из лабораторий `research/reconstruction` и `research/reconstruction/local`. Стенд использует `out/v7/reconstruction_probe`, `out/v8/scan`, Blender 5.2 в /Applications и локальные заголовки CGAL 6.2.1, Boost 1.92 и Eigen 5.0.1. Для Scoop нужны сохранённая reference 0.6.0 в `out/v6/release/staged` и версионированные confidence/region карты. Синтетические первые два этапа работают отдельно от пользовательского корпуса.

```sh
lab=research/reconstruction/feature
py=.deps/research-py/bin/python
work=out/v9-repeat
ev="$work/evidence"
mkdir -p out/v9 "$ev"/{reports,benchmarks,comparisons,logs}
c++ -std=c++20 -O2 -DNDEBUG -fno-fast-math -ffp-contract=off \
  -I.deps/feature-v9/eigen-5.0.1 -I.deps/reconstruction-v7/CGAL-6.2.1/include \
  -I.deps/reconstruction-v7/boost/1.92.0_1/include \
  -I/opt/homebrew/opt/gmp/include -I/opt/homebrew/opt/mpfr/include \
  "$lab/geometry.cpp" -L/opt/homebrew/opt/gmp/lib -lgmp \
  -L/opt/homebrew/opt/mpfr/lib -lmpfr -o out/v9/geometry
"$py" "$lab/feature_corpus.py" "$work/corpus" development
"$py" "$lab/run.py" "$work" development
"$py" "$lab/controller.py" "$work" "$ev/reports/controller.json"
"$py" "$lab/feature_corpus.py" "$work/corpus" validation
"$py" "$lab/run.py" "$work" validation
"$py" "$lab/scoop.py" "$work"
"$py" "$lab/collect.py" "$work" "$ev"
"$py" "$lab/plates.py" "$work" "$ev/comparisons"
sh research/reconstruction/local/regress.sh "$work/regress" "$ev/logs"
python3 research/reconstruction/local/verify_release.py "$work" "$ev/reports/regressions.json"
```

В исходном эксперименте алгоритм и development заморожены в `c430b74` до генерации validation. При воспроизведении исходные синтетические данные генерируются заново. `run.py --geometry-only` существует для разработки и всегда оставляет кандидат без статуса принятия. Время и память зависят от стенда. Для чтения независимого отчёта достаточно передаваемой папки v9. Для новых экспериментов на реальном ассете нужны локальные входы владельца и подготовленные снимки v6.

## Автономная проверка папки отчёта

Из каталога v9 выполните `python3 code-review/verify-evidence.py`. Стандартной библиотеки Python достаточно для восстановления 24 исходных эталонов, 24 повреждённых файлов и 10 результатов по архивным JSON и проверки SHA-256. Скрипт также сверяет разбиение множества граней, сохранённые SHA отрицательных контролей и размеры графа конфликтов. Повтор native intersection и Cycles требует описанного выше стенда.
