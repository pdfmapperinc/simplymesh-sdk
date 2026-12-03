# AI Asset Optimizer SDK — Progress Report v12

## 0. Метаданные отчёта

Статус **COMPLETED**. M5, исследовательская итерация v12, production SDK 0.6.0. 2 декабря 2026, macOS ARM64. Ветка main, формат Git SHA-1. Начальный commit `a8041a4342c20fac9ae7dbb693e666a2efde347b`, реализация v11 `c49b3f4`. Проверенная реализация v12 `d7501251ee84d463bb73913668c556c47b475aa9`. В этой итерации миграция Git не проводилась. Автор — Codex на базе GPT-6. Точный вариант, reasoning effort и их смена — NOT_RECORDED.

# ЧАСТЬ I. ПОСТАВЛЕННАЯ ЗАДАЧА

## 1. Оригинальный текст задания

~~~~text
# AI Asset Optimizer SDK — Iteration v12
## Material Casting Reliability & Texture Sampling Correctness

Продолжай разработку существующего AI Asset Optimizer SDK согласно оригинальному техническому заданию v1.1.

Текущая production-версия SDK: 0.6.0.

Коммит реализации v11: `c49b3f4`.

Коммит отчёта v11: `a8041a4`.

Если была выполнена миграция Git с SHA-256 на SHA-1, используй подтверждённую таблицу соответствия коммитов.

Изучи AGENTS.md, ROADMAP.md, оригинальное ТЗ, progress/v11/progress-v11.md и research/material/.

Создай новую инженерную итерацию:

```
progress/v12/
    progress-v12.md
    comparisons/
    benchmarks/
    reports/
    logs/
    code-review/
```

Сохрани полный оригинальный текст задания в progress-v12.md.

Соблюдай все ранее утверждённые правила технической отчётности.

# 1. Главная цель итерации

Повысить надёжность существующего UV и Base Color Casting до начала полноценного переноса PBR-каналов.

Основная задача — расследовать AO-026 и установить причины расхождения между native caster, независимым Python Material QA и Cycles на WebP fixture.

Дополнительные задачи:

- Расширить проверку корректности UV transformations.
- Укрепить защиту от ошибочной проекции.
- Проверить независимость Material QA.
- Исследовать удаление неиспользуемых ресурсов GLB.
- Подготовить надёжный фундамент для последующего PBR Casting.

Не ослабляй действующие Quality Gates.

Не начинай полноценный Normal Map Baking, пока не установлена корректность общего texture sampling pipeline.

# 2. Результаты независимого технического ревью v11

Эксперимент C:

- Original: 800 треугольников.
- LOD0: 560 треугольников.
- Сокращение: 30%.
- Original GLB: 25 412 байт.
- Pass-through LOD0: 15 072 байта.
- Reprojected LOD0: 15 772 байта.
- 15 876 покрытых texels.
- 100% interior correspondence.
- Максимальная локальная ошибка linear RGB: 0,0020017.
- Худшая ошибка Cycles: 0,0006859.
- Geometry QA и Visual QA пройдены.

WebP:

- Original: 3200 треугольников.
- Принятый штатный LOD0: 2560.
- Original GLB: 93 944 байта.
- Pass-through GLB: 60 664 байта.
- Reprojected candidate: 69 984 байта.
- 15 876 покрытых texels.
- 100% interior correspondence.
- Независимая проверка записанных RGBA: 0 ошибочных байтов.
- Максимальная локальная ошибка linear RGB: 0,228596.
- P95 локальной ошибки: 0,015649.
- Худшая Cycles MAE: 0,341264.
- Silhouette IoU относительно original: 0,997719.
- Material QA и Visual QA отклонены.

Действующие пороги:

- Local max linear RGB ≤ 0,08.
- Local p95 linear RGB ≤ 0,028.
- Cycles masked mean linear RGB ≤ 0,04.

Независимый консультант изучил сохранённый webp-cycles.png.

В сравнительных рендерах наблюдается пространственное изменение шахматного рисунка, а не только небольшая потеря резкости.

Причина расхождения пока не установлена.

Не считай WebP-кодек, xatlas, Blender или недостаточное разрешение атласа доказанной причиной до проведения изолированных экспериментов.

# 3. Аудит существующей реализации

Изучи:

- research/material/color.cpp.
- research/material/surface.cpp.
- research/material/bake.cpp.
- research/material/check.py.
- research/material/oracle.py.
- research/material/study.py.
- research/material/controls.py.
- Existing GLB reader/writer.
- SceneAsset.
- xatlas integration.
- Cycles visual provider.

Проследи весь путь данных:

Source GLB → Source corner attributes → Source barycentric coordinates → Source UV → Texture transform → Sampler → Linear RGBA → Atlas texel → Exported GLB → Renderer.

Для каждого этапа фиксируй систему координат и соглашения.

Установи, где native и independent QA используют одинаковые предположения.

Две реализации одной формулы не гарантируют правильность самой формулы.

# 4. Расследование AO-026

Используй сохранённый WebP regression asset.

Зафиксируй:

- SHA исходника.
- SHA штатного LOD0.
- Геометрическую идентичность target.
- Source material JSON.
- Texture bindings.
- Source image payload.
- UV sets.
- KHR_texture_transform.
- Sampler.
- Vertex colors.
- Base color factor.
- Exported material JSON.

Подготовь ограниченную последовательность контролируемых A/B экспериментов.

Разделяй влияние:

1. PNG против WebP.
2. Identity geometry против optimized geometry.
3. Existing UV против xatlas UV.
4. Texture transform включён или математически перенесён в UV.
5. Использование UV0 и альтернативных UV sets.
6. Vertical image orientation.
7. Rotation.
8. Scale.
9. Offset.
10. Nearest и bilinear filtering.
11. Разрешение атласа.
12. Surface correspondence.

При сравнении PNG и WebP используй одинаковые декодированные RGBA, чтобы отделить влияние кодека от влияния UV и семплирования.

Меняй один существенный фактор за эксперимент.

Не выполняй бесконтрольный перебор комбинаций.

# 5. Аналитический UV Transform Corpus

Создай компактный набор независимых аналитических fixtures.

Используй асимметричные текстуры:

- Разноцветные углы.
- Стрелки.
- Неравномерные полосы.
- Несимметричные цветовые области.
- Контрастные контрольные точки.

Не используй только симметричные шахматные рисунки, поскольку некоторые ошибки отражения и поворота могут быть визуально неоднозначными.

Проверь отдельно:

- Identity transform.
- Translation.
- Uniform scale.
- Non-uniform scale.
- Rotation 90°.
- Rotation с произвольным углом.
- Negative scale.
- Комбинированный transform.
- UV0.
- UV1.
- texCoord override.
- REPEAT.
- CLAMP_TO_EDGE.
- MIRRORED_REPEAT.
- Nearest.
- Bilinear.

Для известных пространственных точек заранее рассчитай ожидаемые UV и RGBA.

Oracle values должны определяться независимо от native caster.

Проверяй соглашения относительно официальной спецификации glTF:

https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html

https://github.com/KhronosGroup/glTF/tree/main/extensions/2.0/Khronos/KHR_texture_transform

Не подгоняй интерпретацию спецификации под результат одного renderer.

# 6. Independent Renderer Verification

Исследуй фактическую интерпретацию source и candidate в Blender.

По возможности сохраняй:

- Активный UV layer.
- Material node graph.
- Mapping node.
- Texture coordinate connections.
- Rotation, scale и translation.
- Image color space.
- Texture interpolation.
- Image orientation.

Используй обе установленные версии Blender.

Добавь контролируемый unlit render для отделения ошибок цвета от освещения.

Если доступен дополнительный независимый glTF renderer, допускается ограниченный сравнительный эксперимент.

Не делай новый renderer обязательной production-зависимостью.

Различай:

- Ошибку native caster.
- Ошибку независимого oracle.
- Ошибку GLB export.
- Ошибку интерпретации renderer.
- Потерю информации при дискретизации текстуры.

Если обнаружится несовместимость конкретного renderer со спецификацией, документируй её отдельно.

Не изменяй нормативно корректные данные только ради прохождения одного renderer.

# 7. Диагностика отдельных surface samples

Выбери небольшой набор характерных точек WebP:

- Внутри красной области.
- Внутри синей области.
- На границе цветов.
- Вблизи UV boundary.
- В области максимальной ошибки.

Для каждой точки сохраняй:

- World position.
- Target triangle.
- Target barycentric coordinates.
- Source triangle.
- Source barycentric coordinates.
- Source UV до transform.
- Source UV после transform.
- Image pixel coordinates.
- Native sampled RGBA.
- Independent expected RGBA.
- Atlas sampled RGBA.
- Renderer result, если его можно надёжно сопоставить.

Главная задача — установить первый этап, на котором значения расходятся.

Не ограничивай расследование итоговой средней ошибкой изображения.

