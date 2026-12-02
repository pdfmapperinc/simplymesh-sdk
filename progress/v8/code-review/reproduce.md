# Локальная реконструкция P04

Исследование v8 предназначено для позиционного меша с одним инстансом и одним треугольным примитивом. Генератор получает повреждённую геометрию, полную карту пересечений и, для Scoop, сохранённые карты v6/v7. Эталон и авторские маски использует отдельная оценка. Выход принадлежит исследовательской лаборатории. Рабочая кнопка Blender использует SDK 0.6.0.

## Воспроизведение на проверенном Mac

Команды выполняются из корня checkout. Требуются исследовательский venv и CGAL probe из README в research/reconstruction, нативная Release сборка SDK, Blender 5.2, архивный локальный snapshot Scoop и сохранённая синтетическая апертура v7. Стенд проверен с Apple clang 17, CGAL 6.2.1 и NumPy 1.26.4. Для повторения используйте новый рабочий каталог и новую папку доказательств. Ни одна команда ниже не пишет в закрытый отчёт.

```sh
work=out/v8-repeat
evidence="$work/evidence"
lab=research/reconstruction/local
py=.deps/research-py/bin/python
cli=build/mac-arm64-cpu-release/assetopt
probe=out/v7/reconstruction_probe
blender=/Applications/Blender.app/Contents/MacOS/Blender
mkdir -p "$work" "$evidence"/{reports,benchmarks,comparisons,logs}
c++ -std=c++20 -O2 -Isdk/include -Ibuild/mac-arm64-cpu-release/vcpkg_installed/arm64-osx/include "$lab/scan.cpp" build/mac-arm64-cpu-release/libassetopt_core.a -o "$work/scan"
run_local() {
    script=$1
    shift
    "$py" "$lab/$script" --work "$work" --scan "$work/scan" --probe "$probe" --cli "$cli" "$@"
}
for split in development validation; do
    "$py" "$lab/fixtures.py" "$work/corpus" "$split"
    run_local experiment.py "$split"
done
run_local evidence_tests.py "$evidence/reports/counterexamples.json"
run_local scoop.py --ref out/v6/release/staged --confidence progress/v7/reports/scoop-confidence.json --blender "$blender"
for name in flat_fold curved_fold excise_patch; do
    case_dir="$work/runs/validation/$name"
    region=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["attempts"][0]["region"])' "$case_dir/result.json")
    truth="$work/corpus/validation/$name/oracle/truth.glb"
    python3 tools/visual_qa.py --source "$truth" --reference "$truth" --candidate "$case_dir/$region/candidate.glb" --blender "$blender" --out "$case_dir/cycles"
done
run_local review.py --archive "$evidence"
python3 "$lab/check_results.py" "$evidence"
sh "$lab/regress.sh" "$work/regress" "$evidence/logs"
python3 "$lab/verify_release.py" "$work" "$evidence/reports/regressions.json"
```

В первой оценке development выполнялся до коммита a15b635, validation сгенерирована и открыта после него. Скрипт повторения предназначен для проверки уже замороженных результатов. Построение нового кандидата для Scoop запрещается при ненадёжной границе. Распечатанные временные и ресурсные показатели зависят от стенда. Процесс Windows требует отдельного нативного прогона.

Для проверки 4.5.17 использовались тот же ZIP и два вызова test_extension.py (без флага и с --gui), с executable Blender.app/Contents/MacOS/Blender из .deps/blender-4.5/blender-4.5.17-macos-arm64.dmg. Образ смонтирован с hdiutil attach -readonly -nobrowse во временную точку, после тестов отсоединён командой hdiutil detach.
