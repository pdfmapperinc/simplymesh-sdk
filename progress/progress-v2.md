# AI Asset Optimizer SDK — Progress Report v2

## 0. Метаданные отчёта

| Поле | Значение |
|---|---|
| Номер | 2 |
| Начало работы / последнее обновление исторического этапа / закрытие | 2026-12-02 / 2026-12-02 / 2026-12-02. Точное время начала NOT_RECORDED |
| Восстановление записи | 2026-12-02. Git, оригинал приложения, сообщение владельца, предыдущий PROGRESS.md, JSON, тесты и PNG |
| Статус | PARTIAL, исторический этап закрыт |
| SDK до / после | 0.1.0 / 0.2.0 |
| Ветка | `main` |
| Начальный commit | `2e983ee684a0d1d5eb2f0f4f7597cb6ce8933719` |
| Конечный commit реализации и тестов | `28a5a4145b8f255c5b1904bbe935631870e7840b`. Native P02/P03 и регрессии также в `c6b7dcb7ecef31d06d5d28f533bae6525c90a461` |
| Рабочая директория на закрытии | Отслеживаемые файлы зафиксированы; пользовательские модели остались вне Git |
| ТЗ | AI Asset Optimizer SDK, редакция 1.1 |
| Milestone | M2 Analyzer/repair и начальный M3 Quality engine |
| Предыдущий отчёт | [v1](progress-v1.md), SDK 0.1.0 |
| Платформы | Mac Apple M2 Max, macOS 15.6.1 ARM64, Blender 4.5.17 и 5.2.0 LTS |
| Сборки | Apple Clang 17.0.0, CMake 4.5.1/Ninja. Debug, Release и Debug с ASan/UBSan |

# ЧАСТЬ I. ПОСТАВЛЕННАЯ ЗАДАЧА

## 1. Оригинальный текст задания

### Приложенный текст задания

~~~~text
Первый вертикальный срез принимаю как работающий прототип инфраструктуры на macOS ARM64, но не как завершённый M0/M1 для обеих платформ и не как готовый оптимизатор AI-моделей.

Продолжай разработку существующего проекта AI Asset Optimizer SDK с коммита `2e983ee`, руководствуясь техническим заданием v1.1, AGENTS.md, ROADMAP.md и PROGRESS.md.

**Главная цель следующего этапа — повысить качество автоматической обработки реальных AI-generated моделей, а не просто увеличить количество реализованных функций.**

Текущий результат на корпусе из 12 Meshy GLB неудовлетворителен для конечного продукта: 0 полностью успешных обработок, 3 частичных результата, 8 моделей без принятых LOD и 1 неподдерживаемый вход.

Необходимо перейти к M2 — Analyzer/Repair, одновременно реализуя необходимые базовые компоненты M3 — Quality Engine.

### 1. Исследование текущих проблем

Перед изменением алгоритмов изучи существующий код, индивидуальные JSON-отчёты, summary.json и результаты бенчмарков.

Для каждой из 12 моделей установи:

- Причины отказа каждого LOD.
- Количество геометрических и render-вершин.
- Количество компонентов и граничных рёбер.
- Non-manifold edges и vertices.
- Дубликаты вершин и треугольников.
- Вырожденные треугольники.
- Нарушения ориентации поверхности.
- Наличие UV-швов и разрывов топологии.
- Количество заблокированных simplifier вершин и причины блокировки.
- Распределение геометрической ошибки.
- Реальную причину невозможности более агрессивного упрощения.

Разделяй дефекты исходника, дефекты, внесённые оптимизатором, ошибки импорта и потенциальные ложные срабатывания QA.

Сохрани baseline текущего коммита для последующих сравнений.

### 2. Реализация Smart Mesh Analyzer — P02

Разработай полноценный модуль анализа геометрии в независимом C++20 SDK.

Реализуй:

- Spatial hashing.
- Edge incidence и adjacency.
- Connected components.
- Boundary loops/chains.
- Non-manifold edges и bow-tie vertices.
- Duplicate и degenerate triangle detection.
- Orientation consistency.
- Анализ размеров и формы треугольников.
- Выявление подозрительных островков.
- Диагностику UV, нормалей и материалов.
- Классификацию рисков и защищённых областей.
- Машиночитаемый AnalysisReport.

Используй масштабно-зависимые допуски согласно ТЗ. Анализ не должен модифицировать входную модель.

### 3. Реализация Conservative Mesh Repair Engine — P03

Создай модуль автоматического безопасного восстановления рабочей копии модели.

Реализуй:

- Удаление эквивалентных дубликатов треугольников.
- Удаление неиспользуемых вершин.
- Безопасное объединение совместимых геометрических вершин.
- Удаление действительно вырожденных треугольников.
- Исправление согласованности ориентации граней.
- Разделение неоднозначных non-manifold vertex fans, где это безопасно.
- Консервативное восстановление случайных разрывов.
- Заполнение только небольших уверенно случайных отверстий.
- Сохранение UV-швов, нормалей, материалов, PartID и защищённых границ.

Не удаляй компоненты только из-за малого размера.

Не объединяй самостоятельные детали только из-за пространственной близости.

Не закрывай окна, двери, проёмы и намеренно открытые поверхности.

Не выполняй глобальное сглаживание, destructive voxel remesh или принудительное превращение всех моделей в watertight meshes.

После каждой операции выполняй необходимые проверки инвариантов. Если операция ухудшает модель, откатывай её.

Сохраняй source_original, source_repaired, mapping, repair_mask и отчёт обо всех исправлениях.

### 4. Улучшение Adaptive Simplification Engine

Интегрируй восстановленную reference-геометрию в существующий reduction pipeline.

Исследуй настройки meshoptimizer, attribute weights, error limits, selective locking и поддерживаемые выбранной версией библиотеки режимы.

Реализуй автоматический выбор параметров на основании результатов Mesh Analyzer.

Генерируй ограниченное количество независимых кандидатов каждого LOD.

Выбирай наиболее лёгкий кандидат, прошедший все обязательные проверки качества.

При отказе автоматически пробуй менее агрессивное упрощение либо другую безопасную конфигурацию.

Не ослабляй quality gates исключительно ради красивых показателей сокращения полигонов.

Если невозможно достичь требуемого бюджета, возвращай лучший проверенный вариант с соответствующим статусом и диагностикой.

Исправь контракт статусов согласно P12: если оптимизация невозможна, но валидный original-compatible LOD0 доступен, допускается явно обозначенный fallback. Если валидного LOD0 нет, возвращай failed, а не partial с пустым набором LOD. Не учитывай неизменённый fallback как успешную оптимизацию.

### 5. Начальная реализация Visual Quality Engine — M3

Расширь существующую независимую BVH-проверку.

Реализуй воспроизводимый сравнительный рендеринг исходника, repaired reference и оптимизированных кандидатов.

Для первого этапа допустимо использовать Blender headless как внешний reference renderer, не создавая обязательную зависимость независимого C++ ядра от Blender.

Необходимо измерять:

- Silhouette IoU.
- Симметричную геометрическую ошибку.
- P95, P99 и максимальное измеренное отклонение.
- Отклонение нормалей.
- Появление новых видимых отверстий.
- Изменения внешнего вида текстурированных моделей.

Используй одинаковые камеры, свет, материалы и параметры рендеринга. Сохраняй изображения Before/After/Difference и применяй дополнительные holdout-ракурсы.

Не выдавай ограниченный набор рендеров за доказательство полного отсутствия визуальных дефектов.

### 6. Расширение совместимости GLB

Реализуй корректную обработку KHR_texture_transform и EXT_texture_webp для модели alcove.

Проверь сохранение текстурных трансформаций, материалов и внешнего вида после roundtrip и оптимизации.

Не игнорируй обязательные расширения GLB ради успешного импорта.

Для выходного формата обеспечь совместимость с целевыми версиями Blender.

### 7. Повторное тестирование реальных моделей

После реализации повторно обработай все 12 исходных Meshy GLB.

Сравни результаты с коммитом 2e983ee и Blender Decimate.

Для каждой модели сформируй таблицу:

- Исходное количество треугольников.
- Количество обнаруженных и исправленных дефектов.
- Количество треугольников после ремонта.
- Количество треугольников LOD0–LOD3.
- Процент сокращения.
- Геометрические и визуальные метрики.
- Количество оставшихся дефектов.
- Время обработки.
- Peak RAM.
- Количество повторных попыток.
- Итоговый статус.
- Причины оставшихся ограничений.

Поскольку большинство текущих Meshy GLB не содержит встроенных материалов и текстур, добавь отдельный корпус текстурированных AI-моделей для проверки сохранения внешнего вида. Синтетические модели сохраняй как контролируемые regression fixtures.

