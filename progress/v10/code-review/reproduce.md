# Ограниченная объёмная реконструкция

Исследовательский профиль v10 принимает статическую позиционную сетку в одном примитиве и инстансе. Кнопка Optimize Asset использует SDK 0.6.0. Для нативных QA и построения контура требуются существующие `out/v8/scan`, `out/v9/geometry`, `out/v7/reconstruction_probe`, Release CLI и Blender 5.2. Проверенный Python находится в .deps/research-py. Команды выполняются из корня проекта. Используйте новый каталог для результатов.

```sh
set -eu
lab=research/reconstruction/volume
py=.deps/research-py/bin/python
work=out/volume-repeat
ev="$work/evidence"
mkdir -p out/v10 "$ev"/{reports,benchmarks,comparisons,logs}
mkdir -p .deps/volume-v10
curl -fLsS https://codeload.github.com/libigl/libigl/tar.gz/refs/tags/v2.6.0 -o .deps/volume-v10/libigl.tar.gz
echo '7c6ae5b94020a01df5d6d0a358592293595d8d8bf04bf42e6acc09bcd6ed012071069373a71ed6f24ce878aa79447dd189b42bc8a3a70819ef05dccc60a2cf68  .deps/volume-v10/libigl.tar.gz' | shasum -a 512 -c -
tar xzf .deps/volume-v10/libigl.tar.gz -C .deps/volume-v10
c++ -std=c++20 -O2 -DNDEBUG -fno-fast-math -ffp-contract=off \
  -I.deps/volume-v10/libigl-2.6.0/include -I.deps/feature-v9/eigen-5.0.1 \
  "$lab/field.cpp" -o out/v10/field
for split in development validation; do
    "$py" "$lab/volume_corpus.py" "$work/corpus" "$split"
    "$py" "$lab/study.py" "$work" "$split"
done
"$py" "$lab/study.py" "$work" scoop
"$py" "$lab/comparison.py" "$work" "$ev/benchmarks/matched-smooth.json"
"$py" "$lab/collect_results.py" "$work" "$ev"
"$py" "$lab/volume_plates.py" "$work" "$ev"
python3 "$lab/verify_evidence.py" "$ev"
```

Генератор fixture хранит truth и разметку отдельно. Сначала анализируется damaged GLB, создаются план и поля, затем оценщик читает oracle. В исходном эксперименте заморозка 03b0b9a предшествовала генерации validation. Все построенные кандидаты проходят нативную проверку и Cycles. Для Scoop нужен локальный snapshot v6 и карта confidence v7. Путь только для синтетики заканчивается после двух запусков study.py; отдельный corpus не требует пользовательских моделей.

Для проверки переданной папки достаточно Python 3 и команды `python3 code-review/verify-evidence.py .` из каталога отчёта. Она восстанавливает байты синтетических GLB, независимо считает телесные углы и сверяет размеры графа и фактическое покрытие. Реальный GLB требуется для повторной классификации Scoop. Штатные регрессии запускаются через `sh research/reconstruction/local/regress.sh "$work/regress" "$ev/logs"` и `python3 research/reconstruction/local/verify_release.py "$work" "$ev/reports/regressions.json"`.

Для контрольного пересчёта ширины полосы после генерации полей выполните из checkout:

```sh
.deps/research-py/bin/python research/reconstruction/volume/band_control.py "$work" "$ev/benchmarks/band-control.json"
```

Команды штатных регрессий, перечень нативных проверок и исходные каталоги перечислены в [журнале запуска](../logs/commands.txt).
