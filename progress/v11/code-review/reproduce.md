# Воспроизведение и граница публикации

Для чтения закрытой папки достаточно Python 3.9+ со стандартной библиотекой. Запустите из корня репозитория `python3 progress/v11/code-review/verify-evidence.py`. В отдельной копии папки `v11` запустите `python3 code-review/verify-evidence.py` из неё. Проверяются две реконструированные синтетические GLB SHA, исходный texel и цвет, число пикселей каждого состояния, переходы padding, примеры соответствий, синие/неоднозначные/неизвестные области, контрольные суммы приложений. Для повторения native, geometry и Cycles нужен checkout. Выборка SHA-256 и пикселей сама по себе не повторяет рендер.

На проверенном Mac нужны конфигурации SDK mac-arm64-cpu-release/debug/sanitized по README проекта, Homebrew libpng 1.6.50 и webp 1.6.0, Eigen 5.0.1 в .deps/feature-v9/eigen-5.0.1, Python лаборатории с numpy==1.26.4 scipy==1.13.1 trimesh==4.6.13 pillow==11.3.0 и Blender 5.2.0 в /Applications. При отсутствии Eigen используйте release archive 5.0.1 с SHA-512 из отчёта о лицензиях. При отсутствии xatlas:

```sh
mkdir -p .deps/material-v11
git clone https://github.com/jpcy/xatlas.git .deps/material-v11/xatlas
git -C .deps/material-v11/xatlas checkout --detach f700c7790aaa030e794b52ba7791a05c085faf0c
sh research/material/build.sh
```

Для новой серии из корня репозитория. Рабочий каталог должен быть новым. Код 2 у штатного worker допускает partial с принятым LOD0. Study дополнительно проверяет manifest, тип и SHA LOD.

```sh
set -eu
lab=research/material
py=.deps/research-py/bin/python
work=$(mktemp -d "$PWD/out/material-repeat.XXXXXX")
worker=build/mac-arm64-cpu-release/assetopt_worker
blender=/Applications/Blender.app/Contents/MacOS/Blender
python3 tests/visual_regression.py --worker "$worker" --blender "$blender" --out "$work/regress/webp"
for split in development validation; do
    "$py" "$lab/fixtures.py" "$work/corpus" "$split"
    case "$split" in development) job=dev-lod ;; validation) job=val-lod ;; esac
    status=0
    python3 tools/run_visual_job.py --worker "$worker" --blender "$blender" "$work/corpus/$split/optimized-source.glb" --out "$work/$job" --levels 1 || status=$?
    case "$status" in 0|2) ;; *) exit "$status" ;; esac
    "$py" "$lab/study.py" "$work" "$split"
    "$py" "$lab/controls.py" "$work" "$split"
done
"$py" "$lab/interrupt_test.py" "$work"
"$py" "$lab/audit.py" "$work"
"$py" "$lab/seam_control.py" "$work/closed-seam"
"$py" "$lab/evidence.py" "$work" "$work/evidence"
python3 "$lab/verify_evidence.py" "$work/evidence"
```

Нативная команда `out/v11/material cast SOURCE TARGET PLAN FRESH_DIRECTORY` создаёт staging. Код возврата 4 сохраняет диагностику отказа в mapping, 2 сообщает ошибку входа, лимит или отмену. Успешный staging требует отдельной полной QA. Обязательные поля JSON плана — source_sha, target_sha, size, strategy (reuse или new). Для другой геометрии нужен project. Для отмены используется cancel_file или файл cancel внутри staging. Полный проверенный результат имеет имя verified.glb в каталоге эксперимента, а при отказе остаётся result.json с причинами. Для отдельного запуска на подготовленной выборке используйте `--case B` либо `--case C` у study.py. CLI probe принимает JSON-массив запросов id/bary либо id/point/radius/ray. Отключение Python asserts несовместимо с проверкой. Проверенные файлы реализации и тестов приведены в [патче](implementation.patch). Архитектура, литература и причины отказов изложены в [контракте](../reports/material-contract.md) и [правилах QA](../reports/material-qa.md).