Сравнивай алгоритмы как при одинаковом бюджете треугольников, так и при одинаковых ограничениях качества.

### 8. Кроссплатформенность

Сохраняй нативную архитектуру Windows x64 и macOS ARM64.

Запусти существующий Windows CI при наличии доступного runner или GitHub remote. Если доступа нет, явно зафиксируй блокер и продолжай платформенно-независимую разработку, не заявляя о проверенной поддержке Windows.

Не переделывай проект в macOS-only решение.

### 9. Критерии завершения этапа

- Реализованы P02 и безопасная часть P03.
- Пройдены применимые тесты AT02–AT05 согласно ТЗ.
- Все ранее проходившие regression tests продолжают работать.
- Реализован начальный визуальный QA.
- Получены измеряемые результаты на исходном корпусе.
- Неизменность всех исходников подтверждена.
- Нет фиктивных success-статусов.
- Повышена доля моделей с действительно полезным результатом без ухудшения качества.

Предлагаемый экспериментальный ориентир — получить хотя бы один действительно оптимизированный валидный LOD для большинства текущих Meshy-моделей. Это исследовательская цель, а не разрешение снижать пороги качества.

### 10. Ограничения текущего этапа

Пока не реализовывай глобальную SDF-реконструкцию, сложный remeshing, HLOD, impostors, CUDA, Metal и ML.

Не добавляй тяжёлые зависимости без обоснования и проверки необходимости.

Не переписывай работающие компоненты без доказанной причины.

Продолжай работу самостоятельно, выполняя небольшие проверяемые этапы и Git-коммиты.

В конце обнови PROGRESS.md, ROADMAP.md, README.md, документацию архитектуры и отчёт бенчмарков. Собери новую версию Blender Extension.

Предоставь реальные результаты сборок и тестов, сравнительные изображения и точное описание оставшихся проблем.

Приступай непосредственно к реализации, а не к составлению очередного плана.
~~~~

### Уточнение владельца к прогону

~~~~text
как ты уже мог заметить, я добавил тестовые 3д модели в папку Tets AI glb models, где лежат несколько уровней сложности моделей, давай пока что ограничимся в тестах на Low Level и если все хорошо идет то аккуратно переходим на Medium Level, а тяжелые проекты будем тестировать на моем Windows компьютере, там очень серьезное железо стоит, которое потянет все, итак переходим к следующему этапу
~~~~

## 2. Интерпретация задачи

Основание — проверенный на Mac вертикальный срез 0.1.0 с низкой полезностью на реальных Meshy. Цель — исправлять доказуемые дефекты в новой копии и уменьшать треугольники после проверки формы и структуры. Поддержать исходные UV, материалы, атрибуты и координаты. Добавить диагностируемый fallback и начальный визуальный контроль, сохранив независимость C++ от Blender. Базовые WebP и KHR_texture_transform требовались для совместимости GLB.

Уточнение владельца ограничило новые прогоны реального корпуса. Сначала один доступный Low Level Scoop, затем один пилот Medium Level после прохождения проверки. Medium UP, Top и полный alcove отложены для Windows. Метрики всех 12 доступны как исторический снимок 0.1.0; отсутствующие тогда поля из него нельзя восстановить без повторного прогона. CUDA, Metal, SDF, сложный remeshing и ML вне итерации.

## 3. План реализации

План восстановлен из фактической последовательности. Отдельный плановый файл до работы NOT_RECORDED.

1. Сохранить бинарный baseline 0.1.0 и журналы 12 моделей, воспроизвести Scoop, изучить причины отказов независимой QA.
2. Реализовать topology analysis и подтверждённый локальный repair, provenance и copy-on-write. Покрыть швы, дубли, нулевую грань, winding, fans и защищённые отверстия.
3. Повторно использовать имеющийся meshoptimizer, добавив локальные блокировки и ограниченные альтернативные попытки. Исправить пустой `partial`.
4. Добавить P99 и направленный P95, отдельный Blender Cycles CPU, восемь камер с holdout и визуальные различия.
5. Проверить GLB расширения на контролируемой фикстуре, измерить новый Low и перейти к ограниченному Medium пилоту по визуальному gate. Собрать и проверить новый ZIP.

Отклонение от запроса в приложении — вместо повторного прогона всех 12 применено последующее ограничение владельца. Автоматическое доказательство семантики отверстия недостижимо по одной геометрии: закрытие одиночной петли допускается только с внешним подтверждением. Visual QA вынесена как внешний шаг и ещё не управляет штатным выбором LOD. Риск перезаписи исходника исключался сравнением SHA-256 и побайтовой сверкой snapshot.

## 4. Критерии приёмки задачи

| Вид | Критерий |
|---|---|
| Обязательный | Сохранён проверенный baseline, отчёт различает исходные и новые дефекты, причины budget/QA отказа и ошибки импорта |
| Обязательный | P02/P03 исправляют только доказуемые дефекты. Нативные tests на пригодных goldens, отсутствие изменения source, корректный corner mapping |
| Обязательный | LOD0–LOD3 сравниваются с одной repaired reference. Нет ложного успеха. Fallback отмечен. Отказ без LOD0 имеет код 4 |
| Обязательный | Воспроизводимые рендеры с holdout и метриками. Метрики сцен и статусы native/visual сохраняют отдельное фактическое значение |
| Обязательный | Low проходит первым. При положительном результате допустим ограниченный Medium pilot. Тяжёлые модели зарезервированы для Windows |
| Желательный | Проверить WebP/texture трансформации и более полезную редукцию на реальных Meshy под прежними gates |
| Экспериментальный | Измерить прирост числа полезных LOD и объяснить пределы. Успех на большинстве исходного корпуса требовал бы разрешённого нового массового прогона |
| Долгосрочный | Интегрировать visual gate и локальную реконструкцию в Optimize Asset, подтвердить Windows и тяжёлые ассеты |

# ЧАСТЬ II. ФАКТИЧЕСКИЙ ПРОГРЕСС

## 5. Executive Summary

В 0.2.0 нативные P02/P03 анализируют и консервативно исправляют топологию, записывают карты граней/углов и сохраняют source. Scoop перешёл с 0 до 4 сокращённых LOD, лучшее снижение треугольников 5,71%, худший IoU 0,99978 в восьми ракурсах. Fish-drying rack дал один LOD и 1,20%, с одним оставшимся non-manifold ребром. У обеих моделей ноль обнаруженных новых enclosed pixels в отобранных видах. Порог визуального QA превышен в первом агрессивном варианте WebP fixture по IoU, мягкий вариант прошёл. Новый ZIP проверен на двух версиях Blender на ARM64. Windows и широкий/E2E визуальный контроль ещё открыты, запрошенные бюджеты на двух Meshy не достигнуты.

## 6. Хронология выполнения задачи

| Шаг | Действие и проверка |
|---|---|
| 1 | Сохранены бинарный baseline `2e983ee`, исторический 12-model summary, архив кандидатов и SHA Scoop. Воспроизведён пустой `partial`. Причины включали новые non-manifold edges, изменение границ и превышение ошибки |
| 2 | P02 edge/fan analysis и P03 исправили у Scoop две нулевые грани и разделили 177 уже обнаруживаемых после их удаления fans. Равные координаты импортируются по противоположным рёбрам, чтобы точечный контакт сам по себе не склеивал части |
| 3 | meshoptimizer получил локальную блокировку вокруг новых дефектов и ограниченные варианты. Связность и provenance перепроверены после экспорта. Структурная QA приняла 4 LOD Scoop. Отказы более агрессивных кандидатов сохранены |
| 4 | Запущены восемь одинаковых ракурсов Cycles CPU, включая два holdout. Ранний цветовой pipeline считывал PNG байты как линейные, что исправлено явным sRGB decode. Финальные рендеры пересобраны после корректировки света, IoU повторно подтверждён |
| 5 | После прохождения Scoop выполнен один новый пилот Medium Level Fish-drying rack. Исправлены одна нулевая грань и 97 fans. Осталось одно non-manifold ребро. Дополнительный Medium не запускался |
| 6 | WebP/texture transforms прошли roundtrip. Скольжение thin textured fixture дало IoU 0,99430 на 40% бюджета. Выбран повторный запуск с 80%, IoU 0,99772. Natively принятое сокращение и независимый визуальный verdict сохраняются отдельно |
| 7 | Выполнены повторные native/sanitizer/GUI тесты и собран ZIP 0.2.0. Коммиты `c6b7dcb` и `28a5a41` |

## 7. Выполнение поставленных требований