# 8. Texture Resolution & Filtering

После установления корректности координат исследуй влияние дискретизации.

Используй ограниченный набор разрешений:

- 64².
- 128².
- 256².
- 512² только при обоснованной необходимости.

Фиксируй эффективную texel density исходной и новой текстуры.

Учитывай:

- Повторение исходной текстуры.
- Texture transform scale.
- Частоту пространственных деталей.
- Двойную bilinear filtering.
- Padding.
- UV chart distortion.

Не предполагай, что атлас 128² автоматически имеет более высокую детализацию, чем повторяющаяся исходная текстура 64².

Сохраняй исходные пороги Material QA и Visual QA.

Если для качественного переноса необходим более дорогой atlas, контроллер должен иметь право отказаться от перепроекции и сохранить исходный материал.

Не увеличивай разрешение бесконечно ради прохождения теста.

# 9. Корректность Surface Correspondence

Сохрани действующий консервативный механизм EXACT / PROJECTED / AMBIGUOUS / UNMAPPED.

Расширь синтетические тесты тонких поверхностей.

Обязательные новые случаи:

- Две стенки с одинаковым направлением нормалей.
- Противоположные нормали.
- Неравномерная толщина.
- Изогнутые стенки.
- Переменный зазор.
- Близкие независимые компоненты одного материала.
- Разные текстуры при одинаковом Material ID context.
- Поверхность рядом с UV seam.
- Поверхность рядом с material boundary.
- Неоднозначные конкурирующие ray hits.
- Новая поверхность без источника цвета.

Проверяй пространственное соответствие независимо от правильности самого текстурного семплирования.

Не считай совпадение Material ID доказательством правильности проекции.

Не считай согласованность нормалей достаточным доказательством.

Если правильную сторону установить невозможно, используй AMBIGUOUS либо UNMAPPED.

Не заполняй неопределённые области посредством dilation.

В отрицательных контрольных тестах не допускается ни одного подтверждённого ошибочного переноса.

# 10. Независимость Material QA

В v11 записанные texels WebP соответствовали независимому oracle, но итоговый внешний вид существенно изменился.

Необходимо сделать оценку Material QA более независимой от реализации caster.

Разделяй проверки:

A. Correct correspondence.

B. Correct texture sampling.

C. Correct stored atlas bytes.

D. Correct GLB bindings.

E. Correct surface appearance after atlas sampling.

F. Independent rendered appearance.

Успех каждого этапа не заменяет проверку последующих.

Проверяй максимальные локальные ошибки, p95, p99 и распределение ошибок по chart.

Сохраняй контрольные точки с наибольшими отклонениями.

Не скрывай крупные локальные дефекты средними показателями.

Сохрани существующую проверку подмены файлов и SHA-256 identity.

# 11. Sampler & Material Admission

Изучи обработку отсутствующих sampler properties, default values и неизвестных extensions.

Проверяй отдельно:

- Полностью отсутствующий sampler.
- Явно заданный sampler.
- Отсутствующий minFilter.
- Отсутствующий magFilter.
- Неизвестный texture extension.
- Дополнительные texture bindings.
- Shared material slots.
- Несколько instances.
- Отрицательный масштаб.
- Неподдерживаемые режимы прозрачности.

Не игнорируй неизвестное расширение только потому, что объект также содержит поддерживаемый EXT_texture_webp.

Для конфигураций, семантика которых не подтверждена, сохраняй явный отказ от перепроекции.

Не допускай потери исходных PBR-каналов.

# 12. UV и геометрическая идентичность

Сохрани результаты v11 для закрытого куба:

- 8 геометрических вершин.
- 24 render vertices после unwrap.
- Замкнутая геометрическая поверхность.

Различай:

- Geometry topology.
- Render topology.
- Corner attributes.
- UV seams.
- Material boundaries.
- Hard normal seams.

Новые UV не должны создавать ложные геометрические разрывы.

Проверяй xatlas xref и соответствие каждого угла исходной геометрии.

Сохраняй прежний UV gate для pass-through strategy.

Для новой параметризации используй явно документированный Material QA contract, не ослабляя остальные геометрические проверки.

Не объявляй старые tangents автоматически совместимыми с новой UV.

# 13. Удаление неиспользуемых ресурсов GLB

В v11 после создания нового атласа исходные изображения остаются внутри производного GLB.

Исследуй безопасное удаление действительно неиспользуемых ресурсов.

Необходимо различать:

- Исходные image payloads.
- Активные texture bindings.
- Неиспользуемые textures.
- Неиспользуемые images.
- Samplers.
- BufferViews.
- Ресурсы, используемые extensions.

Не удаляй ресурс только потому, что текущий Base Color больше на него не ссылается.

Он может использоваться другим материалом, UV-набором или расширением.

Реализуй ограниченный dependency-aware cleanup для подтверждённого класса GLB либо обоснуй его отсрочку.

После cleanup проверяй:

- Корректность всех индексов.
- Активные material bindings.
- Image bytes.
- Совместимость extensions.
- GLB decode.
- Geometry QA.
- Material QA.
- Visual QA.

По возможности используй Khronos glTF Validator в дополнительной проверке.

Оригинальный source snapshot всегда остаётся неизменным.

# 14. Сравнение стоимости вариантов

Для одинаковой target geometry сравни:

A. Original UV + original texture.

B. New UV + new atlas.

C. New UV + new atlas + resource cleanup.

Измеряй:

- GLB bytes.
- Активные image bytes.
- Неиспользуемые image bytes.
- Render vertices.
- Количество materials.
- Количество textures.
- Atlas utilization.
- Оценочную несжатую стоимость текстур.
- Время обработки.
- Peak RAM.
- Geometry QA.
- Material QA.
- Visual QA.

Не выдавай размер PNG или WebP на диске за фактическое потребление VRAM.

Не заявляй снижение GPU time без измерений.

Новая UV может быть необходима после реконструкции, даже если она не уменьшает размер файла.

Для обычной оптимизации без необходимости перепроекции предпочтителен более дешёвый проверенный вариант.

# 15. Стратегия автоматического выбора материалов

Подготовь контракт будущего контроллера:

- REUSE.
- REPACK.
- REPROJECT.
- RETAIN_ORIGINAL.
- REJECT.

Контроллер должен учитывать:

- Качество исходной UV.
- Необходимость изменения топологии.
- Сохранность material attributes.
- Доступность source correspondence.
- Стоимость нового атласа.
- Результаты Material QA.
- Результаты Visual QA.

Не включай REPROJECT по умолчанию исключительно потому, что этот алгоритм теперь доступен.

Не заменяй проверенный pass-through результат отклонённым atlas.

Не внедряй пока новый контроллер в production Optimize Asset.

# 16. Regression tests

Обязательно сохрани:

- Identity Base Color transfer.
- UV seams.
- Material boundaries.
- Closed cube xatlas control.
- Thin-wall protection.
- MASK.
- AMBIGUOUS.
- UNMAPPED.
- Cancellation.
- Memory и time limits.
- SHA-256 identity.
- Подмену atlas.
- Подмену material binding.
- Неизменность source snapshot.
- Эксперимент C с сокращением 800 → 560.
- Штатный WebP LOD0: 2560 треугольников.
- Scoop independent LOD0: 23 454.
- Scoop staged LOD1: 20 754.
- Shell Intersection Guard.
- Safe fallback.

Не считай ранее просмотренные fixtures новой независимой validation-выборкой.

После расследования AO-026 заморозь исправленную реализацию и параметры.

Проверь её на новых контрольных текстурах и конфигурациях UV.

# 17. Реальные AI-модели

Если владелец предоставил компактную текстурированную Low Level AI-модель, выполни ограниченный эксперимент.

При её отсутствии сохраняй статус BLOCKED для real textured validation.

Не подменяй реальный корпус синтетическими моделями.

Не запускай Medium UP, Top или полный alcove на Mac.

Fish оставь без нового полного прогона.

Не продолжай исследования реконструкции Scoop в данной итерации.

# 18. Подготовка к PBR Casting

Подготовь технический контракт следующей итерации.

Изучи:

- MikkTSpace.
- Tangent generation.
- Tangent handedness.
- Mirrored UV.
- Hard normal seams.
- Source normal texture.
- Target tangent space.
- World-space normal correspondence.
- Roughness.
- Metallic.
- Occlusion.
- Emissive.
- Channel packing.
- Linear и sRGB color spaces.

Различай перенос существующей normal texture и запекание геометрических деталей high-poly модели на low-poly.

Это разные операции.

Не выполняй полноценную реализацию всех PBR-каналов в v12.

Допускаются компактные аналитические тесты tangent basis, если основная задача завершена.

# 19. Кроссплатформенность

Сохраняй C++20 CPU-first architecture.

Не добавляй обязательной зависимости ядра от Blender.

Проверь переносимость новых частей material prototype.

Особенно учитывай:

- Homebrew-specific paths.
- POSIX-only operations.
- Mac-specific RSS measurement.
- Atomic publication.
- Process watchdog.
- Windows-compatible filesystem operations.
- CMake/vcpkg integration.

Не объявляй Windows VERIFIED без фактической нативной проверки.

Не добавляй неподтверждённые лицензии в production package.

# 20. Критерии завершения v12

Обязательные:

- Расследована AO-026.
- Получена воспроизводимая локализация расхождения либо чётко определены оставшиеся конкурирующие причины.
- Проверены UV transform conventions.
- Созданы новые аналитические fixtures.
- Укреплена независимая проверка Material QA.
- Расширены thin-wall controls.
- Сохранены предыдущие принятые результаты.
- Проведены ограниченные сравнительные эксперименты разрешения и фильтрации.
- Исследован dependency-aware resource cleanup.
- Подготовлен контракт PBR Casting.
- Исходные модели не изменены.
- Все результаты документированы.

Главный желательный практический результат:

Получить WebP с новой UV и перенесённым Base Color, прошедший Material QA и Visual QA при прежних порогах.

Если новый atlas остаётся дороже исходного, не считать это причиной ослабления Quality Gates.

Если причина WebP установлена, но устранение требует отдельной значительной работы, используй PARTIAL с точным объяснением.

Не закрывай AO-026 только потому, что исходный pass-through WebP по-прежнему работает.

# 21. Ограничения итерации

Не реализовывай сейчас:

- Новую глобальную реконструкцию.
- Универсальную ретопологию.
- Полноценный Normal Map Baker.
- Полный PBR Casting.
- AO Baking.
- KTX2/Basis Universal.
- GPU Texture Compression.
- Visibility culling.
- Collision.
- HLOD.
- Impostors.
- CUDA.
- Metal.
- Machine Learning.

Не переписывай существующий simplifier.

Не интегрируй экспериментальный material backend в production Optimize Asset без независимого технического ревью.

Сохраняй пользовательский SDK 0.6.0, если изменения ограничены исследовательской лабораторией.

# 22. Управление ресурсами

Выполняй работу по проверяемым подэтапам:

1. Воспроизведение WebP failure.
2. Анализ UV и material bindings.
3. Независимые аналитические тесты.
4. Изоляция первопричины.
5. Исправление при наличии доказательства.
6. Validation на новых fixtures.
7. Surface correspondence controls.
8. Resource cleanup experiment.
9. Regression tests.
10. PBR Casting Readiness.

После каждого существенного этапа сохраняй код, результаты и progress-v12.md.

Не откладывай документирование до конца сессии.

Создавай промежуточные Git-коммиты проверенного состояния.

# 23. Материалы независимого технического ревью

В comparisons/ сохрани:

- WebP original.
- Исторический отклонённый atlas.
- Исправленный atlas, если получен.
- Before / After / Difference.
- UV transform controls.
- Контрольные точки.
- Результаты независимых рендеров.
- Новые thin-wall fixtures.

В reports/ сохрани:

- Root Cause Analysis AO-026.
- Material QA.
- UV Transform Verification.
- Sample-by-sample diagnostics.
- Renderer comparison.
- Resource dependency graph.
- PBR Casting Readiness.
- Unsupported configurations.

В benchmarks/ сохрани:

- Сравнение параметров.
- Геометрические метрики.
- Цветовые ошибки.
- File sizes.
- Texture sizes.
- Время и память.

В code-review/ сохрани:

- Полный Git diff.
- Изменения texture sampling.
- Изменения Material QA.
- Новые oracle tests.
- Изменения source correspondence.
- Resource cleanup, если реализован.
- Reproduction instructions.
- Автономный verify-evidence.py.

По возможности включи компактные синтетические GLB для независимого воспроизведения проблемного случая, если они не содержат пользовательских или конфиденциальных данных.

Обнови все обязательные таблицы соответствия ТЗ, реестр AO-XXX и состояние One-Click Pipeline.

Укажи фактическую модель ИИ и reasoning effort, если эти сведения достоверно известны.

После завершения выполни применимые Release, Debug, ASan/UBSan и Blender regression tests.

Создай Git-коммит реализации и отдельный коммит отчёта.

Заверши progress-v12.md и проверь самодостаточность архива.

Не изменяй исторические отчёты предыдущих итераций.

Не переходи самостоятельно к v13.

Приступай непосредственно к реализации.
~~~~

## 2. Интерпретация задачи

Изолировать расхождение координат и потери реконструкции фильтрованного сигнала. Сохранить действующий путь SDK и уточнить границы исследовательского профиля.

## 3. Первоначальный план

Повтор v11. Фиксация входов и трансформаций. Аналитические значения, сравнение двух Blender и вариантов с transform в UV. Коррекция по независимым доказательствам, freeze, неизвестный ранее корпус. Проверки проекции, admission, цены и cleanup, регрессии и автономный архив.

## 4. Критерии приёмки

Local max ≤0,08, p95 ≤0,028, Cycles masked MAE ≤0,04. Геометрические и intersection gates сохранены. Ноль ошибочных сторон. 64/128/256, 512 только при видимом улучшении и остаточной ошибке дискретизации. Право вернуть штатный результат.

# ЧАСТЬ II. ФАКТИЧЕСКИЙ ПРОГРЕСС

## 5. Executive Summary

На синтетическом WebP впервые прошёл внешний контроль переноса Base Color на новую UV. У принятого strict-варианта 2560 треугольников, max linear RGB 0,041791 и худший Cycles MAE 0,020454. Причина исторического смещения — общий для native и Python знак вращения. Локальные дефекты при правильной фазе потребовали более плотного atlas. После очистки результат занимает 137 828 байт, исходный материал на том же LOD0 — 60 664. Для этого ассета оправдан штатный pass-through. [Расследование](reports/AO-026.md) · [Сравнение рендеров](comparisons/cycles.png)

## 6. Хронология выполнения задачи

До правок повторён отказ v11 и записаны графы двух версий Blender. Legacy аналитика расходится на quarter, oblique и combined. В обеих версиях flatten с положительным поворотом в визуальной плоскости дал три внутренних пикселя с отличием на единицу sRGB8 в 5.2, обратный дал среднюю разницу 59,69 единицы sRGB8. Замена кодека дала ноль. После исправления 14/14 development, 16 admission и восемь sheet-сцен прошли. При фиксированных порогах local max по 64/128/256/512 равен 0,48222 / 0,22742 / 0,10198 / 0,04179. 512 проверен после отклонения 256 при уже пройденном Cycles. До запуска holdout зафиксированы transform, правила пространственного выбора и пороги. После holdout добавлены проверки выделенного процессу бюджета и отказ при разных image payloads в source и target с одинаковым Material ID. CMake Release дал те же решения gates, но другой SHA атласа. Проверка флагов xatlas и разброса пикселей вынесена отдельно.

Промежуточные commits 9c8fc3e (воспроизведение) и 1a79bbb (freeze до новой выборки). Затем проверены 17 аналитических controls на второй картинке, четыре end-to-end holdout, защита ресурсов, cleanup и переносимость. При сборке строгим CMake на 20 texels из 262 144 изменился один уровень RGBA8. После выравнивания флагов FP xatlas четыре сборки дали один SHA. Commit 00f76cc содержит код и тесты, d750125 фиксирует фронтальный вид для сравнения. Первый дополнительный прогон старых controls остановился из-за отсутствия reference B в новом рабочем каталоге. После подключения проверенного B выполнены все 29 групп и отдельная отмена активного процесса. [Контроли](logs/final-controls.log)

## 7. Выполнение поставленных требований

| Требования задания | Статус | Проверка или остаток |
|---|---|---|
| §3–7, расследование и пространственные точки | VERIFIED | Исторический отказ, 11 descriptor вариантов, два Blender и пять полных трасс |
| §8–12, atlas, projection, QA, admission и cube | VERIFIED для bounded fixtures | Четыре разрешения, независимые face IDs, 16 входных конфигураций, все A–F в принятом WebP |
| §13–14, зависимости и стоимость | VERIFIED для одного встроенного buffer | A/B/C после remap, удержание альтернативной привязки, veto незнакомого extension |
| §15 и §18, policy и PBR | IMPLEMENTED как контракты | [Выбор материала](reports/material-contract.md) · [Технические требования к PBR](reports/pbr-readiness.md) |
| §16, §19, §22–23, регрессии и архив | VERIFIED на данном Mac | 18 выполнений CTest, GUI/background, исходные SHA, сборки и автономный verifier |
| §17 и переносимость Windows | BLOCKED / NOT_TESTED | Нет текстурированного Low и нативного Windows-стенда в этом запуске |
| §20–21, практический результат | VERIFIED в лаборатории | WebP с новой UV опубликован при прежних gates. Production SDK 0.6.0 |

## 8. Реализованная функциональность

