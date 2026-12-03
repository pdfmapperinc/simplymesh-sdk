# AI Asset Optimizer SDK — Progress Report v14

## 0. Метаданные отчёта

IN_PROGRESS. SDK 0.6.0, M5/P08–P09. main, база 8d99e44251b47969c152a8c7efc36d76103f734d, 2026-12-02. Codex на базе GPT-6, точный вариант и reasoning effort NOT_RECORDED.

# ЧАСТЬ I. ПОСТАВЛЕННАЯ ЗАДАЧА

## 1. Оригинальный текст задания

~~~~text
# SimplyMesh SDK — Iteration v14
## Adaptive Atlas Density & Real-World Casting Reliability

Продолжай разработку существующего AI Asset Optimizer SDK согласно оригинальному техническому заданию v1.1.

Текущая production-версия SDK: 0.6.0.

Коммит реализации v13: `aa66407`.

Коммит отчёта v13: `8d99e44`.

Изучи AGENTS.md, ROADMAP.md, оригинальное ТЗ, progress/v13/progress-v13.md и следующие материалы:

- progress/v13/reports/issues.md
- progress/v13/reports/material-readiness.md
- progress/v13/reports/material-qa.json
- progress/v13/reports/renderer.json
- progress/v13/benchmarks/resolution.json
- progress/v13/benchmarks/real-world.json
- progress/v13/code-review/implementation.patch

Создай новую инженерную итерацию:

```
progress/v14/
    progress-v14.md
    comparisons/
    benchmarks/
    reports/
    logs/
    code-review/
```

Сохрани полный оригинальный текст задания в progress-v14.md.

Соблюдай все ранее утверждённые правила технической отчётности.

# 1. Главная цель итерации

Установить причины отказа переноса Base Color на новую UV-развёртку реальных AI-моделей.

Исследовать эффективную плотность текстуры, сохранение маленьких UV-островов, rasterization, padding, filtering и надёжность пространственных соответствий.

Главный практический ориентир — получить хотя бы один реальный текстурированный GLB с новой UV, прошедший все действующие Material QA, Geometry QA и Visual QA.

Приоритет AO-026.

AO-012 и AO-027 также остаются открытыми.

Не ослабляй действующие Quality Gates.

Не начинай полноценный Normal Map Baking в данной итерации.

# 2. Результаты независимого технического ревью v13

Независимый консультант изучил технический отчёт, исходный патч и машинные отчёты, а также успешно запустил verify-evidence.py.

Подтверждены 80 контрольных сумм, 26 source identities, 256 source probes, 16 реальных material vetoes, три PBR holdout и 40 контрольных ORM values.

Реальный корпус:

- 26 GLB.
- 7553–16186 треугольников.
- Медиана 10508 треугольников.
- 1–224 connected components по структурному инвентарю.
- Все модели имеют одну активную embedded WebP 2048².
- Все материалы OPAQUE, double-sided.
- Metallic Factor = 0.
- Roughness Factor = 1.
- Активные ORM и Normal textures отсутствуют.

Корпус находится в:

`Test AI glb models/Textures models/`

Штатный SDK:

| Модель | Original | LOD0 | Статус |
|---|---:|---:|---|
| rock-3 | 10530 | 9476 | partial optimized |
| bottle-3 | 10101 | 10101 | partial fallback |
| stump | 7553 | — | failed |
| carpet-1 | 10739 | — | failed |

Все 16 real-world atlas attempts отклонены.

Не интерпретируй сохранение исходных материалов как подтверждение успешной перепроекции.

# 3. Зафиксируй rock-3 как основной development asset

Baseline:

- Original: 10530 треугольников.
- Original GLB: 461632 байта.
- Source SHA-256: 3cbe5b5b97b3772b8696453ee1fcebe7f78551c518a42692fe4ea9fc2f0f6e4f.
- Принятый LOD0: 9476 треугольников.
- LOD0 GLB: 513264 байта.
- Target SHA-256: dcec7fc3b73a93232295bd71df0654acfa57bb5604b5a548ad3649c5fc015645.
- Исходная активная WebP: 299638 байт.
- LOD0 с новой UV и diagnostic atlas 512²: 921980 байт.
- Новая активная PNG: 383127 байт.
- Неактивная исходная WebP внутри diagnostic GLB: 299638 байт.
- Pass-through LOD0: 5542 render vertices.
- Reprojected target: 5647 render vertices.

В исходной геометрии rock-3 зарегистрировано 15 confirmed exceptional pairs, включая три proper intersections.

Не объявляй принятый LOD0 полностью свободным от исходных дефектов.

Зафиксируй обе геометрии и не изменяй их в основных material experiments.

Не повторяй геометрическое упрощение без необходимости.

# 4. Воспроизведение отказа rock-3

Для optimized512 в v13 зафиксированы:

- 151067 PROJECTED texels.
- 6 AMBIGUOUS.
- 43 UNMAPPED.
- 0 empty charts.
- 0 overlap texels.
- 7 subpixel faces.
- Local max linear RGB = 0,346067.
- Local p95 = 0,027502.
- Local p99 = 0,064580.
- Cycles MAE = 0,007491.

Действующие thresholds:

- Local max linear RGB ≤ 0,08.
- Local p95 linear RGB ≤ 0,028.
- Cycles masked mean linear RGB ≤ 0,04.

Не изменяй их ради получения принятого результата.

Независимое ревью выявило наиболее проблемный surface sample:

- Target triangle: 4113.
- Chart: 9.
- Barycentric coordinates: [0.1, 0.15, 0.75].
- Reference RGBA: [0.5818089172, 0.3429693523, 0.1132174323, 1.0].
- Actual RGBA: [0.2357417988, 0.1347619954, 0.0433454324, 0.4113803782].

Начни расследование с этого sample.

Не считай его причиной всех ошибок до проведения необходимых проверок.

# 5. Root Cause Analysis — локальная потеря цвета

Для проблемной точки и соседних областей сохрани:

- Target triangle.
- Target barycentrics.
- World position.
- Source correspondence.
- Source Triangle ID.
- Source UV.
- Effective UV after transform.
- Target atlas UV.
- Chart ID.
- Расстояние до границы chart.
- Расстояние до ближайшего ambiguous/unmapped texel.
- Индексы texels, участвующих в bilinear sampling.
- Веса каждого texel.
- RGBA каждого texel.
- Rasterization state.
- Padding state.
- Ожидаемый результат семплирования.
- Фактический результат.

Исследуй отдельные гипотезы:

A. Недостаточное разрешение.

B. Sampling незаполненных texels.

C. Недостаточный padding.

D. Неправильная принадлежность padding к chart.

E. AMBIGUOUS/UNMAPPED texels внутри chart.

F. Cross-chart contamination.

G. Неоптимальная UV-параметризация.

H. Неверное пространственное соответствие.

I. Потеря высокочастотных деталей при повторной фильтрации.

Разделяй эти причины.

Изменение alpha с 1,0 до 0,411 является диагностическим свидетельством, но не доказанной первопричиной.

Для OPAQUE материала alpha не определяет прозрачность при штатном рендеринге. Однако потеря alpha может указывать на семплирование незаполненных texels.

Не исправляй проблему искусственным принудительным alpha = 1 или заполнением неизвестных областей без установления правильного источника цвета.

Добавь карту ошибок и локальное увеличенное изображение проблемной области.

# 6. Effective Texel Density Analyzer

Реализуй или расширь анализ плотности исходной текстуры.

Учитывай:

- Исходное разрешение.
- Effective UV после всех transforms.
- UV scale.
- UV rotation.
- UV offset.
- TexCoord override.
- Tiling.
- World-space triangle area.
- UV triangle area.
- UV distortion.
- Локальную частоту текстурных деталей.
- Распределение плотности по charts.