| ID | Требование | Статус | Реализовано / осталось | Подтверждение и ограничения |
|---|---|---|---|---|
| 1 | Исследовать 0.1.0 и сохранить baseline | PARTIALLY_TESTED | Архив 12 отчётов, исходный бинарник и rerun Scoop. У исторических файлов отсутствовали fans/locks/P99 | Исторические причины в §13 v1; новые подробные отчёты только у двух моделей |
| 2 | Smart Mesh Analyzer P02 | PARTIALLY_TESTED | Spatial hashing, edge incidence, adjacency, components, loops/chains, bow-tie, geometry/attribute stats, классы риска | core и inspect. Полная семантическая классификация, self-intersection predicates открыты |
| 3 | Conservative Mesh Repair P03 | PARTIALLY_TESTED | Эквивалентные дубли, unused, совместимые wedges, zero area, local winding, split fans, hints для малого зазора, mapping/mask | core и CLI goldens, Scoop/Fish. Нет автоматической классификации произвольных отверстий или полноценного AT04 |
| 4 | Adaptive simplification, качество и статусы | VERIFIED | До 15 попыток на примитив/уровень, independent repaired reference, fallback flag, `NO_VALID_LOD0` | Контролируемые negative cases, принятые LOD с флагом false, exit code 4 на полностью вырожденном входе. Рыночная степень сокращения остаётся открытой |
| 5 | Начальный Visual QA M3 | PARTIALLY_TESTED | BVH P99 и directional P95, CPU Cycles, восемь ракурсов, holdout/gap/RGB metrics, PNG | Реальные модели и синтетика. Renderer вызывается отдельно от native worker |
| 6 | WebP и texture transforms для alcove | PARTIALLY_TESTED | Поддержка двух расширений и сохранение их payload; success на компактной фикстуре | Две версии Blender для roundtrip. Full alcove NOT_TESTED после свежей реализации |
| 7 | Повторный прогон реальных моделей | PARTIALLY_TESTED | Scoop и Fish, сравнение с 0.1.0, Decimate для Scoop | Остальные 10 отложены из-за нового порядка владельца. Текстурированный AI-корпус отсутствует |
| 8 | Кроссплатформенность | BLOCKED | Сохранена Windows x64 конфигурация, макосный путь работает | Нет Windows runner/remote; Windows NOT_TESTED |
| 9 | Завершение M2 и начального M3 | PARTIALLY_TESTED | Регрессии, измеримое улучшение Scoop, SHA, часть AT02–AT05 | Остались AT04, широкое покрытие corpus, более глубокая редукция |
| 10 | Ограничить зависимости и выпустить ZIP | VERIFIED | Новый локальный ZIP, документация, две версии Blender. Переработка работающего Core ограничена необходимыми этапами | Не добавлены OpenVDB, CUDA, Metal или тяжёлые runtime зависимости |

## 8. Реализованная функциональность

- `MeshAnalysis` и `MeshRepair` в C++20. SceneAsset хранит топологические вершины, пер-угловые атрибуты и параметры масштаба UV при texture transform.
- P02 анализирует структуру, безопасные совпадения, области границ и degeneracy. P03 изменяет только доказуемые источники дефектов, защищает неоднозначные зоны и пишет repaired reference, original snapshot, face/corner mapping и repair mask.
- Worker ведёт стадии P02/P03, диагностирует причины новых дефектов, объединяет адаптивные locks и возвращает структурно проверенный лучший LOD. CLI сохраняет диагностику для `failed`. Blender отображает fallback или failure, сохраняет доступ к отчёту и импортирует принятые уровни.
- Quality Engine сохраняет симметричные P95, P99, maximum, directional P95 и normal/UV. Дополнительные проверки ловят новые fan/coincident faces и изменения edge-connected components. Отдельный visual renderer пишет карты различий.
- Partial scope — поддержка статических WebP/texture transforms с локальными ограничениями; не выполнены восстановление складок, общий semantic hole fill, модельные GPU backend, reconstruction, material casting, unwrap, texture optimization и collision.

## 9. Подробности реализации алгоритмов

| Компонент | Вход, метод, параметры, условия, выход и предел |
|---|---|
| GLB/SceneAsset | cgltf 1.15 плюс собственный writer и nlohmann-json 3.12.0#2. Импорт восстанавливает геометрическую связь только для однозначной пары противоположно ориентированных точных boundary edges. Совпадающие точки сами по себе не склеиваются. Corner wedge и UV metadata остаются отдельными; roundtrip сверяет соответствие индексов modulo remap, world transform, PBR payload, bytes images. Limits 512 MiB и 12 млн accessor elements |
| Mesh Analysis | Собственные edge incidence, union-find components/fans, boundary grouping, shape/zero-area stats. Spatial hash с шагом `1e-7 × D`, поиск соседних ячеек и бюджет сравнения пар. Порог измеренной degeneracy `double_area ≤ 1e-14 × D²`; zero-area repair строже — фактическое `double_area == 0` и отсутствие утраты опоры. Для обычной разреженной сетки adjacency обходится линейным проходом по углам плюс hash, плотные ячейки ограничены. Универсальный triangle-triangle intersection отсутствует |
| Conservative Repair | Из исходных граней отбрасываются эквивалентные orient-preserving дубли и нулевые грани без самостоятельной опоры. Комбинируются exact UV-compatible wedges в пределах fan. Winding поправляется при ясном относительном большинстве; площадь меньшинства ≤15% компонента. Bow-tie делится только в отделимых случаях. Результат — исходный снимок, repaired GLB, карта граней/углов и маска. После шага проверяются границы, bounds/компоненты, атрибуты и дефекты; при отказе сохраняется предыдущий вариант |
| VerifiedTriangleGap | Собственный typed C++ hint для одной подтверждённой треугольной петли. Периметр ≤0,04 D, согласованные края и wedges, cos согласованности нормалей ≥0,985, консервативная проверка перекрытия. При неясном происхождении или неудаче gate петля остаётся открытой. По умолчанию CLI/Blender не передают hints |
| Adaptive Simplification | meshoptimizer 1.3; base targets 40/25/12/5% от repaired reference. Атрибутные ограничения и P95/max из версии 0.1.0. На topology failure लॉक новых дефектов и одного кольца исходных соседей, bounded попытки с fold protection/RegularizeLight и мягкими budgets. До 15 на примитив/уровень. Полезность оценивается по distinct reduction с неизменными gates. Fallback к проверенному LOD0 либо код 4 и отчёт |
| Geometry QA | Собственный triangle BVH, детерминированные 2 048 surface samples и до 1 024 corner samples на сторону. P95/P99/RMS и приближённый max нормируются на диагональ `D`. Два directional P95, checks границ, fan/edge components, winding и attributes. P95 limits 0,0005/0,001/0,003/0,008; max 0,002/0,005/0,012/0,030; UV P95 ≤0,015, normal P95 ≤20°. Текстурная UV ошибка учитывает верхнюю оценку линейного масштаба `max(abs(sx),abs(sy))`. Нет математической гарантии глобального max |
| Visual QA | Отдельный Blender Cycles CPU, восемь ортографических поз с неизменными bounds/светом и двумя holdout. 12 samples, seed 17, 256×256 по умолчанию. IoU = пересечение/объединение foreground mask. Gates LOD0–3 0,995/0,985/0,97/0,94, linear RGB MAE ≤0,04, допустимые новые enclosed Background pixels ≤max(4,0,0005 × foreground). Результат включает картинки и отдельный JSON, пороги не подбираются под конкретный ассет. `--gate` возвращает 2 при провале любой наблюдаемой пары |

## 10. Архитектурные изменения

`C++ Core → Analyze (P02) → Repair (P03) → Independent LOD/Geometry QA → Publish`. Wrapper Blender/Cycles запускает независимое сравнение source, repaired reference и принятых кандидатов. Выбор отдельного процесса позволяет сохранить C++ Core без Blender runtime, но оставляет visual verdict вне автоматического one-click.

JSON schema/события расширены P02/P03, diagnostics, repair/provenance и fallback. Идентификатор schema 1.0 оставлен, хотя появились новые обязательные поля и строгие правила `failed`/fallback. Клиенты, полагающиеся на прежний формат, требуют проверки совместимости. У стабильного публичного C ABI статуса нет. Платформенные targets сохранены, новые native зависимости отсутствуют. Альтернатива nearest-position weld отклонена из-за склеивания несвязанных частей. Неподтверждённый автоматический hole fill отклонён для защиты проёмов. Базовый commit содержит vcpkg 9eec002… без обновления библиотек.

## 11. Изменённые файлы проекта