CPU-кастер вычисляет корректный image-space transform, показывает world/source/target trace, отклоняет противоречивые снимки и опасные co-directed sheets. Независимая оценка сохраняет max/p95/p99 и худшие точки каждого chart. Добавлены аналитические fixtures, material graph inspection, bounded resolution study, dependency-aware cleanup и воспроизводимая проверка приложений. [Полный diff](code-review/implementation.patch)

## 9. Подробности реализации алгоритмов

Угол и источник координат проверены до семплирования. Порядок операций, числовой пример, A/B признаки, ограничения независимости и чтение renderer pixels приведены в [расследовании](reports/AO-026.md). Data-only oracle использует явные rational landmark matrices. Face ID и barycentrics дополнительно проверяются перебором пересечений. Данные RGBA до и после encode отличаются из-за квантования. Geometry, coverage, bytes и post-atlas appearance имеют отдельные свидетельства. [Контракт A–F](reports/material-contract.md) · [Точки](reports/samples.json)

## 10. Архитектурные изменения

Исследовательский executable CMake связан с существующим C++20 SDK и API xatlas. Blender вызывается только внешним QA. Отдельные каталоги staging и SHA при atomic publication исключают замену принятого артефакта. Cleanup работает на новом GLB, сохраняет все material roots и целиком копирует нужные bufferViews/accessors. Для неизвестного потребителя возвращается veto. Лимиты 512 MiB и 60 с применяются к caster; время и память независимого QA измеряются отдельно. [Граф и remap](reports/strict-cleanup.json)

## 11. Изменённые файлы проекта

В `research/material/` изменены bake, color, surface, main, заголовок, CMake/build, oracle/check/study. В `research/material/reliability/` добавлены ab, analytic, blender_probe, filter_control, samples, walls, admission, resolution, cleanup, validate.cjs и evidence. Обновлены README, ROADMAP, PROGRESS, CHANGELOG, архитектура, ADR, матрица поддержки, реестр проблем и индекс бенчмарков. Исторические папки v1–v11 не входят в diff. [Изменения кода от a8041a4](code-review/implementation.patch)

## 12. Эксперименты и исследования

Контролируемые A/B отделяют codec, transform, альтернативный UV, вертикальную ориентацию, отдельные rotation/scale/offset, sampler, correspondence и packing. Тест exact использует LOD в качестве собственного source. Projected использует original при той же target geometry. Для проверки геометрии source против LOD также сравнивались unlit baseline и original. Одинаково декодированные PNG/WebP дали тождественное изображение. Flat с обратным знаком изменил рисунок на 59,69 sRGB8 в среднем. На чёрно-белом переходе Blender дал 128, контрольный linear midpoint — 188. [Изоляция причин](reports/AO-026.md) · [Фильтрация](reports/filter-order.json)

Новая асимметричная картинка и другие UV подготовлены после freeze, включая новую композицию отражения с вращением и рациональный поворот 5/12/13. На знакомых fixtures отдельные повторные прогоны отмечены как regression. На новых full-pipeline проверках приняты bilinear, oblique и combined. Правильный выбор альтернативного UV у override подтверждён аналитически, но nearest сигнал после повторной линейной выборки в 64² даёт max 0,712556, p95 0,052123. Кандидат отклонён. Этот результат сохранён без доводки параметров на holdout. [17 ориентиров](reports/uv-holdout.json) · [Материалы и геометрия](benchmarks/experiments.json)

## 13. Benchmark Results

| Размер | Max RGB | p95 | p99 | Худший Cycles | Результат |
|---|---:|---:|---:|---:|---|
| 64² | 0.482219 | 0.058135 | 0.099692 | 0.021743 | Локальный veto |
| 128² | 0.227425 | 0.017186 | 0.040910 | 0.019868 | Локальный veto |
| 256² | 0.101977 | 0.003875 | 0.015967 | 0.020218 | Локальный veto |
| 512² | 0.041791 | 0.001353 | 0.005480 | 0.020454 | Принят |

Параметры общие. Original 3200 треугольников, 93 944 байта. На target одна компонента, 2560 треугольников, 1361 топологических и 1361 render vertices, 160 boundary edges, одинаковые pivot/bounds. У strict B/C 260 100 покрытых texels, 2044 padding, 1 chart, utilization 99,22%, stretch ratio до 1,705. После преобразования исходной UV плотность до wrap/clamp 47,49 texels/м по площадям, atlas 525,65 texels/м. Исходная UV [0;0,5]×[0;1], scale [1,3;0,8], рисунок 8×8 клеток с периодом пары 16 пикселей. Номинальная длина по осям до clamp 41,6 и 51,2 texels. Локальная ориентация, края и повторная bilinear выборка определяют достижимое качество.

| Строгий профиль, один материал | A. Pass-through | B. Atlas | C. Atlas после cleanup |
|---|---:|---:|---:|
| GLB, байт | 60 664 | 138 216 | 137 828 |
| Активные / неиспользуемые image bytes | 64 / 0 | 77 437 / 64 | 77 437 / 0 |
| Текстуры / render vertices | 1 / 1361 | 2 / 1361 | 1 / 1361 |
| Оценка активных RGBA8 без mip, байт | 16 384 | 1 048 576 | 1 048 576 |

A прошёл собственный final visual gate SDK с худшим masked MAE 0,000249 и IoU 1,0. В отдельной серии material lab original–target при сетке 256² получили IoU 0,997719, target–atlas дал IoU 1,0. [Штатные попытки и ракурсы](reports/pass-through-visual.json) · [Стоимость SDK](benchmarks/pass-through.json)

A получен SDK за 134,1 ms native / 5805,9 ms до publish, peak RSS worker 19 906 560 байт. B потребовал дополнительно 361,7 ms кастера с peak RSS 47 628 288 байт, 709,9 ms Material QA и 5680,3 ms внешних visual checks. У C remap 12,9 ms в полном прогоне, затем повтор независимых проверок, включая 5558,7 ms визуальной проверки. Изолированный запуск compactor дал 15,9 ms, process peak с интерпретатором 59 801 600 байт. Это последовательные этапы с разными границами измерения; timings — одиночные наблюдения. У A атлас отсутствует, его utilization NOT_APPLICABLE. Фактическая VRAM, GPU time и mips NOT_MEASURED. Khronos Validator 2.0.0-dev.3.10 на A/B/C дал 0 errors, 0 warnings; на B одна информационная пометка UNUSED_OBJECT. Пара B/C побайтово одинакова в unlit на обеих версиях Blender.

В замороженном исследовательском профиле B/C имели 138 200 / 137 812 байт. Пиксельные пробы взяты именно из этой пары. Отдельное строгое воспроизведение содержит собственные SHA. [Исходные серии и временные компоненты](benchmarks/experiments.json) · [Финальная сетка](benchmarks/strict-resolution.json) · [Очистка и geometry](reports/strict-cleanup.json) · [Замер compactor](logs/compact-only.log)

## 14. Сравнение с предыдущими версиями

При равных 2560 треугольниках и 128² v11 давал max 0,228596, p95 0,015649 и Cycles 0,341264. Исправление фазы снизило Cycles до 0,019868, а max 0,227425 остался выше 0,08. При 512² достигнуты оба порога и p95. Результат C воспроизведён на прежнем корпусе с 800 → 560, 15 876 projected, 15 772 байт. У Scoop, WebP и куба сохранены принятые числа. [Серии](benchmarks/experiments.json) · [Исторический отказ](logs/historical.log)

## 15. Сравнение с альтернативными алгоритмами

При равном triangle budget pass-through A использует 64-байтный lossless WebP и сохраняет фазу. При равных quality gates B и C принимаются только с более дорогой текстурой 512². Cleanup удаляет 388 байт с учётом метаданных и выравнивания. REUSE предпочтителен на этом target. Эффект на vRAM/время GPU, LOD sharing, remeshing, альтернативный renderer и новая серия Blender Decimate — NOT_MEASURED. Decimate не решает задачу переноса между картами и в исследовательский путь v12 не входит.

## 16. Visual Quality Assurance

На восьми standard views (Cycles CPU 5.2) худшие IoU original–atlas 0,997719 и MAE 0,020454. Дополнительно проверены пары target/repaired/atlas и независимый unlit на обеих версиях Blender. Очищенный и полный atlas дали побайтово равные unlit кадры в каждой версии. На отдельном new nearest/override худшая локальная ошибка превысила порог. [Визуальное сравнение](comparisons/cycles.png) · [Unlit A/B](comparisons/unlit.png) · [Финальные две версии](reports/strict-profile.json)

## 17. Тестирование