У rock-3:

- Source image: 2048².
- Effective source texel area: 2568965,25.
- Equivalent square before padding: приблизительно 1602,8².
- Texture transform scale: [15.9567719, 15.9411526].

Текущий предел atlas 512² составляет только 262144 texels.

Используемая площадь исходной текстуры приблизительно в 9,8 раза больше.

Это не доказывает, что для корректного переноса обязательно требуется 1603² или выше: результат зависит от содержимого, упаковки и фильтрации.

Однако текущая лестница 256/512 не исследует режим сопоставимой исходной плотности.

Отдельно проверь raw UV и effective UV.

Не рассчитывай необходимое разрешение только по исходному диапазону UV до KHR_texture_transform.

Не считай сумму UV-площадей точным количеством уникальных texels при наличии overlap или tiling.

# 7. Контрольная лестница разрешений

На неизменённом target rock-3 выполни ограниченные эксперименты:

- 512² — воспроизведение baseline.
- 1024².
- 2048² — при соблюдении ресурсного бюджета.

Сначала используй сопоставимое с оригиналом разрешение для исследования точности переноса.

Только после получения принятого кандидата исследуй снижение разрешения.

Не запускай 4096² или 8192² в рамках v14 без отдельного согласования.

Не изменяй одновременно resolution, chart generation, correspondence policy и filtering без возможности интерпретации результата.

Сравнивай одинаковую геометрию и одинаковые правила QA.

При изменении разрешения фиксируй, меняет ли xatlas chart layout.

Где возможно, отдельно исследуй:

A. Один фиксированный normalized UV layout при разных разрешениях.

B. Повторную упаковку charts под выбранное разрешение.

Это позволит отделить влияние плотности от изменения UV-параметризации.

# 8. Масштабирование памяти и ресурсов

Существующий кастер ограничен 512² и использует структуры данных, зависящие от числа texels.

Перед расширением оцени:

- Размер Pixel structure.
- Размер correspondence map.
- Размер atlas buffers.
- Размер diagnostic maps.
- Временные копии padding.
- xatlas allocations.
- Source и target indices.
- Память независимого Material QA.
- Совокупную память worker и вспомогательных процессов.

2048² содержит в 16 раз больше texels, чем 512².

Не увеличивай массивы без предварительной оценки памяти.

Исследуй минимально необходимую обработку по tiles или полосам.

При необходимости сохраняй mapping в компактном виде.

Не теряй глобальные сведения о chart ownership и соседних texels на границе tiles.

Для padding и filtering учитывай необходимый halo.

Сохраняй:

- Cancellation checkpoints.
- Time limits.
- Memory limits.
- Bounded diagnostics.
- Atomic publication.

Не отключай существующие предохранители.

Если расширение до 2048² требует значительной переработки, документируй ограничение и реализуй минимальный безопасный этап.

Не выдавай измерение RSS отдельного native процесса за полное потребление памяти pipeline.

# 9. Chart-aware Atlas Planning

Изучи фактически используемую версию xatlas и её доступные параметры.

Официальная реализация:

https://github.com/jpcy/xatlas

Исследуй:

- texelsPerUnit.
- resolution.
- padding.
- bilinear.
- createImage.
- Chart generation.
- Chart face ownership.
- Chart packing.
- Использование существующих UV charts через поддерживаемый API.

Проверь сигнатуры и поведение в используемом commit библиотеки.

Не реализовывай собственный UV unwrap engine без необходимости.

Для каждого chart фиксируй:

- World surface area.
- Effective source texel area.
- Target UV area.
- Effective target density.
- Distortion.
- Covered texels.
- Interior texels.
- Boundary texels.
- Padding texels.
- Empty charts.
- Subpixel triangles.
- Overlap.
- Неоднозначные и несопоставленные texels.