| Путь | Тип | Назначение / причина | Commit |
|---|---|---|---|
| sdk/include/assetopt/{topology,repair}.hpp, sdk/src/geometry/topology.cpp, sdk/src/repair/repair.cpp | CREATED | P02/P03, typed hints, provenance, invariant checks | c6b7dcb |
| sdk/src/scene/scene.cpp, sdk/src/io/glb.cpp, sdk/include/assetopt/scene.hpp | MODIFIED | Однозначные exact seams, WebP/transform, связность и UV error scaling | c6b7dcb |
| sdk/src/backends/cpu/simplify.cpp, sdk/src/pipeline/job.cpp, sdk/src/quality/quality.cpp и заголовки | MODIFIED | Адаптивный reduction, repaired reference, P99, failed/fallback | c6b7dcb |
| CMakeLists.txt, vcpkg.json, schemas/, tests/{core.cpp,cli_test.py,fixture.py} | MODIFIED | Targets для P02/P03; версия; новые negative/roundtrip regressions | c6b7dcb |
| blender_headless/visual_qa.py, tools/visual_qa.py | CREATED | Cycles reference, multiview gate, split result | 28a5a41 |
| blender_addon/{__init__.py,blender_manifest.toml,import_result.py} | MODIFIED | Прогресс анализа/ремонта, fallback UI, ZIP 0.2.0 | 28a5a41 |
| benchmarks/m2.md | CREATED | Реальные Low/Pilot результаты и сравнение с Decimate | 28a5a41 |
| benchmarks/{README.md,compare.py}, AGENTS.md, прежний PROGRESS.md, README.md, ROADMAP.md, docs/{architecture,support-matrix}.md | MODIFIED | Обновлены правила, методика сравнения, история и матрица поддержки | 28a5a41 |

## 12. Эксперименты и исследования

| Гипотеза / вход | Результат | Решение |
|---|---|---|
| Проверить, почему Scoop не даёт LOD в 0.1.0 | Повторил пустой `partial`, архив показал новые non-manifold edges, границы и ошибки нормали. Метрики отдельных locks тогда отсутствовали | Сохранён baseline, добавлено различие исходных/новых дефектов |
| Базовый meshoptimizer может упростить repaired Scoop в целевые 40/25/12/5% | Несколько агрессивных кандидатов нарушили topology gates, некоторые превысили normal P95/error | Повторный поиск с locks на новых проблемных местах. Пороги прежние. Выход 3,61–5,71% сокращения |
| Безопасно ли расширять тест Medium после Scoop | Fish: один принятый LOD при 1,20%, 1 исходное non-manifold ребро осталось. LOD1–3 отклонены, во всех 15 попытках на уровень появлялись новые non-manifold edges | Остальной Medium не прогонялся |
| WebP + texture transform при 40% и 80% бюджета | Roundtrip IoU 1,0; 40% прошло geometry QA, но IoU 0,99430 < 0,995. При 80% IoU 0,99772 | Выбран мягкий вариант на фикстуре, visual verdict не маскируется native status |
| Цветовая метрика на byte PNG | Сырые значения Blender являются sRGB. Линейную ошибку надо считать после явного преобразования | Исправлен renderer, финальные сравнения пересчитаны. Свет ослаблен после визуальной проверки пересвета |
| Меньше треугольников означает меньший GLB | Scoop 318 180 → 369 880 байт на LOD0 из-за декодирования в float32 | Учтён отдельный риск export compression; физические bytes и geometry metrics ведутся раздельно |

## 13. Benchmark Results

Корпус новой версии — два исходника Meshy владельца. SDK 0.2.0, macOS ARM64 Release, CPU meshoptimizer 1.3, профиль `quality`. Входы без материалов и текстур, UV/texture QA для них NOT_APPLICABLE, peak VRAM NOT_APPLICABLE.

| Ассет / SHA-256 | Исходник → после ремонта | Geometry/render-вершины | Vertex components / boundary edges | Обнаружено / исправлено / остаток |
|---|---:|---|---|---|
| Scoop, Low. `f95ac9875e649b7d77be1566173db6dc2265806ea67aca7f1fa13327b6361b3c` | 31 756 → 31 754 | 15 848/15 848 → 16 029/16 029 | 4/472 → 11/478 | 2 zero-area и 176 initial bow-tie. После удаления двух граней анализ нашёл 177 отделяемых fans, разделил все. 0 остающихся измеренных zero-area, bow-tie и non-manifold edges |
| Fish-drying rack, Medium. `7d60f037732a40e42b42151fa1dbe1be31fb315e6b8636f622970c921bd99d52` | 30 226 → 30 225 | 15 667/15 667 → 15 764/15 764 | 77/1 136 → 94/1 139 | 1 zero-area, 97 initial bow-tie, 1 non-manifold edge. Удалена одна грань, split 97 fans. Осталось 1 защищённое non-manifold edge |

| Ассет | Бюджеты LOD0–3 (от repaired reference) | Фактические LOD0–3 | Сокращение от исходника, % | Вход / LOD, байт | Worker / peak RSS / попыток | Статус |
|---|---|---|---|---|---|---|
| Scoop | 12 702 / 7 939 / 3 811 / 1 588 | 30 610 / 30 326 / 30 078 / 29 944 | 3,61 / 4,51 / 5,28 / 5,71 | 318 180 / 369 880; 366 472; 363 496; 361 888 | 4,44 с / 169,3 MiB / 44 | partial, все LOD genuine; бюджеты не достигнуты |
| Fish-drying rack | 12 090 / 7 557 / 3 627 / 1 512 | 29 863 / — / — / — | 1,20 / — / — / — | 307 552 / 366 912 | 5,99 с / 176,2 MiB / 58 | partial, LOD0 genuine; остальные не прошли |

| Принятый LOD | Геометрия P95/D | P99/D | Измеренный max/D | Normal P95 | Min IoU / новые enclosed pixels |
|---|---:|---:|---:|---:|---:|
| Scoop LOD0 | 0,00000781 | 0,00005430 | 0,00014499 | 0,514° | 0,99978 / 0 |
| Scoop LOD1 | 0,00001116 | 0,00005952 | 0,00038907 | 0,692° | 0,99978 / 0 |
| Scoop LOD2 | 0,00001978 | 0,00007161 | 0,00038907 | 1,168° | 0,99978 / 0 |
| Scoop LOD3 | 0,00002528 | 0,00007646 | 0,00038907 | 1,285° | 0,99978 / 0 |
| Fish LOD0 | <0,00000001 | 0,00002535 | 0,00032296 | 0° | 0,99942 / 0 |

У принятых уровней non-manifold/degenerate и граничные показатели прошли gates относительно repaired reference. Для Scoop в 10 из 11 попыток на каждый уровень выявлялись новые non-manifold edges. Fish LOD1–3 отклонены из-за новых non-manifold рёбер во всех 15 попытках на уровень; также отмечены границы, изменение компонентов и превышение ошибок. Длительности — один фактический worker проход каждой модели, с I/O, без visual renderer, память — process peak RSS. Остальные 10 моделей старого корпуса в 0.2.0 — NOT_TESTED. [Scoop](assets/v2/reports/scoop-summary.json) · [Fish](assets/v2/reports/fish-summary.json)

## 14. Сравнение с предыдущими версиями

| Показатель | 0.1.0 | 0.2.0 | Трактовка |
|---|---|---|---|
| Scoop | Нет принятых LOD | 4 независимых сокращённых уровня; до 5,71% | Улучшение пригодности на одном входе. Эффективность бюджета ограничена |
| Fish-drying rack | LOD0 29 864 | LOD0 29 863 | Разница сокращения в один треугольник. Реальный выигрыш этапа — исправление/диагностика topology |
| Корпус Meshy | 3/12 имели полезный выход, 0/12 полный успех | 2/2 проверенных имели полезный выход, 0/2 полный успех. Остальные 10 NOT_TESTED | Разные выборки, общей доли прироста нет |
| Геометрические метрики | Sampled P95/max; Scoop candidate отсутствовал | P95/P99/max и directional P95, hardened topology checks | Метрики v2 сравнивают с repaired reference. Сравнивать отклонения от разных reference напрямую нельзя |
| Внешний вид | Рендеры NOT_TESTED | 8 ракурсов, 2 holdout, численные PNG | Контроль не включён в one-click |
| Размер файла | Scoop accepted file отсутствовал | LOD0 больше собственного исходника из-за float32 | Реальная регрессия размера относительно входа |
| Время и память | Показатели 0.1.0 из исторического corpus | 4,44 с / 169,3 MiB Scoop. 5,99 с / 176,2 MiB Fish | Сравниваются разные стадии и число попыток, контролируемое межверсионное измерение производительности NOT_TESTED |
| Совместимость | WebP/texture transforms не поддержаны | Малый WebP roundtrip подтверждён на обеих версиях Blender | Alcove и Windows остаются NOT_TESTED |

