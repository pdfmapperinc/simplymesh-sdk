# Первое сравнение с Blender Decimate

Актуальный этап ремонта описан в [отчёте M2](m2.md). Ниже сохранены исходные измерения M1.

Стенд 2 декабря 2026 года. Apple M2 Max, 32 GiB, macOS 15.6.1, нативный Release и Blender 5.2.0 LTS. Для каждого входа сделаны три запуска. Для Decimate выбран коэффициент, соответствующий фактическому числу треугольников нативного LOD0. Обе сетки проверены тем же независимым анализатором, включая поверхность, UV, нормали и открытые границы.

| Вход | Метод | Треугольники | P95 расстояния / диагональ | Граничные рёбра | Проверка прототипа |
|---|---|---:|---:|---:|---|
| Curved Checker, 8 192 | CPU/meshoptimizer | 3 276 | 0.00003130 | 256 | Пройдена |
| Curved Checker, 8 192 | Blender Decimate | 3 275 | 0.00001864 | 99 | Изменились граничные рёбра |
| BoomBox, 6 036 | CPU/meshoptimizer | 4 226 | 0.00024620 | 194 | Пройдена, бюджет не достигнут |
| BoomBox, 6 036 | Blender Decimate | 4 226 | 0.00007309 | 526 | Изменились граничные рёбра и состав потоков атрибутов |

Decimate дал меньшую геометрическую ошибку p95 при сопоставимом бюджете на обоих входах. Нативный путь прошёл строгую проверку сохранения открытой границы, а исходные потоки атрибутов и PBR-ресурсы сверены после экспорта. Эти результаты описывают два ассета. Проверки внешнего вида по изображениям ещё не реализованы.

Для Curved Checker дополнительно проверены доли треугольников 0.3999, 0.55, 0.70, 0.85, 0.95 и 1.0. Среди этих значений Decimate прошёл те же проверки при 1.0, без сокращения. Ошибки p95 и максимум измеряются выборкой.

CLI на Curved Checker занял 21.34 мс медианного времени процесса, включая чтение, упрощение, QA и повторное чтение результата. Вычисление модификатора Decimate внутри Blender заняло 7.12 мс. Точное время запуска и экспорта Blender записано в JSON. Эти длительности относятся к разным участкам работы.

## Воспроизведение

```sh
mkdir -p out
python3 benchmarks/compare.py \
  --cli build/mac-arm64-cpu-release/assetopt \
  --blender /Applications/Blender.app/Contents/MacOS/Blender \
  --out out/benchmark-repeat --scan-quality
```

Для второго входа передайте `--input PATH_TO_BoomBox.glb`. BoomBox опубликован Microsoft под CC0 в Khronos glTF Sample Assets. В тесте использован [BoomBox.glb из коммита e124e8d](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea/Models/BoomBox/glTF-Binary/BoomBox.glb). Модель и результаты проверки хранятся локально вне Git.

Папки результатов текущего прогона находятся в `out/benchmark-final/` и `out/benchmark-boombox/`. Исходный JSON сравнений включает фактические метрики, измерения времени, версию сборки и необработанные результаты проверок.

## Сравнение 0.3.0

Из корня проекта запустите `python3 benchmarks/v3_comparison.py --cli build/mac-arm64-cpu-release/assetopt --blender /Applications/Blender.app/Contents/MacOS/Blender --package out/v3/verified/scoop --out out/repeat-decimate`. Обе цели для Decimate вычисляются из фактического пакета. Входом служит тот же repaired reference. Утилита `benchmarks/glb_layout.py` раскладывает размер GLB по категориям байтов. [Данные v3](../progress/v3/progress-v3.md#13-benchmark-results)

## Кандидаты и измерение силуэта в 0.4.0

[Сравнение v3/v4](../progress/v4/progress-v4.md#13-benchmark-results) включает полезные LOD, фактические бюджеты, причины отклонений и время. Запуск `benchmarks/visual_sampling.py` через Blender Python указан в отчёте. Он использует синтетические проекции и сохранённый alpha исторического Fish.

## Пересечения в 0.5.0

`benchmarks/intersection_cost.py` запускает каждый вход в трёх отдельных процессах, измеряет время BVH, broad/narrow, память индекса и максимум RSS процесса. Сравнение native Optimize чередует два бинарника при одинаковом бюджете. [Числа, ограничения и команды](../progress/v5/progress-v5.md)