Особое внимание удели маленьким островам.

Не допускай исчезновения UV-острова только потому, что он слишком мал для выбранного растра.

При недостаточном покрытии рассмотрите более подходящий atlas layout, разрешение или отказ от перепроекции.

Не объединяй независимые charts без доказанной совместимости.

Не искажай геометрию ради улучшения UV packing.

# 10. Rasterization и Coverage

Исследуй ограниченные существующие методы:

- Conservative rasterization.
- Supersampling.
- Chart-aware coverage.
- Edge-aware sampling.

Выбери минимальный подход, который позволяет отличить реальное покрытие от потери информации при дискретизации.

Не считай треугольник полностью перенесённым, если он не получил ни одного корректного sample.

При использовании conservative rasterization не смешивай цвета разных charts и материалов.

При использовании supersampling отдельно проверяй:

- Корректность barycentrics.
- Источник каждого subsample.
- Принадлежность chart.
- Неоднозначные попадания.
- Правила объединения samples.
- Линейное цветовое пространство.

Не скрывай AMBIGUOUS/UNMAPPED усреднением с корректными samples.

Сохраняй независимые coverage metrics.

# 11. Chart Padding и Filtering

Проверь весь текущий алгоритм padding.

Различай:

- Interior.
- Valid projected texels.
- Ambiguous.
- Unmapped.
- Chart-owned padding.
- Outside atlas charts.
- Padding conflicts.

Для каждой используемой точки семплирования должна быть понятна принадлежность участвующих texels.

Не допускай переноса цвета между независимыми UV-островами.

Особенно проверь bilinear sampling около границы chart.

Исследуй влияние заранее ограниченного набора padding values.

Не заполняй неопределённые области внутри chart как обычный внешний padding.

Не изменяй маску достоверности только ради успешного экспорта.

Если корректный padding зависит от mipmaps, документируй ограничение. Полноценный mip pipeline пока не реализовывай.

# 12. Spatial Correspondence Reliability

У optimized rock-3 в v13 было 49 texels без подтверждённого соответствия:

- 6 AMBIGUOUS.
- 43 UNMAPPED.

Исследуй каждую группу причин.

Определи:

- На каких target triangles находятся эти texels.
- Принадлежность chart.
- Расстояние до source surface.
- Доступные конкурирующие source triangles.
- Нормали.
- Source UV seams.
- Material context.
- Local topology.
- Близость исходного дефекта.
- Результат пространственного поиска.
- Наличие сохранённой lineage или provenance.

Проверь, можно ли повторно использовать подтверждённые соответствия из simplifier.

Не присваивай target triangle исходный FaceID без доказательства.

Не используй provenance как автоматическое доказательство правильных UV для изменённой грани.

Не разрешай ошибочную проекцию ради достижения 100% coverage.

Если соответствие действительно неопределённо, сохраняй отказ.

Увеличение разрешения само по себе не решает проблему пространственной неоднозначности.

# 13. Identity и Optimized Mapping

Выполни отдельные эксперименты:

A. Исходная геометрия + исходные материалы без пересемплирования.

B. Исходная геометрия + математически преобразованные effective UV без потери исходного изображения, если это корректно для всех bindings.

C. Исходная геометрия + новая UV + новый atlas.

D. Проверенный LOD0 + исходные UV и материалы.

E. Проверенный LOD0 + новая UV + новый atlas.

Используй A и B для контроля семантики texture transforms.

Используй C для отделения ошибок UV, rasterization и sampling от пространственной проекции.

Используй E для оценки совокупной работы pipeline.

Если identity transfer с новой UV не проходит даже при достаточном разрешении, сначала локализуй эту ошибку.

Не объясняй все проблемы несовершенством Surface Correspondence Engine.

# 14. Material QA

Сохраняй действующие пороги качества.

Укрепи диагностику:

- Local maximum error.
- p95 и p99.
- Per-chart errors.
- Per-material errors.
- Seam-local errors.
- Coverage.
- Cross-chart contamination.
- Cross-sheet contamination.
- Alpha errors.
- Source correspondence.

В v13 surface QA использует семь контрольных точек на грань.

Это полезная конечная выборка, но она не доказывает отсутствие ошибок между samples.

Сохрани существующие точки и добавь целевые probes:

- Вблизи UV boundaries.
- На маленьких charts.
- В местах максимальной ошибки.
- Вблизи AMBIGUOUS/UNMAPPED областей.
- В областях высокого градиента текстуры.

Не заменяй старые regression samples только новыми более удобными точками.

Сравнивай отдельно stored atlas bytes и фактически семплируемый результат после GLB decode.

Сохраняй проверку SHA-256 и блокировку подменённых ресурсов.

# 15. AO-027 и независимый renderer

Согласно официальному примеру KHR_texture_transform используется:

M = Translation × Rotation × Scale.

В v13 Three.js r180 подтвердил знак поворота на двух официальных сценах, но на авторских combined-transform controls наблюдалось расхождение порядка rotation/non-uniform scale.

Не изменяй нормативную математику только ради одного renderer.

Проверь применимые материалы:

https://github.com/KhronosGroup/glTF/tree/main/extensions/2.0/Khronos/KHR_texture_transform

При наличии доступного третьего независимого renderer выполни компактный эксперимент:

- Rotation.
- Non-uniform scale.
- Negative scale.
- Combined transforms.
- UV0/UV1 override.
- Асимметричная контрольная текстура.

Если новый renderer недоступен, оставь AO-027 открытой.

Рассмотри математическое перенесение texture transform непосредственно в UV как возможную стратегию совместимости, но только при сохранении семантики всех затронутых bindings.

Не делай полноценную переработку material pipeline исключительно ради совместимости с одним просмотрщиком.

# 16. Сохранение PBR Casting v13

Сохрани работоспособность переноса:

- Roughness.
- Metallic.
- Existing Occlusion.

В v13 пройдены пять development и три holdout PBR-сценария.

Подтверждены:

- Linear sampling.
- Channel mapping.
- Сохранение factors.
- Occlusion strength.
- Shared resource cleanup.
- Обнаружение намеренной перестановки G/B.
- Две схемы освещения.

Сохраняй эти тесты.

Изменения общего rasterization, padding и correspondence не должны ухудшать PBR.

Не расширяй автоматически ORM atlas до 2048² только вследствие расширения Base Color.

Для линейных карт может потребоваться отдельный обоснованный ресурсный эксперимент.

Не начинай Normal Map Baking, MikkTSpace integration и high-poly detail baking в рамках v14.

# 17. Реальная validation-выборка

Используй rock-3 как основной development asset.

stump, bottle-3 и carpet-1 уже исследовались в v13.

Не объявляй повторные проверки этих моделей новой независимой validation-выборкой.

После установления причин ошибки и заморозки исправленной реализации выбери одну или две ранее не исследованные полностью компактные модели из нового корпуса.

Зафиксируй критерии выбора заранее.

Предпочитай различающиеся по:

- Форме.
- Количеству компонентов.
- UV layout.
- Размеру chart.
- Плотности текстуры.
- Наличию тонких деталей.

Если весь ресурсный бюджет использован на rock-3, документируй новые validation experiments как DEFERRED.

Не запускай все 26 моделей.

Не запускай Medium UP, Top и полный alcove на Mac.

Fish оставь без нового полного прогона.

# 18. Сравнение стоимости

На фиксированном target rock-3 сравни:

- Pass-through.
- Reprojected 512².
- Reprojected 1024².
- Reprojected 2048², если получен.
- Reprojected + dependency-aware cleanup.

Для каждого результата фиксируй:

- Triangle count.
- Render vertices.
- Active image bytes.
- Inactive image bytes.
- GLB bytes.
- Atlas dimensions.
- Coverage.
- Local color errors.
- Visual QA.
- Geometry QA.
- Оценочную несжатую стоимость texture data.
- Native elapsed time.
- Full elapsed time.
- Peak RSS.

Не требуй, чтобы первый корректный reprojected atlas обязательно был дешевле исходной WebP.

Сначала необходимо подтвердить правильность переноса.

Если корректный atlas дороже, REUSE остаётся предпочтительной стратегией для необязательной перепроекции.

При реконструкции и изменении топологии новый atlas может быть необходим независимо от размера файла.

# 19. Диагностика увеличения GLB

У rock-3 штатный LOD0 содержит на 10% меньше треугольников, однако файл вырос с 461632 до 513264 байт.

Исходная активная текстура побайтно сохранена.

Выполни ограниченный read-only анализ структуры GLB:

- JSON chunk.
- BIN chunk.
- Images.
- BufferViews.
- Accessors.
- Indices.
- POSITION.
- NORMAL.
- TEXCOORD.
- Vertex attributes.
- Quantization.
- Component types.
- Alignment и padding.
- Неиспользуемые данные.

Установи фактические причины увеличения размера.

Не предполагай заранее, что проблема вызвана только render vertices или отсутствием quantization.

Не переписывай GLB exporter в данной итерации, если это требует отдельной значительной работы.

Подготовь отдельную задачу оптимизации упаковки геометрии.

# 20. Synthetic Regression Fixtures

Добавь компактные новые проверки:

1. Очень маленький UV-остров.
2. Треугольник с субпиксельным покрытием.
3. Контрастные соседние charts.
4. Bilinear sampling около границы chart.
5. Padding, принадлежащий другому chart.
6. Unmapped interior рядом с валидным texel.
7. Ambiguous interior рядом с валидным texel.
8. UV transform scale около 16.
9. Неравномерная исходная плотность текстуры.
10. Резкий цветовой переход.
11. Обработка границы tiles.
12. Сохранение linear ORM при новом padding.
13. Отмена во время большого atlas casting.
14. Превышение memory budget.
15. Подмена atlas после проверки.

Используй независимые аналитические ожидаемые результаты.

Заморозь алгоритм и пороги перед новой validation-выборкой.

# 21. Сохранение действующего SDK

Обязательные регрессии:

- Scoop independent LOD0: 23454.
- Scoop staged LOD1: 20754.
- WebP pass-through: 2560.
- WebP corrected 512² atlas.
- WebP cleanup.
- UV transform controls.
- Thin-wall protection.
- AMBIGUOUS/UNMAPPED.
- Historical nearest/override veto.
- Closed cube xatlas control.
- PBR development и holdout.
- Shell Intersection Guard.
- Safe fallback.
- SHA-256 identity.
- Cancellation.
- Resource limits.
- Неизменность пользовательских исходников.

Штатная кнопка Optimize Asset продолжает использовать проверенный SDK 0.6.0.

Не интегрируй новый экспериментальный caster в production без независимого технического ревью.

Не повышай номер пользовательской версии только ради завершения итерации.

# 22. Критерии завершения

Обязательные:

- Воспроизведён отказ rock-3.
- Локализована причина максимальной ошибки либо точно определены оставшиеся гипотезы.
- Исследована effective texel density.
- Проверено влияние разрешения.
- Проверены маленькие charts.
- Исследованы rasterization и padding.
- Исследованы 49 проблемных texels.
- Сохранены строгие Quality Gates.
- Выполнены новые synthetic controls.
- Проведена оценка памяти.
- Сохранён PBR regression v13.
- Сохранены предыдущие regression results.
- Исходные модели не изменены.

Главный желательный результат:

Получен реальный rock-3 с новой UV и перенесённым Base Color, прошедший все Geometry, Material и Visual Quality Gates.