## 15. Сравнение с альтернативными алгоритмами

На одном repaired reference Scoop, 31 754 треугольников, native LOD0 имел 30 610 треугольников и P95/D 0,00000781. Decimate имел 30 606 треугольников и P95/D 0,00000827. P99/D 0,00005430 против 0,00003395. Измеренный max/D 0,00014499 против 0,00071213. Decimate изменил открытые границы и состав attribute streams. Скан ставок 0,55/0,70/0,85/0,95/0,964/1,0 не прошёл те же строгие structural gates. Различия при ставке 1,0 показывают влияние сериализации Blender. При сравнении техник необходимо изолировать вклад экспортёра. Результат не следует экстраполировать на широкий corpus или Simplygon. [Бюджет и скан](assets/v2/benchmarks/scoop-matched-budget.json)

## 16. Visual Quality Assurance

Cycles CPU, 12 samples, seed 17, 256×256; один roundtrip 4.5.17 проверялся при 160×160. Объектив ортографический, шкала 1,13 диаметра исходного AABB, шесть предопределённых видов и два диагональных holdout. Три area lights и общий world light. Камеры, масштаб, экспорт и свет повторяются для сравниваемых состояний. RGB преобразован из sRGB в линейное пространство, сравнение на общем foreground.

| Сравнение | Худший IoU | Худший holdout IoU | Новые enclosed pixels | Результат |
|---|---:|---:|---:|---|
| Scoop original → repaired | 1,0 | 1,0 | 0 | Прошёл |
| Scoop repaired → LOD0–3 | 0,99978 у каждого | 0,99978 | 0 | Прошли |
| Fish original → repaired | 1,0 | 1,0 | 0 | Прошёл |
| Fish repaired → LOD0 | 0,99942 | 0,99987 | 0 | Прошёл |
| WebP fixture roundtrip | 1,0 | 1,0 | 0 | Прошёл в Blender 4.5.17 и 5.2.0 |
| WebP fixture 40% | 0,99430 | 1,0 | 0 | Провал IoU при минимуме 0,995 |
| WebP fixture 80% | 0,99772 | 1,0 | 0 | Прошёл, 2 560 из 3 200 треугольников |

Худший линейный RGB MAE среди выбранных ракурсов — 0,00224 для Scoop, 0,00090 для Fish и 0,00088 для WebP 80%. WebP 40% сохранён как [ранний отрицательный эксперимент](assets/v2/reports/webp-rejected-visual.json). Линейные измерения приведены в [сводке WebP](assets/v2/reports/webp-visual.json) и реальных [Scoop](assets/v2/reports/scoop-visual.json) и [Fish](assets/v2/reports/fish-visual.json). Передача исходного WebP и texture transform metadata совпала в roundtrip. Ключевые данные выражены IoU и числом просветов выше. Рендеры Before/After/Difference фиксируют наблюдаемые направления, без вывода о скрытых поверхностях и полном отсутствии дефектов. Optimize Asset не запускает этот renderer автоматически. [Scoop LOD3](assets/v2/comparisons/scoop-lod3.png) · [Fish LOD0](assets/v2/comparisons/fish-lod0.png) · [WebP LOD0](assets/v2/comparisons/webp-lod0.png)

## 17. Тестирование

Тестовая машина — macOS 15.6.1 ARM64, CPU. Количество CTest — число тестовых групп. Часть проверок воспроизводима на контролируемых fixtures.

| Проверка и команда | Конфигурация | Фактический результат и ограничение |
|---|---|---|
| `cmake --build --preset mac-arm64-cpu-release`, `ctest --preset mac-arm64-cpu-release` | Release | 2/2, 0 failures. Unit/CLI: seam, duplicate, degeneracy, flip, protected/verified hole, fallback/failed, malformed/WebP, cancellation |
| `cmake --build --preset mac-arm64-cpu-debug`, `ctest --preset mac-arm64-cpu-debug` | Debug | 2/2, 0 failures. [Вывод CTest](assets/v2/logs/debug-tests.log) |
| `cmake --build build/mac-arm64-cpu-sanitized`, `ctest --test-dir build/mac-arm64-cpu-sanitized --output-on-failure` | Debug ASan+UBSan | 2/2, 0 failures. Покрытие ограничено тестовыми сценариями. [Вывод CTest](assets/v2/logs/sanitized-tests.log) |
| `python3 tools/test_extension.py BLENDER ZIP` и `--gui` | Blender 4.5.17 и 5.2.0 LTS | 4/4 запуска, импорт 4 LOD и отмена. [Маркеры](assets/v2/logs/blender-smoke.txt) |
| `assetopt_worker optimize …`, `assetopt validate …`, `shasum -a 256 -c …`, `cmp …` | Native Release, 2 Meshy | Два валидных частичных пакета и 2/2 неизменных входа |
| `python3 tools/visual_qa.py … --gate` | Cycles CPU | Scoop: 5/5 пар, Fish: 2/2 пар. WebP: 80%-кандидат и roundtrip прошли; первоначальный 40%-кандидат отклонён. |
| `python3 benchmarks/compare.py … --scan-quality` | CPU Release, Blender 5.2.0 | Равный budget + дискретный quality scan на repaired Scoop |
| `node tools/validate_glb.cjs …` и `.deps/qa/bin/python tools/validate_reports.py …` | External validators | 7 GLB, 0 errors, 0 warnings. JSON Schema/JSONL проверены на трёх пакетах и событийном потоке. [Validator summary](assets/v2/reports/khronos-validation.json) |
| `actionlint` | GitHub Actions | Workflow syntax прошёл. Это не запуск Windows |

Полноценные fold/self-intersections, Windows, native macOS 14 runtime, stress/disk-full, текстурированный Meshy corpus, alcove и тяжёлые проекты — NOT_TESTED в 0.2.0. Остаточные риски GUI heavy paths и baseline raw measured throughput не исключены.

## 18. Регрессии

| ID | Версия | Свидетельство / причина | Приоритет / план |
|---|---|---|---|
| AO-006 | 0.2.0 | Scoop 318 180 → 369 880 байт в LOD0, Fish 307 552 → 366 912. GLB writer переносит quantized positions в float32 | P2; оценивать самостоятельный re-quantize кандидат после decode QA |
| AO-013 | 0.2.0 | Repair/retries увеличивают объём операций. Новые измерения 4,44 с/169,3 MiB и 5,99 с/176,2 MiB; содержательно сравнимый performance A/B отсутствует | P2, риск, не подтверждённая регрессия. Отдельно замерить stages/backend и workspace memory |
| AO-015 | 0.2.0 | Нативно принятая WebP-фикстура 40% не прошла render IoU (0,99430). Совпадение статусов не гарантировано | P1; связать visual gate с bounded retry/selection, сохранить исходный отрицательный кейс |
| AO-017 | 0.2.0 | При schema_version 1.0 появляются обязательные поля и новая семантика `failed`; контракт потребителей предыдущего формата не проверен | P2; согласовать bump/migration и тесты для старых readers |

Ранее найденный пустой `partial` закрыт контролируемой регрессией. Имеющиеся тесты GUI/roundtrip/QA продолжают проходить в ограниченном объёме.

## 19. Текущее соответствие техническому заданию