| Стенд и проверка | Результат |
|---|---|
| SDK Release, Debug, ASan/UBSan | По 6/6 CTest. [Release](logs/final-sdk-release.log) · [Debug](logs/final-sdk-debug.log) · [Sanitizers](logs/final-sdk-sanitized.log) |
| Research Release CMake, shell Release, Debug и ASan/UBSan | Четыре финальных candidate SHA совпали, bc413308… |
| Blender 4.5.17 / 5.2.0 | Реальные GUI и background; импорт, cancel, fallback, проверка байтов. [GUI 4.5](logs/blender45-gui.log) · [GUI 5.2](logs/blender-gui.log) |
| Linear sampling и binding | 14/14 dev, 17/17 post-freeze; 16 admission, 3 из 4 новых полных кандидатов опубликованы. Ожидаемый локальный veto у четвёртого |
| Новые и исторические контроли | 8 стенок + 9 boundary probes, разные payloads при одинаковом ID, 29 групп, активная отмена, 1 MiB и 1 ms дали разные veto; превышение заданного максимума запрещено. [Лимиты](logs/final-resource-limits.log) |
| Регрессии SDK | Scoop independent/staged и штатный WebP, shell guard, SHA и линия происхождения. [Результаты](reports/sdk-regressions.json) · [Shell](logs/shell.log) |
| Integrity | Пересчёт SHA, repeat B, подмена binding/atlas/source/target, cancel и незавершённая публикация. [Данные](reports/v11-controls.json) |
| Пакет отчёта | Проверка структуры и автономный verifier подтвердили 57 SHA приложений. Порча PNG-маски в копии вызвала отказ. [Журнал](logs/standalone.log). [Инструкция](code-review/reproduce.md) |

## 18. Регрессии

Штатный Scoop LOD0 23 454, staged LOD1 20 754, исходник прежней ревизии. WebP 1280 отклонён, 2560 принят и совпал с SHA штатного v11. При выключенном Shell Guard 12 новых запрещённых контактов, при включённом 0, 33 локальных блокировки. Отдельный pure geometry benchmark reconstruct Scoop и новый полный Fish не запускались. На release с иным режимом FP у xatlas обнаружен сдвиг round-off на 20 texels (максимум 1 RGBA8). После фиксации FP-флагов получена идентичность debug/release/instrumented и отдельной CMake сборки. Старые измерения и их SHA сохранены отдельно, во всех профилях решения gates совпали. [Строгий профиль](reports/strict-profile.json) · [Диагностика старых контролей](reports/v11-controls.json)

## 19. Текущее соответствие техническому заданию

Критерии оригинального ТЗ v1.1. Для неизменившихся требований сохранена предыдущая проверка. Частичное исследование не означает готовности соответствующего этапа к поставке.

### Milestones M0–M14 (§15.1)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| M0 | Research & setup | `PARTIALLY_TESTED` | Три конфигурации SDK, внешний исследовательский probe и аудит | Windows, SBOM и распространение | 6/6 × 3 на Mac, локальные бинарные хеши | Без изменения к v11 |
| M1 | Vertical slice | `PARTIALLY_TESTED` | One-Click со встроенной spatial QA | Windows, разнообразие входов | Две версии Blender GUI/background | Без изменения к v11 |
| M2 | Analyzer/repair | `PARTIALLY_TESTED` | Локальный знак, конфликтующие маски, ограниченная область замены | Безопасное восстановление сложной реальной геометрии | 124 реальных маски и свежий synthetic holdout | Без изменения к v11 |
| M3 | Quality engine | `PARTIALLY_TESTED` | Native, visual, граница, изменение знака и зазора, декодирование | Покрытие художественной геометрии и Windows | 46 → 0, независимые winding и 54 GLB-хеша | Без изменения к v11 |
| M4 | Visibility | `NOT_STARTED` | — | AT07–AT08, holdout render regression; no aggressive deletion for unknown use | NOT_TESTED | Без изменения к v11 |
| M5 | Materials & UV | `PARTIALLY_TESTED` | Reuse/new UV и ограниченный Base Color в отдельном CLI | Полный PBR, независимые реальные модели и интеграция | A/B/C прошли validation | 512² WebP прошёл A–F, A дешевле. Реальные текстурированные Low BLOCKED |
| M6 | Robust reconstruction | `PARTIALLY_TESTED` | Лаборатория локального SDF с фиксированным контуром | Допуск реальной reference, атрибуты, поставка | Одна synthetic validation-область принята, 0/124 Scoop | Без изменения к v11 |
| M7 | Packaging/performance | `NOT_STARTED` | — | AT14–AT20; shared and compatibility packages; resource bounds | NOT_TESTED | Без изменения к v11 |
| M8 | Production v1 | `NOT_STARTED` | — | AT01–AT20 и AT23–AT28 в применимом обязательном объёме, оба native CPU релиза, tested clean/moderate/severe categories, known limitations documented | NOT_TESTED | Без изменения к v11 |
| M9 | HLOD | `NOT_STARTED` | — | AT21; measured runtime advantage on modular village | NOT_TESTED | Без изменения к v11 |
| M10 | Impostors | `NOT_STARTED` | — | AT22, runtime integration and fidelity evidence | NOT_TESTED | Без изменения к v11 |
| M11 | GPU profiling & CUDA | `DEFERRED` | — | AT29 on Windows, fallback, measured end-to-end speedup; no mandatory GPU dependency | Владелец перенёс GPU на более поздний этап | Без изменения к v11 |
| M12 | Metal | `DEFERRED` | — | AT29 on macOS; same contracts and QA; no forced Vulkan layer | Владелец перенёс GPU на более поздний этап | Без изменения к v11 |
| M13 | Linux server | `NOT_STARTED` | — | same CPU corpus, packaging and server resource tests | NOT_TESTED | Без изменения к v11 |
| M14 | Advanced R&D | `NOT_STARTED` | — | only merge algorithms that beat baseline on holdout and pass license checks | NOT_TESTED | Без изменения к v11 |

### Pipeline P00–P15 (§6–7)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| P00 | Snapshot, transaction, preflight | `PARTIALLY_TESTED` | Снимок и staging, подмена выявляется до commit | Recovery, disk-full, hard caps | CLI и GUI | Без изменения к v11 |
| P01 | Decode, canonicalize, normalize | `PARTIALLY_TESTED` | Seam inference по паре рёбер и разрыву атрибутов | Неявные сторонние PartID | UV seam и независимые совпадающие рёбра | Без изменения к v11 |
| P02 | Analyze / classify | `PARTIALLY_TESTED` | GWN на надёжном поясе, раздельные причины отказа | Надёжная авторская семантика | 20/124 устойчивых знаков, 45/124 пригодных границ | Без изменения к v11 |
| P03 | Conservative mesh repair | `PARTIALLY_TESTED` | Штатный conservative repair и исходное происхождение | Безопасный ремонт Fish и новых классов | Повтор Scoop и негативные проверки пакета | Без изменения к v11 |
| P04 | Local / global reconstruction (ветвление, не обязательная операция) | `PARTIALLY_TESTED` | Локальный объёмный ориентир и фиксированный indexed rim | Production P04 и атрибуты | Полный допуск 0/124 на Scoop, одна принятая область на holdout | Без изменения к v11 |
| P05 | Visibility analysis, hidden geometry removal, constraints | `NOT_STARTED` | — | Visibility masks и консервативный отбор скрытых граней | NOT_TESTED | Без изменения к v11 |
| P06 | LOD geometry candidates | `PARTIALLY_TESTED` | Guarded replay с refit и независимый выбор, исследовательский staged LOD1 | Более широкое покрытие seams и нескольких примитивов | Scoop 23 454 → 20 754, независимый LOD1 пропущен | Без изменения к v11 |
| P07 | Geometry QC (до дорогого baking) | `PARTIALLY_TESTED` | После decode проверяются контакты, provenance, стенки, контур, occupancy и объём | Расширенный реальный корпус | Удалены 46 пар, обе стороны контрольной стенки и сквозной канал сохранены | Без изменения к v11 |
| P08 | UV / material plan | `PARTIALLY_TESTED` | Верификация reuse и xatlas с ограничениями по швам | Policy выбора по стоимости, отдельный repack и mips | B, cube 8 → 24 wedges без разрыва | Отделены transform, density, фильтрация и цена A/B/C |
| P09 | Cast channels / bake | `PARTIALLY_TESTED` | EXACT/PROJECTED, native casting RGBA | Остальные каналы, shared materials, AO-026 | A/B/C, отрицательные контроли | Исправлен sampling, 17 аналитических проверок, 25 088 interior sheet texels |
| P10 | Textures / atlas / GPU data | `NOT_STARTED` | — | Atlas, mipmaps, GPU data и texture compression | NOT_TESTED | Без изменения к v11 |
| P11 | Visual QA и candidate selection | `PARTIALLY_TESTED` | Две визуальные фазы над неизменными байтами выбранного файла | Расширить корпус и ракурсы | Scoop LOD0/1, отказ WebP 1 280, shell fallback | Два импортёра Blender/unlit, повтор final standard Cycles |
| P12 | Resolve LOD set | `PARTIALLY_TESTED` | Distinct >=5%, проверяемый fallback при прежних gates | Дополнительные профили и metadata | Scoop staged −11,51%, Fish failed без LOD | Без изменения к v11 |
| P13 | Collision / HLOD / impostor | `NOT_STARTED` | — | Collision proxy и отдельно HLOD/impostors | NOT_TESTED | Без изменения к v11 |
| P14 | Export / decode validation | `PARTIALLY_TESTED` | Декодирование cgltf и привязка SHA к трём пространственным проходам | Дополнительные форматы | Карта происхождения decoded и Khronos 0 errors на шести GLB | Cleanup GLB, все три варианта имеют 0 ошибок Khronos |
| P15 | Commit, report, Blender import | `PARTIALLY_TESTED` | CLI и Blender проверяют evidence обеих стадий | Windows и аварийное восстановление | Два GUI, native validate | Без изменения к v11 |