Дополнительные желательные результаты:

- Успешная перепроекция ранее не исследованной реальной модели.
- Снижение количества неопределённых соответствий.
- Отсутствие потерянных UV-островов.
- Обоснованное снижение texture resource cost.
- Установление причины роста GLB после упрощения.

AO-026 не закрывай после одного исправленного rock-3, если установленный критерий требует нескольких реальных материалов.

AO-012 не закрывай без достаточного разнообразия реальных material configurations.

AO-027 не закрывай без необходимых свидетельств совместимости.

# 23. Ограничения итерации

Не реализовывай сейчас:

- Новые алгоритмы реконструкции.
- Новый simplifier.
- Универсальную ретопологию.
- Собственный UV unwrap engine.
- Полноценный Normal Map Baker.
- High-poly detail baking.
- AO baking.
- KTX2/Basis Universal.
- Полный mipmap pipeline.
- Visibility culling.
- Collision.
- HLOD.
- Impostors.
- CUDA.
- Metal.
- Machine Learning.

Сохраняй C++20 CPU-first и cross-platform архитектуру.

Не подключай обязательную зависимость ядра от Blender.

Windows x64 остаётся NOT_TESTED до фактического нативного подтверждения.

# 24. Управление ресурсами

Выполняй задачу по небольшим подэтапам:

1. Воспроизведение ошибки.
2. Анализ проблемного sample.
3. Effective density.
4. Ограниченная лестница разрешений.
5. Исправление установленной первопричины.
6. Chart и padding controls.
7. Correspondence diagnostics.
8. Новая validation при наличии ресурсов.
9. PBR и production regression tests.
10. Отчёт.

Не расширяй бесконтрольно объём исследования.

После каждого существенного этапа сохраняй проверенные Git-коммиты, измерения и progress-v14.md.

При исчерпании лимита ИИ следующая сессия должна продолжить работу с последнего сохранённого состояния.

# 25. Материалы независимого технического ревью

В comparisons/ включи:

- Original rock-3.
- Pass-through LOD.
- UV charts.
- 512/1024/2048 atlas comparison.
- Problematic sample 4113.
- Увеличенные изображения проблемных texels.
- Chart ownership.
- Padding.
- Coverage masks.
- Error heatmaps.
- Before / After / Difference.
- Cycles results.

В benchmarks/ включи:

- Density statistics.
- Resolution ladder.
- Atlas packing metrics.
- Runtime.
- Peak RSS.
- Local color errors.
- Стоимость GLB и текстур.
- Сравнение реальных моделей.

В reports/ включи:

- Root Cause Analysis AO-026.
- Effective texel density.
- Mapping diagnostics.
- Material QA.
- AO-012 status.
- AO-027 status.
- GLB size breakdown.
- Resource budget.
- Remaining limitations.

В code-review/ включи:

- Полный Git diff.
- Atlas planning changes.
- Rasterization changes.
- Padding changes.
- Correspondence changes.
- Resource management.
- Quality Gates.
- Regression tests.
- Reproduction instructions.
- Автономный verify-evidence.py.

По возможности сохрани компактные воспроизводимые synthetic fixtures и локальные диагностические свидетельства ошибки.

Не копируй пользовательский корпус в progress/v14/.

Обнови все обязательные таблицы соответствия оригинальному ТЗ, реестр AO-XXX и состояние One-Click Pipeline.

Укажи фактическую модель ИИ и reasoning effort, если сведения достоверно известны.

После завершения выполни применимые Release, Debug, ASan/UBSan и Blender regression tests.

Создай Git-коммит реализации и отдельный коммит отчёта.

Заверши progress-v14.md и проверь самодостаточность папки.

Не изменяй исторические отчёты.

Не переходи самостоятельно к v15.

Приступай непосредственно к реализации.
~~~~

## 2. Интерпретация задачи