### Milestones M0–M14 (§15.1)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| M0 | Research & setup | `PARTIALLY_TESTED` | Native skeleton, pinned deps, fixtures и CI | Обе native OS, licensing/SBOM и dependency spikes | macOS сборки, support matrix, actionlint | Без изменения |
| M1 | Vertical slice | `PARTIALLY_TESTED` | Обновлён native Blender/CLI/GLB срез 0.2.0 | Обе платформы и полный M1 scope | Mac 4.5/5.2 GUI; Windows NOT_TESTED | Расширен объём, статус сохранён |
| M2 | Analyzer/repair | `PARTIALLY_TESTED` | P02/P03, repaired reference, provenance и часть goldens | AT04, broader seam/PartID, автоматическая классификация отверстий | core/CLI, Scoop, Medium pilot | NOT_STARTED → PARTIALLY_TESTED |
| M3 | Quality engine | `PARTIALLY_TESTED` | BVH P99, отдельный Visual QA CPU с holdout и RGB | Visual gate в one-click, coverage и пересечения | Scoop, Fish, WebP visual tests | Расширен объём, статус сохранён |
| M4 | Visibility | `NOT_STARTED` | — | AT07–AT08, holdout render regression; no aggressive deletion for unknown use | NOT_TESTED | Без изменения |
| M5 | Materials & UV | `NOT_STARTED` | — | AT10–AT13, validated texture transfer for new UV | NOT_TESTED | Без изменения |
| M6 | Robust reconstruction | `NOT_STARTED` | — | AT04–AT06 on expanded corpus, reconstruction+rebake end-to-end | NOT_TESTED | Без изменения |
| M7 | Packaging/performance | `NOT_STARTED` | — | AT14–AT20; shared and compatibility packages; resource bounds | NOT_TESTED | Без изменения |
| M8 | Production v1 | `NOT_STARTED` | — | AT01–AT20 и AT23–AT28 в применимом обязательном объёме, оба native CPU релиза, tested clean/moderate/severe categories, known limitations documented | NOT_TESTED | Без изменения |
| M9 | HLOD | `NOT_STARTED` | — | AT21; measured runtime advantage on modular village | NOT_TESTED | Без изменения |
| M10 | Impostors | `NOT_STARTED` | — | AT22, runtime integration and fidelity evidence | NOT_TESTED | Без изменения |
| M11 | GPU profiling & CUDA | `DEFERRED` | — | AT29 on Windows, fallback, measured end-to-end speedup; no mandatory GPU dependency | Владелец перенёс GPU на более поздний этап | Без изменения |
| M12 | Metal | `DEFERRED` | — | AT29 on macOS; same contracts and QA; no forced Vulkan layer | Владелец перенёс GPU на более поздний этап | Без изменения |
| M13 | Linux server | `NOT_STARTED` | — | same CPU corpus, packaging and server resource tests | NOT_TESTED | Без изменения |
| M14 | Advanced R&D | `NOT_STARTED` | — | only merge algorithms that beat baseline on holdout and pass license checks | NOT_TESTED | Без изменения |

### Pipeline P00–P15 (§6–7)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| P00 | Snapshot, transaction, preflight | `PARTIALLY_TESTED` | Снимок, проверка и staging | Crash recovery и полный resource preflight | Worker, отмена, SHA | Без изменения |
| P01 | Decode, canonicalize, normalize | `PARTIALLY_TESTED` | Core GLB/quantization и два texture extensions на fixture | Полный alcove, production limits и другие форматы | WebP roundtrip 4.5.17/5.2.0 | Расширен объём, статус сохранён |
| P02 | Analyze / classify | `PARTIALLY_TESTED` | Spatial hash, topology/fan/adjacency, diagnostics и protected areas | Полная классификация, robust predicates | analyze/core/CLI, два Meshy | Расширен объём, статус сохранён |
| P03 | Conservative mesh repair | `PARTIALLY_TESTED` | Доказуемые exact repairs, frozen residuals, mapping/mask | Складки/пересечения, выбросы, семантика отверстий | Controlled duplicate/zero-area/flip/fan/verified gap | NOT_STARTED → PARTIALLY_TESTED |
| P04 | Local / global reconstruction (ветвление, не обязательная операция) | `NOT_STARTED` | — | Стратегии локальной и глобальной реконструкции и validation | NOT_TESTED | Без изменения |
| P05 | Visibility analysis, hidden geometry removal, constraints | `NOT_STARTED` | — | Visibility masks и консервативный отбор скрытых граней | NOT_TESTED | Без изменения |
| P06 | LOD geometry candidates | `PARTIALLY_TESTED` | Independent repaired references и selective locks/regularize | Большие бюджеты, proxies и расширенная калибровка | Scoop 4/fish 1 genuine LOD | Расширен объём, статус сохранён |
| P07 | Geometry QC (до дорогого baking) | `PARTIALLY_TESTED` | BVH P99, дополнительные fan/edge topology gates | Self-intersections, certified max/critical detail metrics | CLI/core и подбор Scoop | Расширен объём, статус сохранён |
| P08 | UV / material plan | `NOT_STARTED` | — | План UV/material для переноса внешнего вида | NOT_TESTED | Без изменения |
| P09 | Cast channels / bake | `NOT_STARTED` | — | Native caster и Blender bake | NOT_TESTED | Без изменения |
| P10 | Textures / atlas / GPU data | `NOT_STARTED` | — | Atlas, mipmaps, GPU data и texture compression | NOT_TESTED | Без изменения |
| P11 | Visual QA и candidate selection | `PARTIALLY_TESTED` | Внешний renderer, silhouette/enclosed pixels/RGB, holdout | Автоматический visual candidate selection и дополнительные views | Scoop/Fish/texture fixture; 40% WebP rejected | NOT_STARTED → PARTIALLY_TESTED |
| P12 | Resolve LOD set | `PARTIALLY_TESTED` | Failed без пригодного LOD0, явный valid fallback | Контроль согласованности уровней, требования runtime | Два отрицательных/alternatives CLI cases | Расширен объём, статус сохранён |
| P13 | Collision / HLOD / impostor | `NOT_STARTED` | — | Collision proxy и отдельно HLOD/impostors | NOT_TESTED | Без изменения |
| P14 | Export / decode validation | `PARTIALLY_TESTED` | Проверка roundtrip с новым texture payload и provenance | Production runtime/encoding и полная parity | 7 Khronos GLB и payload tests | Расширен объём, статус сохранён |
| P15 | Commit, report, Blender import | `PARTIALLY_TESTED` | Рабочий отчёт с repair/fallback/failed и новый UI | Crash/disc recovery и платформы | GUI LOD/import/cancel | Расширен объём, статус сохранён |

### Functional requirements F01–F14 (§1.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| F01 | Импорт GLB/glTF и захват выбранной геометрии Blender; пакетный CLI без UI. | `PARTIALLY_TESTED` | GLB/CLI/Blender с WebP и shape diagnostics | Полный glTF batch workflow | Native CLI/GUI и fixture | Расширен объём, статус сохранён |
| F02 | Неизменяемый исходник, резервная копия, восстановление после сбоя. | `PARTIALLY_TESTED` | Snapshot и транзакция без модификации входа | Recovery после сбоя и покрытие дисковых отказов | SHA-256 и отмена | Без изменения |
| F03 | Диагностика сетки, материалов, UV, текстур, трансформаций и видимости. | `PARTIALLY_TESTED` | P02 diagnostics + topology, source/repaired comparisons | Visibility и полный material map | Объектные reports Scoop/Fish | Расширен объём, статус сохранён |
| F04 | Безопасный ремонт; локальная реконструкция дефектов; отдельный путь реконструкции тяжело повреждённых поверхностей. | `PARTIALLY_TESTED` | Консервативный P03 и typed gap hints | Local/severe reconstruction и self-intersections | Goldens и два Meshy | NOT_STARTED → PARTIALLY_TESTED |
| F05 | Выявление скрытой геометрии с консервативной политикой удаления. | `NOT_STARTED` | — | Полное требование | NOT_TESTED | Без изменения |
| F06 | Атрибутно-зависимое упрощение, сохранение силуэта и критических деталей, независимые кандидаты LOD0–LOD3. | `PARTIALLY_TESTED` | Adaptive LOD от repaired; отдельно прошли наблюдаемые визуальные проверки | Большой corpus, budgets и one-click visual | Scoop/Fish reports | Расширен объём, статус сохранён |
| F07 | UV unwrap/packing, объединение совместимых материалов, перенос PBR-каналов, normal map, AO; сохранение исходных UV там, где это выгодно. | `PARTIALLY_TESTED` | GLB pass-through включая два texture extensions | Unwrap, packing, merge и transfer | WebP fixture roundtrip | Расширен объём, статус сохранён |
| F08 | Оптимизация для GPU: индексные/вершинные буферы, компрессия текстур, mipmaps, экспорт с проверкой совместимости. | `PARTIALLY_TESTED` | Проверенный обычный GLB export | GPU packing, mip и codec paths | Khronos validation | Без изменения |
| F09 | Автоматический контроль геометрии и рендеров; откат или ослабление настроек при дефекте; отчёт о невозможности достигнуть бюджета. | `PARTIALLY_TESTED` | Нативные geometry gates, retry/failed/fallback, отдельный Visual QA | Интегрировать рендер и автоматический rerun | Geometry/visual negative WebP и CTest | Расширен объём, статус сохранён |
| F10 | Выходные LOD, коллизии (для поддерживаемого класса объектов), манифест с ошибкой и правилами переключения, машиночитаемый отчёт. | `PARTIALLY_TESTED` | Report/manifest и provenance, usable LOD0 contract | Collisions, полноценные правила переключения | CLI manifest/fallback/failed | Расширен объём, статус сохранён |
| F11 | Асинхронный worker относительно интерфейса Blender, отмена, прогресс, ограничение RAM/VRAM, воспроизводимые задания. | `PARTIALLY_TESTED` | Асинхронный worker, progress и отмена | RAM/VRAM budgets и воспроизводимость нагрузок | GUI/CLI smoke | Без изменения |
| F12 | Стабильный SDK API, CLI, конфигурация, логирование, версионирование форматов и тесты. | `PARTIALLY_TESTED` | Реальные API слоёв, расширенные отчёты, CLI и тесты | Стабильный ABI и backcompat для schema changes | CTest и JSON schema | Расширен объём, статус сохранён |
| F13 | Полный обязательный CPU pipeline на Windows x64 и macOS ARM64 без CUDA, Metal, Vulkan, сети и установки SDK разработчика. Одинаковые обязательные функции и пороги качества, нативные пакеты для обеих ОС, проверенный CPU fallback. GPU-ускорение поэтапное и опциональное; отсутствие GPU не считается `partial`. | `BLOCKED` | CPU Mac runtime локально проверен | Полный CPU pipeline и нативный parity на Windows | Mac GUI/CLI; нет Win runner | Без изменения |
| F14 | Определение возможностей системы и устройств до начала задания; лимиты и телеметрия для discrete/unified memory; автоматический выбор backend по этапам; подробный отчёт о реальном исполнении и fallback. Формат выходного ассета не зависит от ОС обработки. | `PARTIALLY_TESTED` | Capabilities, измерение RSS и backend в отчёте | Выбор устройства по этапам, лимиты и проверка fallback | CLI capability и reports | Без изменения |