### Functional requirements F01–F14 (§1.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| F01 | Импорт GLB/glTF и захват выбранной геометрии Blender; пакетный CLI без UI. | `PARTIALLY_TESTED` | Нативный снимок и обработка GLB, автоматический renderer | Полный glTF и batch | Фактические CLI/GUI | Без изменения к v11 |
| F02 | Неизменяемый исходник, резервная копия, восстановление после сбоя. | `PARTIALLY_TESTED` | Источник, snapshot и отдельный пакет | Recovery при аварии и диск | SHA двух входов, GUI signature | Без изменения к v11 |
| F03 | Диагностика сетки, материалов, UV, текстур, трансформаций и видимости. | `PARTIALLY_TESTED` | Инвентарь, карта надёжного знака и надёжности границы | Классификация сложных намерений | 124 записи плюс причины отказов и 54 конфликта | Без изменения к v11 |
| F04 | Безопасный ремонт; локальная реконструкция дефектов; отдельный путь реконструкции тяжело повреждённых поверхностей. | `PARTIALLY_TESTED` | Один проверенный объёмный эксперимент при строгом контракте | Реальное исправление Scoop, атрибуты | 5 v9 crease и 1 новый volume holdout в разных классах | Без изменения к v11 |
| F05 | Выявление скрытой геометрии с консервативной политикой удаления. | `NOT_STARTED` | — | Полное требование | NOT_TESTED | Без изменения к v11 |
| F06 | Атрибутно-зависимое упрощение, сохранение силуэта и критических деталей, независимые кандидаты LOD0–LOD3. | `PARTIALLY_TESTED` | Независимое упрощение, происхождение и локальная проверка, staged LOD1 в эксперименте | Расширение классов допущенных сеток | Scoop independent и staged на общей reference | Без изменения к v11 |
| F07 | UV unwrap/packing, объединение совместимых материалов, перенос PBR-каналов, normal map, AO; сохранение исходных UV там, где это выгодно. | `PARTIALLY_TESTED` | Новая UV, lossless PNG, защита швов и стороны | PBR/normal/AO, merge, mips и реальная validation | Три проверенных сценария и WebP veto | Усилены контроль швов, independent chart QA и выбор стратегии |
| F08 | Оптимизация для GPU: индексные/вершинные буферы, компрессия текстур, mipmaps, экспорт с проверкой совместимости. | `PARTIALLY_TESTED` | Сохранение точного ненормализованного ushort POSITION | Полное GPU packing, текстуры и mip | GLB layout и восемь видов Float32 A/B | Без изменения к v11 |
| F09 | Автоматический контроль геометрии и рендеров; откат или ослабление настроек при дефекте; отчёт о невозможности достигнуть бюджета. | `PARTIALLY_TESTED` | После decode сверка каждой оставшейся пары и exact outside | Production reconstruction QA | Подмена defect, изменение внешней вершины и ложный FaceID | Без изменения к v11 |
| F10 | Выходные LOD, коллизии (для поддерживаемого класса объектов), манифест с ошибкой и правилами переключения, машиночитаемый отчёт. | `PARTIALLY_TESTED` | Manifest 4.0, бюджеты, SHA и проверяемые ссылки на исходные грани | Полные collision и runtime metadata | resolve_manifest, тест staged_package | Без изменения к v11 |
| F11 | Асинхронный worker относительно интерфейса Blender, отмена, прогресс, ограничение RAM/VRAM, воспроизводимые задания. | `PARTIALLY_TESTED` | Остановка при лимите BVH и отмена внутри локальной проверки | Системные лимиты памяти, QA Windows | Тест лимитов, GUI cancel на двух Blender | Без изменения к v11 |
| F12 | Стабильный SDK API, CLI, конфигурация, логирование, версионирование форматов и тесты. | `PARTIALLY_TESTED` | Report/manifest 4.0, IPC 2, CLI intersections | Стабильный публичный C ABI | Native validate и schema | Без изменения к v11 |
| F13 | Полный обязательный CPU pipeline на Windows x64 и macOS ARM64 без CUDA, Metal, Vulkan, сети и установки SDK разработчика. Одинаковые обязательные функции и пороги качества, нативные пакеты для обеих ОС, проверенный CPU fallback. GPU-ускорение поэтапное и опциональное; отсутствие GPU не считается `partial`. | `BLOCKED` | CPU Mac runtime локально проверен | Полный CPU pipeline и нативный parity на Windows | Mac GUI/CLI; нет Win runner | Без изменения к v11 |
| F14 | Определение возможностей системы и устройств до начала задания; лимиты и телеметрия для discrete/unified memory; автоматический выбор backend по этапам; подробный отчёт о реальном исполнении и fallback. Формат выходного ассета не зависит от ОС обработки. | `PARTIALLY_TESTED` | Оценка memory admission и RSS worker/renderer | GPU/VRAM и системный hard cap | Отчёты и стенд M2 Max | Без изменения к v11 |