Разделить ошибки плотности, интерполяции и spatial mapping при фиксированных SHA rock-3. Публикация требует независимого material, geometry и visual QA.

## 3. Первоначальный план

Воспроизвести 512 и точку 4113, исследовать её taps и все 49 неопределённых записей. Рассчитать память до расширения. Проверить fixed layout и repack при 1024/2048, плотность каждого chart, изменение padding и субпиксельные грани. После freeze выбрать один ранее не обработанный GLB по минимуму компонентов, затем треугольников среди допустимых однотекстурных входов до 12288 граней с UV швами. Выполнить один ограниченный holdout без перенастройки. Повторить PBR/SDK и независимый архивный аудит.

## 4. Критерии приёмки

Local max ≤0,08; p95 ≤0,028; worst Cycles masked linear MAE ≤0,04. Все старые семь probes и дополнительные у швов и высоких градиентов. Сохранить geometry/intersection QA, препятствовать публикации при неизвестном interior, потерянной грани или смешении независимых charts. Native 512 MiB / 60 с. До 2048² только Base Color; ORM ≤128. Невозможность подтвердить соответствие означает отказ.

# ЧАСТЬ II. ФАКТИЧЕСКИЙ ПРОГРЕСС

## 5. Executive Summary

IN_PROGRESS

## 6. Хронология выполнения задачи

Воспроизведён байт-в-байт diagnostic 3af30862. Для грани 4113 один из четырёх taps (131,237) — UNMAPPED с весом 0,58862, остальные относятся к chart 9. В 43 случаях есть попадание луча, но ни одно не удовлетворяет требованиям совместимости normal/material/side; ещё 6 имеют две конкурирующие поверхности. Предварительная оценка 464 MiB разрешила ограниченный 2048² после удаления копии Pixel для padding. При фиксированном layout и 2048² C имеет local max 0,09330; E — 0,25862. Оба превышают 0,08. Следующий опыт ограничен exact source и перемещениями UV-островов на целые texels, с проверкой всего билинейного footprint. E сохраняет spatial veto.

На rock-3 подтверждена отдельная REPACK стратегия: source-grid перенос существующих chart на целые texels с точной проверкой каждого необходимого пикселя. На исходной геометрии и на уже принятом LOD0 получены два файла, оба прошли decode, геометрию, локальные и визуальные gates и повторный QA после cleanup. На D′ нельзя приписывать этим данным spatial correspondence original→LOD. Параметры ограничиваются точным single-material target, 2048² и линейной фильтрацией Base Color. Для независимого опыта после freeze применяется заранее записанный критерий из §3 без перенастройки.

## 7. Выполнение поставленных требований

IN_PROGRESS

## 8. Реализованная функциональность

IN_PROGRESS

## 9. Подробности реализации алгоритмов

IN_PROGRESS

## 10. Архитектурные изменения

IN_PROGRESS

## 11. Изменённые файлы проекта

IN_PROGRESS

## 12. Эксперименты и исследования

IN_PROGRESS

## 13. Benchmark Results

IN_PROGRESS

## 14. Сравнение с предыдущими версиями

IN_PROGRESS

## 15. Сравнение с альтернативными алгоритмами

IN_PROGRESS

## 16. Visual Quality Assurance

IN_PROGRESS

## 17. Тестирование

IN_PROGRESS

## 18. Регрессии

IN_PROGRESS

## 19. Текущее соответствие техническому заданию

IN_PROGRESS

## 20. Текущая архитектура проекта

IN_PROGRESS

## 21. Platform Support Matrix

IN_PROGRESS

## 22. Известные проблемы и технический долг

IN_PROGRESS

## 23. Максимальная автоматизация — One-Click Pipeline

IN_PROGRESS

## 24. Итоговая оценка выполнения задачи

IN_PROGRESS

## 25. Independent Technical Review

IN_PROGRESS

## 26. Рекомендуемые следующие этапы

IN_PROGRESS