### Acceptance tests AT01–AT29 (§14.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| AT01 | Один клик Blender | `PARTIALLY_TESTED` | Кнопка, новый пакет/коллекция, исходник сохранён на Mac | Расширенный корпус и Windows execution | 4 smoke-запуска Blender | Без изменения |
| AT02 | GLB seam split | `PARTIALLY_TESTED` | UV и edge seam сохранены после repair/roundtrip | Идентичность PartID на сложных входах | Синтетические GLB | Расширен объём, статус сохранён |
| AT03 | Дубли / degenerate triangles | `VERIFIED` | Контролируемые эквивалентные дубли и доказуемые zero-area удалены | Расширить разнообразие повреждённых meshes | core, CLI duplicate/degenerate; реальные 2/1 zero-area | NOT_STARTED → VERIFIED |
| AT04 | Fold/self-intersection | `NOT_STARTED` | Проверка winding есть за пределами критерия AT04 | Goldens для складок и self-intersections | Нет выполненного AT04 | Расширен объём, статус сохранён |
| AT05 | Малый hole vs intended portal | `PARTIALLY_TESTED` | Подтверждённая треугольная петля закрыта, неподтверждённый проём сохранён | Реальные дверь/топка и автоматическая классификация | Controlled verified gap и portal preservation | NOT_STARTED → PARTIALLY_TESTED |
| AT06 | Thin fabric | `NOT_STARTED` | — | Не превращается в solid, границы/alpha/толщина сохранены в пределах профиля | NOT_TESTED | Без изменения |
| AT07 | Скрытый куб в замкнутой коробке | `NOT_STARTED` | — | В static exterior profile безопасно удалён; при interior unknown политика conservative | NOT_TESTED | Без изменения |
| AT08 | Кладка с видимыми швами | `NOT_STARTED` | — | Hard-delete не добавляет дыр из holdout ракурсов | NOT_TESTED | Без изменения |
| AT09 | LOD generation | `PARTIALLY_TESTED` | 4 distinct LOD на Scoop и fixture, bounded partial | Нативное использование Visual gate и корпус | Scoop QA и восемь views отдельно | Расширен объём, статус сохранён |
| AT10 | UV repack | `NOT_STARTED` | — | Нет unintended overlaps, chart padding проходит mip тест, atlas корректно перенесён | NOT_TESTED | Без изменения |
| AT11 | Normal transfer | `NOT_STARTED` | — | Known high→low normal fixture корректен на mirrored UV и sharp seams; grazing light QA | NOT_TESTED | Без изменения |
| AT12 | PBR | `PARTIALLY_TESTED` | Добавлены WebP и texcoord transforms в base materials | Полный PBR factors, normals/alpha/samplers/color-space | Fixture и Blender roundtrip | Расширен объём, статус сохранён |
| AT13 | Texture reuse | `NOT_STARTED` | — | Соседние совместимые LOD не создают лишние unique texture sets в shared runtime profile | NOT_TESTED | Без изменения |
| AT14 | Compression | `NOT_STARTED` | — | Output после decode проходит QA, required extensions соответствуют target capabilities | NOT_TESTED | Без изменения |
| AT15 | Export roundtrip | `PARTIALLY_TESTED` | Расширенный GLB roundtrip, zero validator errors/warnings | Сложные форматы и native parity | 7 Khronos GLB и CLI | Расширен объём, статус сохранён |
| AT16 | Collision | `NOT_STARTED` | — | Примитив/convex/triangle proxy не перекрывает protected проходы; limits engine соблюдены | NOT_TESTED | Без изменения |
| AT17 | Failure/retry | `VERIFIED` | Структурно плохие кандидаты отклонены; valid fallback/failed | Расширить автоматический gate до native visual | Planar regression, failed code 4, controlled fallback | PARTIALLY_TESTED → VERIFIED |
| AT18 | Cancel / crash / disk full | `PARTIALLY_TESTED` | Отмена и сохранение источника | Crash/disk-full и восстановление corrupt output | Worker/Blender cancel и SHA | Без изменения |
| AT19 | Malformed input | `PARTIALLY_TESTED` | Malformed/WebP/индексы и перезапуск sanitizer | Fuzz, OOM и hostile corpus | CTest Debug/Release/ASan+UBSan | Расширен объём, статус сохранён |
| AT20 | Batch/CLI | `PARTIALLY_TESTED` | CLI и детерминированные fixtures | 100 jobs, утечки, reuse | CLI tests; stress NOT_TESTED | Без изменения |
| AT21 | HLOD (v2) | `NOT_STARTED` | — | Parent/child selection, portal safety, measured draw calls/culling, shared textures | NOT_TESTED | Без изменения |
| AT22 | Impostor (v2) | `NOT_STARTED` | — | Holdout views и lighting/alpha QA, shader + metadata совместимы с target | NOT_TESTED | Без изменения |
| AT23 | Native CPU parity | `BLOCKED` | Проверены локальные macOS CPU fixtures | Обязательный объём AT01–AT20 на обеих ОС | Windows NOT_TESTED | Без изменения |
| AT24 | Packaging | `PARTIALLY_TESTED` | ARM64 ZIP установлен изолированно, проверена локальная подпись | Windows, clean machines, update/uninstall, release signing | ZIP smoke, codesign и otool | Без изменения |
| AT25 | Backend failure | `NOT_STARTED` | — | Эмулировать driver/device lost, OOM, timeout, incompatible feature; bounded fallback на CPU из checkpoint или явная typed failure; не публиковать повреждённый output | NOT_TESTED | Без изменения |
| AT26 | Cross-platform fidelity | `BLOCKED` | Тестовый corpus существует | Запустить идентичный набор и сравнить обе платформы | Windows runner отсутствует | Без изменения |
| AT27 | Resource accounting | `PARTIALLY_TESTED` | Измерен process RSS на unified memory Mac | Лимиты и давление на discrete/unified, tiling, двойной счёт | Worker reports; стресс NOT_TESTED | Без изменения |
| AT28 | OS filesystem / IPC | `PARTIALLY_TESTED` | Unicode/пробелы, простая отмена и IPC | Windows/long paths/case collisions, stale lock, disk/permission/crash | CLI и Blender smoke | Без изменения |
| AT29 | GPU parity (при выпуске backend) | `DEFERRED` | — | CUDA/Metal сравниваются с CPU reference по operation-level fixtures и end-to-end QA; отсутствие ускорителя не ломает CPU pipeline; ускорение подтверждено полным временем с transfers | Владелец перенёс GPU на более поздний этап | Без изменения |

## 20. Текущая архитектура проекта

| Компонент | Состояние |
|---|---|
| C++ Core / SceneAsset | Независимый C++20, positions/corners/wedges, provenance, per-primitive topology и сохранение world transform |
| CPU Backend / Simplification | Рабочий meshoptimizer 1.3 с bounded retry, adaptive locks и независимыми repaired reference LOD |
| Mesh Analyzer / Mesh Repair Engine | Частичная реализация P02/P03. Provenance, topology и conservative repair. Нет общего self-intersection repair и семантики проёмов |
| Quality Engine | Нативный BVH и structural gates. Внешний Visual QA CPU Cycles отдельным запуском |
| CLI / Worker / Blender Extension | Versioned IPC, report, cancel, fail/fallback, UI; подтверждено на проверенных Mac/Blender. Публичный стабильный ABI ещё отсутствует |
| Reconstruction Engine / visibility / collision | Запланированы |
| Materials / UV / textures | GLB pass-through, WebP и KHR_texture_transform reader, защита атрибутов. UV repack/generation, transfer, baking и компрессия отсутствуют |
| Export Pipeline | Output transaction, re-decode geometry and metadata, manifests, mappings; float32 payload может увеличиться |
| Platform Abstraction | Native CMake/CI со статическими targets, но Windows package/runtime не подтверждены |
| CUDA / Metal | Запланированы, нет backend implementation |