### Acceptance tests AT01–AT29 (§14.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| AT01 | Один клик Blender | `PARTIALLY_TESTED` | One-click в Blender | Нативная Windows | GUI и background Blender 4.5.17 и 5.2.0 | Без изменения к v11 |
| AT02 | GLB seam split | `PARTIALLY_TESTED` | Шов с разными wedge по проверенному парному ребру | Сложные material islands | UV grid и независимые противоположные рёбра | Без изменения к v11 |
| AT03 | Дубли / degenerate triangles | `VERIFIED` | Контролируемые эквивалентные дубли и доказуемые zero-area удалены | Расширить разнообразие повреждённых meshes | core, CLI duplicate/degenerate; реальные 2/1 zero-area | Без изменения к v11 |
| AT04 | Fold/self-intersection | `PARTIALLY_TESTED` | Отказ при неопределённости, положительный эффект, пересчёт контактов после замены | Реальная допустимая reference и разные поверхности | 46 пар устранены на аналитическом теле, реальные дефекты удержаны | Без изменения к v11 |
| AT05 | Малый hole vs intended portal | `PARTIALLY_TESTED` | Синтетические доверенные сигналы и воздержание | Реальный необязательный источник evidence | 8 сценариев на входах с одинаковым SHA | Без изменения к v11 |
| AT06 | Thin fabric | `PARTIALLY_TESTED` | Отрицательный контроль тонкой оболочки и близких деталей | Реальная ткань и поддержка сложного тонкого ремонта | Оба входа сохранены | Без изменения к v11 |
| AT07 | Скрытый куб в замкнутой коробке | `NOT_STARTED` | — | В static exterior profile безопасно удалён; при interior unknown политика conservative | NOT_TESTED | Без изменения к v11 |
| AT08 | Кладка с видимыми швами | `NOT_STARTED` | — | Hard-delete не добавляет дыр из holdout ракурсов | NOT_TESTED | Без изменения к v11 |
| AT09 | LOD generation | `PARTIALLY_TESTED` | Независимые уровни, последовательный LOD1 как эксперимент | Дальние LOD и разнообразие моделей | Стабильный Scoop LOD0/LOD1, distinct 11,51% | Без изменения к v11 |
| AT10 | UV repack | `PARTIALLY_TESTED` | Нулевой overlap новых charts, padding проверен | Отдельный repack и mip-level bleed | Cube/контрастные острова, masked dilation | Две сборки atlas, независимая проверка padding и подтверждённая стоимость |
| AT11 | Normal transfer | `NOT_STARTED` | — | Known high→low normal fixture корректен на mirrored UV и sharp seams; grazing light QA | NOT_TESTED | Без изменения к v11 |
| AT12 | PBR | `PARTIALLY_TESTED` | Base Color, UV1/transform/factors и alpha | Граф PBR, остальные каналы, разнообразие materials | Decoded shader, MASK и две версии Blender | WebP 512² прошёл. Независимый материал с nearest/override отклонён |
| AT13 | Texture reuse | `NOT_STARTED` | — | Соседние совместимые LOD не создают лишние unique texture sets в shared runtime profile | NOT_TESTED | Без изменения к v11 |
| AT14 | Compression | `PARTIALLY_TESTED` | Один lossless способ упаковки POSITION и decode | Production codecs и target profiles | Scoop packed/float: geometry, visual и Khronos | Без изменения к v11 |
| AT15 | Export roundtrip | `PARTIALLY_TESTED` | Повторный scan GLB и SHA-256 | Больше форматов | WebP, shell, контроль подмены | Без изменения к v11 |
| AT16 | Collision | `NOT_STARTED` | — | Примитив/convex/triangle proxy не перекрывает protected проходы; limits engine соблюдены | NOT_TESTED | Без изменения к v11 |
| AT17 | Failure/retry | `VERIFIED` | Отказ, следующий безопасный кандидат, резерв с обязательной QA | Расширение корпуса | Shell, incomplete, provider failure, v4 selection | Без изменения к v11 |
| AT18 | Cancel / crash / disk full | `PARTIALLY_TESTED` | Отмена во время renderer, отказ процесса и timeout | Disk-full и восстановление всего задания | Worker/GUI и отказ супервизора | Без изменения к v11 |
| AT19 | Malformed input | `PARTIALLY_TESTED` | Malformed/WebP/индексы и перезапуск sanitizer | Fuzz, OOM и hostile corpus | CTest Debug/Release/ASan+UBSan | Без изменения к v11 |
| AT20 | Batch/CLI | `PARTIALLY_TESTED` | CLI и детерминированные fixtures | 100 jobs, утечки, reuse | CLI tests; stress NOT_TESTED | Без изменения к v11 |
| AT21 | HLOD (v2) | `NOT_STARTED` | — | Parent/child selection, portal safety, measured draw calls/culling, shared textures | NOT_TESTED | Без изменения к v11 |
| AT22 | Impostor (v2) | `NOT_STARTED` | — | Holdout views и lighting/alpha QA, shader + metadata совместимы с target | NOT_TESTED | Без изменения к v11 |
| AT23 | Native CPU parity | `BLOCKED` | Проверены локальные macOS CPU fixtures | Обязательный объём AT01–AT20 на обеих ОС | Windows NOT_TESTED | Без изменения к v11 |
| AT24 | Packaging | `PARTIALLY_TESTED` | Проверен ZIP 0.4.0 на двух версиях Blender | Windows и чистые установки | Два GUI и два background | Без изменения к v11 |
| AT25 | Backend failure | `NOT_STARTED` | — | Эмулировать driver/device lost, OOM, timeout, incompatible feature; bounded fallback на CPU из checkpoint или явная typed failure; не публиковать повреждённый output | NOT_TESTED | Без изменения к v11 |
| AT26 | Cross-platform fidelity | `BLOCKED` | Тестовый corpus существует | Запустить идентичный набор и сравнить обе платформы | Windows runner отсутствует | Без изменения к v11 |
| AT27 | Resource accounting | `PARTIALLY_TESTED` | Задокументированы time/RSS для обеих фаз | OS hard memory caps | v3/v4 benchmark | Без изменения к v11 |
| AT28 | OS filesystem / IPC | `PARTIALLY_TESTED` | Фазовый IPC с hash, swap detection | Windows paths и filesystem faults | Контрактные тесты и GUI | Без изменения к v11 |
| AT29 | GPU parity (при выпуске backend) | `DEFERRED` | — | CUDA/Metal сравниваются с CPU reference по operation-level fixtures и end-to-end QA; отсутствие ускорителя не ломает CPU pipeline; ускорение подтверждено полным временем с transfers | Владелец перенёс GPU на более поздний этап | Без изменения к v11 |

## 20. Текущая архитектура проекта

Состояние продукта — C++20 core, CPU/meshoptimizer, независимый CLI и worker, Blender snapshot/import и внешний визуальный provider. SceneAsset хранит отдельно топологию и render wedges. Analysis, консервативный repair, simplification, intersection и quality работают в штатном пути. Локальная реконструкция и новый material path остаются лабораториями. Production зависимости cgltf 1.15, meshoptimizer 1.3, nlohmann-json 3.12.0. Material lab использует pinned xatlas f700c779, Eigen 5.0.1, libpng 1.6.50, libwebp 1.6.0. Пакет SDK 0.6.0 и его граф зависимостей сохранены. CUDA/Metal, публичный C ABI, полноценный PBR открыты.

## 21. Platform Support Matrix

| Платформа | Что проверено |
|---|---|
| macOS ARM64, 15.6.1, M2 Max, 32 GiB | C++20 Apple Clang 17.0.0, Xcode 26.3, CMake 4.5.1, Ninja 1.13.2, Python 3.9.6. SDK и research CPU в трёх конфигурациях |
| Blender 4.5.17 LTS и 5.2.0 LTS | Импорт ZIP SDK 0.6.0 и regression GUI/background. Unlit импортёр на обеих версиях, standard gates в 5.2 |
| Windows x64 / MSVC | Цель SDK. CMake, пути dependencies и ветвь Windows RSS предусмотрены. Нативная сборка, hard links/NTFS, cancel, Blender и тесты NOT_TESTED |
| macOS 14, Linux, CUDA, Metal | NOT_TESTED. Фактическая VRAM и GPU time NOT_MEASURED |

## 22. Известные проблемы и технический долг

Реестр на момент закрытия. Дата первых свидетельств и этого среза 2026-12-02, номера первых отчётов сохраняют происхождение. AO-026 имеет воспроизводимое исправление на синтетическом WebP, обязательная реальная выборка отсутствует.