Нативные библиотеки сохраняются cgltf 1.15, meshoptimizer 1.3 и nlohmann-json 3.12.0#2. Blender 4.5/5.2 поставляет bpy/NumPy/Cycles для внешнего рендера. GPU не требуется в подтверждённом режиме.

## 21. Platform Support Matrix

Mac Apple M2 Max, 32 GiB unified RAM, фактическое число GPU-ядер NOT_RECORDED. macOS 15.6.1 ARM64, Xcode 26.3, Apple Clang 17.0.0, CMake 4.5.1 и Ninja 1.13.2.

| Цель | Сборка | Тесты | Пакет / backend |
|---|---|---|---|
| macOS 15.6.1 ARM64 | Debug, Release, ASan/UBSan | Прошли | Установка и работа CPU ZIP 0.2.0 подтверждена |
| macOS 14.0 ARM64 | Deployment target указан | Runtime NOT_TESTED | Clean install NOT_TESTED |
| Windows x64 | Пресеты MSVC 2022 и native CI | Native build/run NOT_TESTED | Нет remote или доступного runner, пакет не подтверждён |
| Blender 4.5.17 LTS | ARM64 host | Background/GUI, импорт/отмена, WebP roundtrip | Установка локального ZIP подтверждена |
| Blender 5.2.0 LTS | ARM64 host | Те же тесты, Cycles CPU для выбранного корпуса | Установка локального ZIP подтверждена |
| CPU / CUDA / Metal | CPU работает, GPU planned | GPU NOT_TESTED | Никаких claims для CUDA/Metal |

## 22. Известные проблемы и технический долг

Дата первого обнаружения — 2026-12-02. ID сохраняются между отчётами. Поздние ID присвоены при восстановлении истории.

| ID | Первый отчёт | Приоритет | Влияние, причина и план | Статус |
|---|---|---|---|---|
| AO-001 | v1 | P1 | Native Windows parity неизвестен; runner, общий GLB/corpus и установочный smoke | BLOCKED |
| AO-002 | v1 | P1 | Alcove у 0.1.0 отклонён; малый fixture работает в 0.2.0, лимиты/размер на полном asset не проверены. Проверить на Windows | OPEN |
| AO-003 | v1 | P1 | До ремонта 3/12 с выходом, v2 два проверенных partial с небольшим сокращением. Уточнить adaptive reduction и корпус | OPEN |
| AO-005 | v1 | P1 | Визуальный gate внешний. Интегрировать в automated candidate selection с bounded retry | OPEN |
| AO-006 | v1 | P2 | Float32 увеличивает GLB. Опциональный quantized roundtrip с проверкой внешнего вида | OPEN |
| AO-007 | v1 | P1 | Складки и self-intersections не покрыты AT04. Добавить predicates, goldens и отказ при ambiguity | OPEN |
| AO-008 | v2 | P1 | Fish имеет 1 защищённое non-manifold edge, нет надёжной семантики открытых участков. Проверять восстановление без повреждений полезной геометрии | OPEN |
| AO-009 | v1 | P2 | RAM бюджеты, аварийные сценарии и контроль ресурсов неполные. Нужны стресс/сбой/диск | OPEN |
| AO-010 | v1 | P2 | Чистая установка macOS 14 и signing релиза не проверены | OPEN |
| AO-011 | v1 | P1 | Пустой PARTIAL заменён failed, fallback явный. Отрицательный CLI тест exit 4 и отдельный fallback test прошли | RESOLVED |
| AO-012 | v1 | P2 | Реальные два Meshy без текстур, WebP — синтетическая проверка. Добавить отдельный реальный корпус | OPEN |
| AO-013 | v2 | P2 | Дополнительное время и память в repair/retry. Нужен stage-level performance A/B, регрессия пока не подтверждена | OPEN |
| AO-014 | v1 | P2 | Публичный стабильный ABI/API, batch stress и recovery не полны | OPEN |
| AO-015 | v2 | P1 | Geometry pass не гарантирует Visual pass. Зафиксирован отрицательный WebP результат, нужен native/renderer integration | OPEN |
| AO-016 | v1 | P1 | Bundle execute bit и модальный TIMER исправлены; smoke обеих версий повторён | RESOLVED |
| AO-017 | v2 | P2 | 1.0 schema сохранила имя при изменении обязательных полей и статусов. Нужна проверка migration clients | OPEN |

## 23. Максимальная автоматизация — One-Click Pipeline

| Компонент | Режим |
|---|---|
| Snapshot, анализ, классификация дефектов и выбор параметров | Автоматически на совместимом входе после Optimize Asset; доступны через CLI/worker |
| Консервативный ремонт | Автоматически при доказуемом дефекте. Закрытие небольшой петли только через C++ API при внешнем hint |
| Реконструкция и удаление скрытой геометрии | Не реализованы |
| Оптимизация и LOD | Автоматически от repaired reference |
| UV generation / перенос материалов / запекание | Не реализованы. Существующие атрибуты и PBR/texture payload проходят поддержанный путь автоматически |
| Geometry QA / bounded retries / выбор | Автоматически, статус failure/fallback прозрачен |
| Visual QA | Только отдельный скрипт; не изменяет штатный вердикт native worker |
| Экспорт и импорт | Автоматически в отдельный пакет и новую коллекцию Blender |

## 24. Итоговая оценка выполнения задачи

Реализован проверенный консервативный M2 и начальный внешний M3. Реальные измерения улучшают пригодность Scoop и подтверждают сохранение вида на проверенных ракурсах. По Fish остаётся исходное ребро, дальнейшее сокращение не проходит gates. Новые результаты не подтверждают большинство старого корпуса, production оптимизацию, M0/M1 parity Windows, весь AT04 или сквозной Visual QA. Дополнительные реальные прогоны отложены согласно уточнению владельца и отсутствию Windows runner. Итог PARTIAL, этап исторически закрыт.

## 25. Independent Technical Review

- Exact seam inference должна тестироваться на трёх и более совпадающих boundary edges, tiny disconnected details, mirrored UV и face PartID. Предпосылка однозначности зависит от локальной топологии.
- При repair topology components растут после fan split. Визуальная идентичность на восьми ракурсах поддерживает отсутствие изменения поверхности, но не доказывает семантическую корректность всех контактов.
- Жёсткие shape/normal gates и локальная блокировка дают лишь 5,71%/1,20%. Проверить, что агрессивные кандидаты отбрасываются по реальным дефектам, а не по пересериализации или float noise. Сравнить собственный topology-first вариант и адаптивный meshoptimizer с одинаковой внешней QA.
- Sampling не является верхней границей, miss возможен у тонких деталей и в скрытых местах. Один hairline defect и визуальный hole flood fill на render не доказывают полный AT04.
- Нужно оценить влияние camera placement, sRGB decode, material color и repeated temporal views на стабильность threshold. У 40%-WebP наблюдается отрицательный случай, подтверждающий необходимость интеграции.
- Изменение JSON schema с тем же именем 1.0 и увеличение GLB при редукции треугольников требуют независимой оценки формата. Потребителю geometry reduction необходимо следить за bytes, provenance и статусом fallback отдельно.

## 26. Рекомендуемые следующие этапы

1. **P1, Visual QA integration.** Зависит от renderer и портируемого контракта камеры. Критерий — отрицательная WebP-фикстура запускает безопасный повтор или не выдаёт LOD, а профили не обходят visual gate.
2. **P1, Medium и repair.** После согласования очередного пилота добавить goldens AT04, защищённые сложные проёмы и как минимум один реальный textured AI asset. Критерий — полезный output с объяснёнными отказами, фактическими bounds/appearance и source integrity.
3. **P1, Windows runner.** Сначала одинаковые CTest/Blender smoke на Windows, затем тяжёлые Medium UP/Top и полный alcove. Сверить memory/limits и те же метрики. Риск — ограничения GLB и native compatibility.
4. **P2, упаковка.** Сравнить float32/re-quantized GLB при одинаковом бюджете и повторном decode/QA. Отдельно измерить стадии нативной обработки.
5. Вопрос владельцу — когда доступен Windows runner и какие модели разрешены для текстурированного корпуса? Вопрос независимому консультанту — как отделить топологический вред от эффекта importer/exporter и какой visual gate подключать первым без компенсации слабой reduction?