| ID | Первый отчёт | Приоритет | Проблема и свидетельство | Влияние и критерий решения | Статус |
|---|---|---|---|---|---|
| AO-001 | v1 | P1 | Windows x64 имеет presets/CI, native build/run NOT_TESTED. Доступного remote/runner не было. | Подтвердить нативную сборку, одинаковый corpus/QA и установку Blender ZIP на Windows. | BLOCKED |
| AO-002 | v1 | P1 | Alcove отклонён в 0.1.0. Поддержка двух texture extensions проходит на фикстуре 0.2.0, полный asset не проверен. | Прогнать alcove на Windows с фиксацией лимитов, времени, GLB validation и визуального сходства. | OPEN |
| AO-003 | v1 | P1 | На v1 0/12 полный успех. v2 дал два частичных выхода и сокращение до 5,71%/1,20% в новой ограниченной выборке. | В v4 Scoop достиг 39,51%, Fish 9,35%. В v5 старый Scoop LOD0 отклонён. В v6 новый Scoop дал 26,14% и staged LOD1, а Fish завершился без LOD. Широкий корпус и дальние LOD требуют проверки. | OPEN |
| AO-005 | v1 | P1 | Visual QA 0.2.0 работает отдельной командой и не влияет на штатный Optimize Asset. | 0.3.0 worker требует selection и holdout, выполнены WebP E2E и модальный Optimize Asset на двух Blender. | RESOLVED |
| AO-006 | v1 | P2 | GLB writer может преобразовать KHR_mesh_quantization в float32, увеличивая bytes при меньшем triangle count. Scoop LOD0 318 180 → 369 880 байт. | На исходной решётке UINT16 проверено точное кодирование с декодированием и восьмью ракурсами. Для других типов и material-heavy моделей остаётся OPEN. | OPEN |
| AO-007 | v1 | P1 | AT04 требует диагностики и безопасного исправления пересечений. | v5 проверяет всю поддерживаемую статическую сцену и регистрирует происхождение пар. В v7 четыре оболочки Scoop устранили зарегистрированные контакты ценой объединения 11 компонентов в один. В v8 локальный fit исправил три складки на holdout. Для Scoop из 124 регионов допущено 0. В v9 устранены 288 пар на новом синтетическом holdout. Для выбранного R5363 две стороны не подтверждены. Открыты реальный безопасный ремонт и Windows. | OPEN |
| AO-008 | v2 | P1 | Fish имеет одно защищённое non-manifold ребро. Причина неоднозначных дыр часто неизвестна из одной геометрии. | Fish сохранил защищённое ребро. В 0.4 менее агрессивный LOD0 прошёл финальный контроль. В v6 native intersection veto отклонил оба геометрически допустимых плана. В v7 на снимке обнаружены четыре грани 1004–1007 у ребра 530–541. Выбор соединения листов неоднозначен. | OPEN |
| AO-009 | v1 | P2 | Неполная проверка RAM budgets, disk-full, crash/stale lock, OOM и восстановления. | Нагрузочные/инъекционные сценарии с измерением ресурсов и без corrupt output. | OPEN |
| AO-010 | v1 | P2 | macOS 14 — deployment target; запуск на чистой 14.0 и distribution signing не подтверждены. | Установить deployment ZIP на чистой поддерживаемой системе, проверить update/uninstall и подпись. | OPEN |
| AO-011 | v1 | P1 | В 0.1.0 worker мог вернуть partial без LOD. | В 0.2.0 отдельные CLI tests подтвердили failed/exit 4 без valid LOD0 и явную метку совместимого fallback. | RESOLVED |
| AO-012 | v1 | P2 | Не хватает текстурированного AI-корпуса, WebP проверен на контролируемом fixture. | Добавить несколько разрешённых реальных моделей с материалами, alpha и UV. Повторить визуальные проверки. | OPEN |
| AO-013 | v2 | P2 | Операции repair/retries могут увеличить время/RSS. Сопоставимого A/B производительности нет. | Есть измерения 0.2/0.3 с отдельным временем worker/renderer на Scoop. Для устойчивых оценок нужны повторы и Windows. | OPEN |
| AO-014 | v1 | P2 | Нет подтверждённых стабильного SDK API/ABI и batch stress. | Определить публичный контракт и выполнить long-run tests на обеих ОС. | OPEN |
| AO-015 | v2 | P1 | На WebP-фикстуре 40% native pass имел IoU 0,99430 и провалил LOD0 visual threshold 0,995. | Зафиксирован реальный WebP E2E regression. 1280 отклонено, 2560 принято после двух фаз. | RESOLVED |
| AO-016 | v1 | P1 | В раннем ZIP отсутствовал execute bit; первоначальная версия модального кода читала отсутствующий Event.timer. | Исправлены запуск копии worker и TIMER polling. GUI smoke и отмена прошли на Blender 4.5.17 и 5.2.0, повторены в v2. | RESOLVED |
| AO-017 | v2 | P2 | Расширены обязательные поля и статусы JSON при том же `schema_version = "1.0"`. Клиенты 0.1.0 не проверены. | Новые manifest/report/events используют 2.0, старые и смешанные версии отвергаются. Контракт, схемы и тесты миграции включены в 0.3.0. | RESOLVED |
| AO-018 | v3 | P2 | Дальние proposals оставляют мало доступных соседних surviving vertices. | Лучший geometry-допустимый дополнительный план v4 дал 19 848 треугольников. В v6 staged дал 20 754 после 23 454 на Scoop. Открыты переносимость на другие модели и дальние уровни. | OPEN |
| AO-019 | v3 | P1 | Для Fish на диагональном holdout появилось 7 новых enclosed pixels. | На записанном снимке результат зависит от alpha threshold. Причина конкретного просвета в 3D остаётся неопределённой. Допустимая альтернатива прошла финальный контроль. | OPEN |
| AO-020 | v4 | P2 | Подготовка резервов увеличивает native time Scoop в наблюдаемом прогоне. | В v6 измерены раздельные времена refit, narrow и полных проверок. Нужны серии на одном стенде и сокращение стоимости резервов. | OPEN |
| AO-021 | v5 | P1 | Все три плана Scoop отклонены. При изменении контактирующих граней может потеряться доказательство наследования. | В 0.6.0 Scoop LOD0 23 454 прошёл исходные пороги, обе фазы Cycles и три проверки контактов. Расширение покрытия остаётся в AO-007. | RESOLVED |
| AO-022 | v7 | P1 | Два побайтно идентичных входа сферы допускают противоположную авторскую разметку апертуры. Локальный метод предлагает одинаковое заполнение. | Лаборатория v8 одинаково воздерживается без свидетельства, проверяет конфликт и неподтверждённый источник. Достоверная декларация доступна лишь в синтетике. Для SDK нужен реальный источник данных и проверка допустимости. | OPEN |
| AO-023 | v7 | P1 | Четыре оболочки Scoop сливают 11 компонентов в один, лучший IoU 0,97668. На контролях страдают зазоры и открытые листы. | Получить пригодную reference при сохранении компонентов, формы и конструктивных проёмов, проверить эффект перед упрощением. | OPEN |
| AO-024 | v8 | P1 | Единый гладкий граф над локальной плоскостью не имеет подтверждённой опоры ни в одном из 124 регионов Scoop. На трёх лучших участках затрагиваются защищённые особенности, нормали расходятся. | В v9 сохранение обеих сторон, линии и внешней геометрии проверено на 5/5 отложенных синтетических повреждениях. На R5363, R6153 и R5206 две устойчивые стороны не выделены. Из семи структурно подходящих регионов четыре не исследованы. Для закрытия нужен принятый ремонт реального дефекта и проверка на нескольких ассетах. В v10 область применимости объёмного метода на Scoop также оказалась пустой. v9 | OPEN |
| AO-025 | v10 | P1 | Устойчивый знак около внешнего пояса не гарантирует корректную замкнутую область или сохранение тонких стенок. У 8/124 регионов Scoop одновременно пригодны пояс и контур, 0 допустимы для объёмного ремонта. | Для закрытия нужен независимый реальный пример с подтверждённой внутренней стороной, сохранением стенок и корректным швом при тех же QA. Подтвердить покрытие на дополнительных Low-ассетах. | OPEN |
| AO-026 | v11 | P1 | WebP reprojected atlas при 100% корректном interior mapping имеет local max linear RGB 0,22860 и худший Cycles MAE 0,34126. | В v12 исправлен общий знак UV-поворота native/oracle, выделены ошибка дискретизации и порядок фильтрации Blender. На 512² новый WebP atlas прошёл max 0,04179 и Cycles 0,02045. На новых fixtures есть обоснованный локальный veto. Для закрытия всё ещё требуется перенос на нескольких реальных материалах. v12 | OPEN |

## 23. Максимальная автоматизация — One-Click Pipeline

| Компонент Optimize Asset | Режим 0.6.0 |
|---|---|
| Snapshot, preflight, classification | Автоматически снимает выделение, запускает отдельный CPU worker, читает GLB и original inventory. |
| Repair | Консервативные изменения, карта граней и углов, repaired → original проверяется целиком. Семантически неопределённый контакт может остаться только с доказанным происхождением. |
| Geometry / LOD | Независимый поиск по умолчанию. На поддерживаемой поверхности при наличии исключительных контактов автоматически применяется combined. Staged LOD1 используется по явному параметру visual host. |
| QA | Native, decoded, SHA, geometry, topology, sampled Cycles, final veto. Без visual provider CLI явно помечает geometry_only. |
| Отмена, результат и резерв | UI прогресса и отмены, транзакция, отдельная коллекция, fallback только при прохождении всех применимых проверок. При отсутствии допустимого LOD0 публикуется диагностика failed без выходного LOD. |
| UV, materials, visibility, GPU | Действующие атрибуты передаются. Visibility removal, генерация атласов, casting и GPU ожидают своих этапов. |
| Исследовательский P04 | Отдельный CPU-стенд, слепое построение, новый GLB и отчёт. Для Scoop публикации нет. В Blender действует conservative repair SDK 0.6.0. |
| Material casting | Отдельный исследовательский executable и управляющий QA-runner. Выбор reuse/new задаётся экспериментом. Штатный Optimize Asset использует pass-through. |

В v12 на уровне исследования документированы REUSE, REPACK, REPROJECT, RETAIN_ORIGINAL, REJECT. У кнопки Optimize Asset режим прежний. Ценовой выбор на WebP отдаёт предпочтение проверенному pass-through. [Контракт](reports/material-contract.md)

## 24. Итоговая оценка выполнения задачи

**COMPLETED** для объёма v12. Расхождение локализовано, исправление проверено на других UV и материалах, положительный WebP достиг прежних порогов. Доказаны работоспособность и стоимость в ограниченном статическом профиле; одна новая модель корректно отклонена. Реальный textured Low — BLOCKED (у Scoop нет встроенной активной текстуры, отдельная PNG не определяет её привязку). AO-026 OPEN по сохранённому критерию нескольких реальных материалов. Windows NOT_TESTED. Распространение material backend и полноценный PBR DEFERRED до отдельного решения.

## 25. Independent Technical Review

Проверить знак поворота относительно ориентира Khronos, ограничения двух Blender одного семейства, порядок sRGB interpolation, и достаточность семи точек на грань. Пересчитать ground-truth face и четыре texture taps по выборке. Проверить remap второго материала, отказ неизвестным consumers и сопоставимость затрат A/B/C при одинаковой геометрии. Вне покрытия остаются полутона других renderer, малые зоны между probes, разные авторские материалы, mip-поведение и файловая система Windows. [Автономная проверка](code-review/verify-evidence.py) · [Инструкции и scope проверки](code-review/reproduce.md)

## 26. Рекомендуемые следующие этапы

Для рассмотрения владельцем и консультантом. P1 — получить несколько компактных текстурированных Low с известными material bindings и проверить цену и сохранение деталей при тех же порогах. P1 — провести нативный Windows build/test этого commit с двумя типами sampler и прерыванием. Для дальнейшего PBR сначала получить аналитический контроль tangent handedness и mirrored seams, затем утверждать перенос каналов. Решение о production integration зависит от этих результатов. [Контракт готовности PBR](reports/pbr-readiness.md)
