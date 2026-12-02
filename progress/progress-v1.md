# AI Asset Optimizer SDK — Progress Report v1

## 0. Метаданные отчёта

| Поле | Значение |
|---|---|
| Номер | 1 |
| Начало работы / последнее обновление исторического этапа / закрытие | 2026-12-02 / 2026-12-02 / 2026-12-02. Точное время начала не зафиксировано |
| Восстановление записи | 2026-12-02. Источники — оригинальное задание из сессии, Git, исходный PROGRESS.md и сохранённые артефакты |
| Статус | PARTIAL, исторический этап закрыт |
| SDK до / после | Версии не было / 0.1.0 |
| Ветка | `main` |
| Начальный commit | NOT_APPLICABLE. Репозиторий создан в этой итерации |
| Конечный commit реализации и тестов | `2e983ee684a0d1d5eb2f0f4f7597cb6ce8933719` |
| Рабочая директория на закрытии | Отслеживаемые файлы зафиксированы. Локальный каталог тестовых моделей остался вне Git |
| ТЗ | AI Asset Optimizer SDK, редакция 1.1 |
| Milestone | M0 Research & setup и первый вертикальный срез M1 |
| Предыдущий отчёт | NOT_APPLICABLE |
| Тестовые платформы | Apple M2 Max, macOS 15.6.1 ARM64, Blender 4.5.17 и 5.2.0 LTS |
| Сборки | Apple Clang 17.0.0, Ninja, CMake 4.5.1. Debug, Release и Debug с ASan/UBSan |

# ЧАСТЬ I. ПОСТАВЛЕННАЯ ЗАДАЧА

## 1. Оригинальный текст задания

Задание на реализацию восстановлено из сообщения владельца проекта. Внешние метаданные сессии опущены.

~~~~text
Согласен с предложенным начальным этапом разработки. Приступай к практической реализации проекта AI Asset Optimizer SDK на основании приложенного технического задания v1.1.



**Главная цель проекта**



Разработать полноценный независимый SDK класса Simplygon, специализирующийся на автоматическом восстановлении, улучшении и оптимизации AI-generated 3D-моделей. Максимальная автоматизация: пользователь выделяет модель в Blender, нажимает Optimize Asset и получает максимально качественный проверенный результат без ручной настройки алгоритмов.



Не превращай проект в обычную обёртку над Blender Decimate. Decimate используется исключительно как baseline для сравнительного тестирования.



**Требования к архитектуре**

- C++20 — независимое вычислительное ядро SDK.
- Python/bpy — интерфейс и интеграция с Blender.
- CMake, Ninja, vcpkg с зафиксированными версиями зависимостей.
- macOS ARM64 и Windows x64 — равноправные целевые платформы.
- CPU-first, GPU-accelerated, backend-agnostic.
- CUDA и Metal подключаются позднее в качестве опциональных ускорителей.
- Модульная архитектура согласно ТЗ.
- Исходная модель никогда не изменяется.
- Приоритет качества над агрессивным уменьшением количества полигонов.

**Начни реализацию M0 и первого вертикального среза M1.**

1. Проверь текущее окружение разработчика, установленные инструменты и версии.
2. Определи недостающие зависимости. Установи их при наличии необходимых разрешений.
3. Создай Git-репозиторий и структуру проекта согласно техническому заданию.
4. Настрой CMake, Ninja, CMakePresets и native CI для macOS ARM64 и Windows x64.
5. Создай минимальные build targets: assetopt_core, assetopt_backend_cpu, assetopt_cli, assetopt_worker и assetopt_tests.
6. Подключи cgltf и meshoptimizer с зафиксированными версиями.
7. Реализуй базовую внутреннюю модель данных SceneAsset с разделением геометрической топологии и per-corner атрибутов. Не допускай архитектурных решений, которые в будущем приведут к разрушению UV-швов, материалов или нормалей.
8. Реализуй импорт и экспорт GLB без оптимизации и проверь roundtrip.
9. Реализуй первое attribute-aware упрощение через meshoptimizer с учётом UV, нормалей, границ и допустимой ошибки.
10. Создай CLI с командами version, capabilities, inspect, validate и optimize.
11. Создай минимальный Blender Extension с кнопкой Optimize Asset, запуском отдельного worker-процесса, прогрессом, отменой и импортом результата в отдельную коллекцию.
12. Реализуй JSON-отчёт с фактическими метриками до и после обработки.
13. Добавь минимальные независимые проверки качества, включая проверку индексов, геометрии, UV, материалов, масштаба и pivot.
14. Проведи автоматические тесты и первый сравнительный benchmark с Blender Decimate.

**Требования к процессу разработки**

- Не ограничивайся написанием рекомендаций и демонстрационного псевдокода. Создавай реальные файлы проекта, собирай и запускай код.
- Используй актуальную официальную документацию библиотек и проверяй совместимость API.
- Не создавай фиктивные реализации, заглушки с ложным статусом success или неподтверждённые результаты тестирования.
- Не заявляй о поддержке Windows, пока сборка и тесты действительно не прошли на Windows.
- Не реализовывай всё техническое задание одновременно.
- После каждого небольшого этапа запускай сборку, тесты и исправляй обнаруженные ошибки.
- Веди документацию архитектурных решений, список реализованных функций и известных ограничений.
- Создай файлы AGENTS.md, README.md, PROGRESS.md, ROADMAP.md и docs/support-matrix.md для сохранения контекста между сессиями разработки.
- Техническое задание v1.1 должно оставаться главным источником требований проекта.
- Принимай обратимые технические решения самостоятельно, не требуя моего участия в каждом мелком вопросе.
- Если обнаружишь существенное противоречие в ТЗ, объясни его и предложи решение.

Для первого прототипа допускается один оптимизированный вариант текстурированной статической модели. После проверки этого среза продолжи реализацию независимых LOD0–LOD3 с автоматическими ограничениями ошибки.



Не подключай пока OpenVDB, CUDA, Metal, сложный remeshing и полноценный material casting. При этом архитектура должна предусматривать их дальнейшее подключение без переписывания ядра.



В конце этапа предоставь отчёт: какие файлы созданы, какие команды выполнены, какие тесты реально прошли, какие проблемы остались и как запустить прототип.



Приступай к реализации.
~~~~

## 2. Интерпретация задачи

Первый практический результат — одна статическая текстурированная модель, прошедшая GLB snapshot, независимый CPU worker и импорт отдельного результата в Blender. После подтверждения маршрута требовалось построить четыре независимых кандидата от одной поверхности и проверять их структурной и выборочной геометрической QA. Продуктовая цель была шире. Полноценное восстановление, кастинг, реконструкция, визуальные проверки рендерами и GPU оставались последующими работами.

Критическая зависимость — сохранение связей топологии и угловых атрибутов при GLB I/O. Геометрические позиции не должны сливать UV и нормали разных corner wedges. Результат допустим, если вход сохраняется побайтово или снимок не заменяет объект в сцене, преобразования выверены, а смена бюджета не нарушает gates. Реализация должна переноситься на Windows x64. Нативное подтверждение возможно только после запуска на Windows.

## 3. План реализации

Исходный план восстановлен из согласованного начального маршрута и промежуточных действий. Отдельный плановый файл до разработки не был зафиксирован.

1. Проверить ARM64 toolchain и Blender, создать CMake/Ninja/vcpkg-скелет и конфигурации macOS/Windows.
2. Зафиксировать зависимости, смоделировать SceneAsset, доказать GLB roundtrip на UV-шве и преобразованном объекте.
3. Проверить один CPU LOD, добавить BVH-метрики, ограничения, bounded retry, отчёт и транзакционную выдачу.
4. Подключить отдельно запускаемый worker к Blender и проверить отмену и импорт результата.
5. Расширить до LOD0–LOD3, запустить синтетическую регрессию, тест пользовательских Meshy и сравнение с Decimate при сопоставимом бюджете.

Фактическое уточнение — после первых пользовательских прогонов подключён декодер KHR_mesh_quantization и добавлена локальная заморозка участков с дефектами. Windows остался без фактического прогона из-за отсутствия remote/runner. Синтетический рельеф служил стабильной фикстурой результата, плоская сетка — фикстурой отклонения.

## 4. Критерии приёмки задачи

| Вид | Критерий |
|---|---|
| Обязательный | Сборка C++20, независимый CLI/worker, фиксированные библиотеки, 5 targets, пресеты macOS/Windows и нативная CI-конфигурация |
| Обязательный | Roundtrip с сохранением атрибутов, масштаба, pivot и материалов. Входный GLB и исходный объект неизменны |
| Обязательный | Optimize Asset запускает worker, показывает прогресс и отменяет работу. Импорт в отдельную коллекцию |
| Обязательный | Один сокращённый вариант, затем до четырёх независимых уровней, принятых только после проверок. JSON отчёт объясняет отказ и фактический бюджет |
| Обязательный | Фактические автоматические и сравнительные проверки. Windows отмечается подтверждённым только после выполнения на Windows |
| Желательный | Проверить несколько реальных Meshy и зафиксировать препятствия до начала repair |
| Экспериментальный | Измерить отличие от Decimate при сравнимом triangle budget и при одинаковых gates |
| Долгосрочный | Полноценный SDK класса Simplygon на macOS и Windows с реконструкцией, кастингом и независимым visual QA |

# ЧАСТЬ II. ФАКТИЧЕСКИЙ ПРОГРЕСС

## 5. Executive Summary

Реализован рабочий CPU-путь на macOS ARM64. Синтетический текстурированный Curved Checker прошёл Blender snapshot → C++ worker → четыре независимых LOD → отдельная коллекция. Вход 8 192 треугольника, выходы 3 276, 2 048, 984 и 410. Debug, Release, ASan/UBSan и модальный оператор с отменой проверены. Из 12 пользовательских Meshy GLB три дали хотя бы один принятый LOD, восемь были прочитаны, но не дали ни одного LOD, один отклонён при импорте. Итоговая доля полного успеха на этом корпусе 0/12. На Windows была только подготовлена конфигурация.

## 6. Хронология выполнения задачи

| Шаг | Действие, результат и решение |
|---|---|
| 1 | Проверена среда ARM64. Blender 5.2.0, CMake и Ninja уже установлены. vcpkg зафиксирован локально; валидаторы установлены для QA. Сборка впервые связала meshoptimizer с более высоким deployment target. Исправлено overlay-triplet с macOS 14.0 |
| 2 | Реализован раздельный учёт позиции и wedges, cgltf decode, повторная запись и проверка. Синтетический UV seam и отрицательный scale сохранились |
| 3 | Первая проверка плоской регулярной сетки обнаружила новые вырожденные треугольники и UV. Gates не менялись. Более сильный режим regularize в ранней пробе останавливал сокращение при выбранном лимите. Для сквозной проверки использован Curved Checker, плоская сетка осталась регрессией |
| 4 | В Blender установка ZIP лишала bundled worker execute bit. Исправлен запуск защищённой копии в рабочем каталоге задания. Фоновый прогон прошёл, а реальный GUI выявил ошибочное чтение `Event.timer`. Переход на throttled TIMER и отдельное состояние задания позволил проверить модальный путь в Blender 4.5.17 и 5.2.0 |
| 5 | Выполнено сравнение с Blender Decimate на Curved Checker и BoomBox. При близком triangle budget Decimate имел меньший p95 расстояния, а нативный результат сохранил структурные ограничения границы и атрибутов |
| 6 | Разобраны 12 Meshy. Выявлены KHR_mesh_quantization, WebP/texture transforms и дефекты топологии. Декодирование quantized positions и freeze дефектных зон добавили полезный выход для трёх моделей. Прототип ещё мог выдать `partial` с пустым списком. Дефект контракта сохранён как исторический |
| 7 | Зафиксирован корневой commit. Прогоны macOS подтверждены. Windows, полный M0/M1 и эффективность на реальных моделях остались частичными |

## 7. Выполнение поставленных требований

| ID оригинала | Требование | Статус | Сделано / остаток | Проверка или ограничение |
|---|---|---|---|---|
| 1–2 | Окружение и зависимости | VERIFIED | AppleClang, ARM64 CMake/Ninja/vcpkg, валидаторы | Нативная сборка и команды §17 |
| 3–5 | Git, пресеты/CI, основные targets | PARTIALLY_TESTED | 5 targets и два native CI пути | macOS CTest, actionlint. Windows runner отсутствовал |
| 6 | Закрепить cgltf и meshoptimizer | VERIFIED | cgltf 1.15, meshoptimizer 1.3 | vcpkg install и сборка |
| 7–8 | SceneAsset и GLB roundtrip | VERIFIED | Стабильные corner streams и повторное чтение core GLB | UV-шов, отрицательный scale и payload fixtures. Входной формат ограничен |
| 9 | Attribute-aware упрощение | PARTIALLY_TESTED | meshoptimizer, locks, quality limits, четыре независимых уровня | Синтетика и три частичных Meshy; принятие на всём корпусе низкое |
| 10 | CLI | VERIFIED | version, capabilities, inspect, validate, optimize, roundtrip, quality | cli_roundtrip_lods |
| 11 | Blender worker, кнопка, прогресс, отмена, отдельная коллекция | PARTIALLY_TESTED | Локальный ZIP и modal polling | Две версии Blender на Mac. ZIP Windows не испытан |
| 12–13 | Метрики и независимая QA | PARTIALLY_TESTED | JSON, BVH, AABB, индексы, границы, нормали, UV и сравнение export decode | Нет visual QA и точной проверки самопересечений |
| 14 | Автоматические тесты и Decimate | VERIFIED | CTest, две модели сравнения, скан коэффициентов на Curved Checker | Тесты, benchmark JSON и команды §17 |
| Процесс | Документация, запрет преждевременных backend, фактический отчёт | VERIFIED | README/AGENTS/ROADMAP/PROGRESS/матрица и исходное ТЗ | Commit `2e983ee`, отсутствуют GPU-зависимости |

## 8. Реализованная функциональность

- C++ Core — SceneAsset с позициями, corner wedges, примитивами, материалами и envelope атрибутов GLB.
- CPU Backend — attribute-aware meshoptimizer, закрепление границ, render-splits и экстремумов. Независимая выборка поверхностей, отчёт об отказах и максимум пять бюджетных попыток на примитив и уровень.
- Native CLI и worker — команды приложения, JSONL, отмена, staging и publish, инструкция по повторному запуску. Blender Python запускает worker и публикует принятые уровни в отдельной коллекции.
- GLB — статические треугольные примитивы с одним embedded buffer, основные атрибуты, PNG/JPEG и чтение KHR_mesh_quantization. Базовые материалы и узлы сохраняются в JSON envelope; quantized streams экспортируются float32.
- Частичный путь для повреждённых мешей — заморозка участков, без автоматического устранения дефекта. Внешний визуальный QA, local/global reconstruction, material casting, UV generation и collision generation отсутствуют.

## 9. Подробности реализации алгоритмов

| Компонент | Реализация, значения и ограничения |
|---|---|
| GLB Decode/Export | cgltf 1.15, собственный GLB writer и nlohmann-json 3.12.0 (vcpkg port #2). Исходные позиции соединяются по точному совпадению, render wedge хранится отдельно. GLB проверяет строки/размер/смещения/инварианты. Упаковка сохраняет полный tuple угла, payload материалов и байты изображений. Ограничения 512 MiB и 12 млн элементов accessor. Нет rigged, morph, внешних буферов, WebP/texture transforms. Время чтения и записи зависит от количества байтов и индексов |
| Упрощение | meshoptimizer 1.3, `meshopt_simplifyWithAttributes`; позиция нормируется диагональю AABB, локальный лимит передаётся как absolute error в нормированных координатах. Веса NORMAL 0,25, TEXCOORD 0,20, tangent 0,10 и handedness 0,25, остальные 0,08. Граница, швы, крайние позиции блокируются. Рабочий reference сохраняется. Сложность meshoptimizer отдельно не измерялась |
| LOD и adaptive | Исходные доли 40/25/12/5%. P95 лимиты 0,0005/0,001/0,003/0,008; max лимиты 0,002/0,005/0,012/0,030. Выбор делается только из структурно валидных кандидатов. При отказе пробуются мягкие бюджеты, в 0.1.0 возможен пустой `partial`. Уровни сравниваются с одной исходной геометрией, а не с соседним LOD |
| Geometry QA | Собственный triangle BVH, детерминированные двунаправленные ближайшие точки. Для каждой стороны 2 048 выборок поверхности и до 1 024 дополнительных corner samples. Расстояния нормированы на диагональ примитива. Отчёт содержит sampled P95/max/RMS, угол нормалей и UV. Проверяются открытые граничные рёбра, компоненты, новые вырождения, non-manifold и winding, атрибуты, мировой AABB и pivot. UV P95 ≤ 0,015, нормали P95 ≤ 20°. Выборка не даёт доказанной верхней границы и не заменяет снимки или проверку пересечений |
| Freeze и публикация | Грани вокруг проблемных участков остаются неизменными. Атомарный publish внутри одного файлового тома после повторного чтения. Ошибка, отмена, неподходящий исходник или topology locks могут прервать задачу. Cascade LOD и автоматическое закрытие дыр не включены |

## 10. Архитектурные изменения

Core отделён от CLI/worker и Blender. Между Blender и worker лежит файл снимка и JSONL, отмена передаётся маркером и может завершить процесс после тайм-аута. Такой выбор уменьшил связанность с Blender API и позволил проверять нативный CLI независимо. Угол геометрии и render wedge разнесены, чтобы сохранить атрибуты в присутствии совпадающих координат. Вариант прямого использования Blender Decimate для алгоритма отброшен требованиями. Native build использует общий C++/Python исходник и разные пресеты/доставки. Публичный стабильный C ABI, динамический backend API и заявленная переносимость рабочего процесса не подтверждены.

Добавлены JSON schema 1.0 для промежуточных результатов и событий, native libraries из vcpkg baseline `9eec002df1cd109f8f104cd966a763daf9751489`. Python Blender используется для адаптера. Компромисс — промежуточный GLB на диске, необходимость контроля диска и повторной сериализации. Сигнатуры сетки и renderer ограничены поддержанным форматом.

## 11. Изменённые файлы проекта

Во всех строках относящийся commit — `2e983ee`. Всего 47 созданных файлов.

| Путь | Тип | Назначение, изменение и причина |
|---|---|---|
| CMakeLists.txt, CMakePresets.json, vcpkg.json, cmake/, .github/workflows/native.yml | CREATED | Targets, presets macOS/Windows, overlay deployment target, фиксированные библиотеки и native CI |
| sdk/include/assetopt/, sdk/src/scene/scene.cpp, sdk/src/io/glb.cpp | CREATED | SceneAsset, corner wedges, разбор и запись GLB |
| sdk/src/backends/cpu/simplify.cpp, sdk/src/quality/quality.cpp | CREATED | meshoptimizer CPU и отдельная QA |
| sdk/src/pipeline/job.cpp, cli/, worker/ | CREATED | Независимое выполнение jobs, IPC, отмена, export/validation/manifest |
| blender_addon/, tools/package_extension.py, tools/test_extension.py | CREATED | UI, запускаемый worker, отдельная коллекция, сборка и smoke/GUI |
| schemas/, tests/, tools/validate_glb.cjs, tools/validate_reports.py | CREATED | Контракты отчёта, fixtures и валидация |
| benchmarks/, docs/, AGENTS.md, README.md, ROADMAP.md, прежний PROGRESS.md, THIRD_PARTY_NOTICES.md, .gitignore | CREATED | История, ТЗ, сравнения, поддержка, лицензии и исключение локальных артефактов |

## 12. Эксперименты и исследования

1. **Плоская сетка.** Цель — aggressive reduction при постоянном UV. Прототип обнаружил нулевые геометрические и UV-грани в отдельных вариантах. Проба regularize с прежней оценкой ошибки останавливала редукцию раньше. Гейты оставлены; регрессия контролирует отсутствие публикации этих дефектов.
2. **Curved Checker.** Проверены один LOD и четыре уровня от reference; 8 192 → 3 276/2 048/984/410. Текстуры и материалы сверены после декодирования. Это эксперимент на контролируемом меше.
3. **Decimate.** Для Curved Checker и BoomBox коэффициент Blender привязан к числу треугольников нативного результата. В открытых границах Decimate обнаружены отличия. Выборочное расстояние p95 у Decimate меньше на обоих примерах. Это измерение рабочих конфигураций, без вывода об общем превосходстве.
4. **Реальные Meshy.** По отчётам основные ограничения — новые non-manifold рёбра, изменение границы, ошибки плотности/нормалей и несовместимые расширения. Freeze и quantization.decode улучшили совместимость и безопасность пути; для большинства моделей требовался отдельный repair.
5. **Пакет Blender.** Фоновая проверка недостаточна для модальных событий. Произведён отдельный GUI запуск, исправления прав запуска и TIMER подтверждены в обеих используемых версиях Blender.

## 13. Benchmark Results

Источники — 12 локальных GLB владельца от Meshy, macOS ARM64, SDK 0.1.0, Release, CPU meshoptimizer 1.3 и preset `quality`. У прочитанных Meshy в отчётах 0 материалов и 0 текстур; разрешение и UV/texture-метрики для них NOT_APPLICABLE. Исходные измеренные дефекты сохранялись в замороженных зонах. Самостоятельный repair и отдельный repaired reference отсутствовали, поэтому сравнение «исправлено/осталось после repair» NOT_APPLICABLE. Бюджеты ниже — числа из отчётов, а не обещание выхода. Для alcove входные метрики не записаны до отклонения. Peak VRAM NOT_APPLICABLE для CPU-пути.

| Модель (уровень) | Треугольники | Geometry/render-вершины | Компоненты / границы | Вырожд./non-manifold/winding | Бюджеты LOD0–3 | Принятые LOD (сокращение) |
|---|---:|---:|---:|---:|---|---|
| Scoop (Low level) | 31756 | 15848/15848 | 4/472 | 2/0/0 | 12703/7939/3811/1588 | — |
| Ship Repair/1 (Medium UP Level) | 30570 | 15879/15879 | 158/1180 | 2/0/0 | 12228/7643/3669/1529 | — |
| alcove (Medium UP Level) | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_APPLICABLE | — |
| food counter (Medium UP Level) | 28854 | 15820/15820 | 349/1611 | 1/35/0 | 11542/7214/3463/1443 | — |
| woodshed/1 (Medium UP Level) | 30764 | 15775/15775 | 174/184 | 1/1/0 | 12306/7691/3692/1539 | LOD0 26150 (15.00%) |
| woodshed/2 (Medium UP Level) | 29114 | 15499/15499 | 276/1036 | 3/0/0 | 11646/7279/3494/1456 | — |
| drying rack with laundry (Medium level) | 31566 | 15788/15788 | 10/421 | 15/7/0 | 12627/7892/3788/1579 | — |
| fish-drying rack (Medium level) | 30226 | 15667/15667 | 77/1136 | 1/1/0 | 12091/7557/3628/1512 | LOD0 29864 (1.20%) |
| ships/1 (Medium level) | 30140 | 15636/15636 | 56/1758 | 0/6/0 | 12056/7535/3617/1507 | — |
| ships/2 (Medium level) | 30831 | 15886/15886 | 27/1921 | 2/0/1 | 12333/7708/3700/1542 | LOD0 30461 (1.20%), LOD1 30369 (1.50%) |
| stump with an axe (Medium level) | 31617 | 15868/15868 | 20/329 | 0/3/0 | 12647/7905/3795/1581 | — |
| Top level - Ship repair (Top level - Ship repair) | 28559 | 15614/15742 | 670/353 | 14/25/7 | 11424/7140/3428/1428 | — |

| Модель | SHA-256 | Вход / принятые LOD, байт | Worker, с | Peak RSS, MiB | Попыток | Статус и частые причины отклонения |
|---|---|---|---:|---:|---:|---|
| Scoop | `f95ac9875e649b7d77be1566173db6dc2265806ea67aca7f1fa13327b6361b3c` | 318180 / — | 1.369 | 126.9 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| Ship Repair/1 | `aef23f4ddf476e989ca23431fdea5545b3df4d785027083c38c93054a95126ce` | 311312 / — | 1.870 | 120.5 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| alcove | `2e350b8b6df98c86350c10ea50767162b1b0db313daac034121bf1a06d82afef` | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | 0 | Вход отклонён при проверке KHR_texture_transform, код 3 |
| food counter | `91964d231e438cbe08c5d9f1f7bbd39fe763156002a4dbf93e13eef54834988b` | 300544 / — | 1.964 | 98.1 | 20 | `partial`, `nonmanifold_edges_added`, `component_count_changed` |
| woodshed/1 | `0ef5125e6bb12be46ca36cb211a6617651d7c7c4960ddc0bd719b4b89ef990b9` | 311644 / 319252 | 2.146 | 92.2 | 15 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| woodshed/2 | `9c2821bdacea69d5c6d7cacb815514fd7bacd929412b245caa8df530993c5ccf` | 299536 / — | 4.875 | 109.6 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| drying rack with laundry | `f8ddea1d42d66db634dc97efad0f36838d2fc2ddf1ed5f99944c694d18509467` | 316556 / — | 1.246 | 111.1 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| fish-drying rack | `7d60f037732a40e42b42151fa1dbe1be31fb315e6b8636f622970c921bd99d52` | 307552 / 365752 | 1.372 | 100.6 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| ships/1 | `2f3e3574c1fe1e30f29e845e1c680f40e25a6f420953be2af8be4dbe0a283b0d` | 306788 / — | 5.315 | 106.6 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| ships/2 | `aa97e0d7235558fb6d06fbaaff1c97d4beddb17a8cbd053f2e9b9b250d086d41` | 312936 / 371916/370812 | 1.577 | 99.1 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| stump with an axe | `d2f548d25b07fe2e257ae0d630e80a924e978a089a32d57d4ca2cc4011aca30e` | 317508 / — | 1.189 | 90.2 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |
| Top level - Ship repair | `cb55d39919864810942571498831a93cd120205797ffaf8181a434579e882752` | 532340 / — | 3.085 | 103.8 | 20 | `partial`, `nonmanifold_edges_added`, `boundary_edges_changed` |

| Модель / LOD | P95 / D | max / D | P95 нормалей, ° |
|---|---:|---:|---:|
| woodshed/1 LOD0 | 6.8694e-05 | 0.0012214 | 1.651 |
| fish-drying rack LOD0 | 1.344e-16 | 0.00032296 | 0 |
| ships/2 LOD0 | 1.0881e-16 | 0.00016534 | 0 |
| ships/2 LOD1 | 1.0956e-16 | 0.00016534 | 0 |

P99, Silhouette IoU и визуальные измерения Meshy в версии 0.1.0 — NOT_MEASURED. Отклонения в таблице сгруппированы по частоте всех попыток; детальные найденные бюджетные попытки и причины по каждому уровню сохранены в [компактной выгрузке](assets/v1/reports/meshy-corpus.json).

Curved Checker — синтетический textured fixture с 8 192 треугольниками, выходы 3 276/2 048/984/410. Размеры GLB Curved Checker — 235 136 → 77 828/50 808/27 396/14 764 байт. Настоящий текстурированный glTF BoomBox — публичная контрольная модель Khronos с четырьмя текстурами, 6 036 → 4 226 в сравнении LOD0. Разрешения BoomBox не записаны в benchmark, NOT_RECORDED. Это не Meshy. [Curved Checker](assets/v1/reports/curved-checker-lods.json) · [Числа Decimate для BoomBox](assets/v1/benchmarks/boombox.json)

## 14. Сравнение с предыдущими версиями

| Метрика | До реализации | SDK 0.1.0 |
|---|---|---|
| Проверенный SDK | NOT_APPLICABLE | Локальный native CPU прототип |
| Принимаемые LOD | NOT_APPLICABLE | 4 на Curved Checker. 4 уровня суммарно на трёх Meshy |
| Контроль вида | NOT_APPLICABLE | Payload, UV и нормали. Рендеры NOT_TESTED |
| Время и память | Сопоставимого SDK нет | Метрики корпуса в §13. Межверсионный вывод отсутствует |
| Совместимость | Сопоставимого SDK нет | macOS ARM64 пакет проверен, Windows NOT_TESTED, alcove отклонён |

## 15. Сравнение с альтернативными алгоритмами

| Ассет | Треугольники CPU / Decimate | P95/D CPU / Decimate | Граничные рёбра CPU / Decimate | Результат |
|---|---:|---:|---:|---|
| Curved Checker | 3 276 / 3 275 | 0,00003130 / 0,00001864 | 256 / 99 | Decimate изменил границы |
| BoomBox | 4 226 / 4 226 | 0,00024620 / 0,00007309 | 194 / 526 | Decimate изменил границы и attribute layout |

На одинаковых gates Curved Checker проходил скан Decimate при коэффициенте 1,0. Проверены 0,3999, 0,55, 0,70, 0,85, 0,95 и 1,0, перебор дискретный. Медиана времени native процесса 21,34 мс, Blender вычисление modifier — 7,12 мс. Эти времена охватывают разные части процесса. Simplygon и альтернативная реконструкция NOT_TESTED. [Три запуска Curved Checker](assets/v1/benchmarks/curved-checker.json)

## 16. Visual Quality Assurance

Сравнительных рендеров реализации 0.1.0 нет. Renderer, камеры, holdout, разрешение, IoU и RGB — NOT_TESTED. Буферный roundtrip подтверждал атрибуты и embedded payload. Геометрический p95, UV pullback и углы нормалей не подменяют наблюдаемый внешний вид. В Optimize Asset включена только не-рендерная Geometry QA.

## 17. Тестирование

Все нижеперечисленные проверки выполнялись на macOS 15.6.1 ARM64. Числа в CTest относятся к тестовым группам. Группы покрывают несколько сценариев.

| Тест и команда | Конфигурация | Результат | Ограничения |
|---|---|---|---|
| `cmake --build --preset mac-arm64-cpu-release`, `ctest --preset mac-arm64-cpu-release` | Release | 2/2, 0 failures | core и cli_roundtrip_lods, контролируемые fixtures |
| `cmake --build --preset mac-arm64-cpu-debug`, `ctest --preset mac-arm64-cpu-debug` | Debug | 2/2, 0 failures | Та же область |
| `ctest --test-dir build/mac-arm64-cpu-sanitized` | Debug ASan+UBSan | 2/2, 0 failures | Целевые тесты, без полного fuzz |
| `python3 tools/test_extension.py BLENDER ZIP` и `--gui` | Blender 4.5.17 и 5.2.0 LTS | 4 из 4 запусков: 2 фоновых и 2 GUI. Импорт 4 LOD и отмена | Изолированные профили macOS. [Маркеры](assets/v1/logs/blender-smoke.txt) |
| `node tools/validate_glb.cjs .deps/glb-validator FILES...` | Khronos glTF Validator 2.0.0-dev.3.10 | 8/8 с нулём errors и warnings | Не проверяет форму и материалы рендером. [Сводка](assets/v1/reports/khronos-validation.json) |
| `.deps/qa/bin/python tools/validate_reports.py PACKAGE... --events EVENTS` | JSON Schema 2020-12 | Четырёхуровневый пакет, три частичных Meshy и JSONL прошли | Исторический schema contract позже изменён |
| `actionlint`, `otool -L`, `xcrun vtool -show-build`, `codesign --verify` | CPU worker | Валидация конфигурации и локального бинарника успешна | macOS 14 runtime, чистая установка и Win NOT_TESTED |
| SHA-256 входов перед/после, native optimize | 12 Meshy | 12/12 hashes совпали | Корпус содержит исходные дефекты, строки в §13 |
| `python3 benchmarks/compare.py … --scan-quality` | Release, Blender 5.2.0 | Две модели, по три повтора сравнения budgets | Quality scan на Curved Checker. Не сравнение сопоставимых участков по времени |

Windows native build/tests, macOS 14 runtime, clean installs, AT04/AT05, нативный render gate, GPU fallback и 100-job stress — NOT_TESTED.

## 18. Регрессии

| ID | Версия | Свидетельство и причина | Приоритет / состояние |
|---|---|---|---|
| AO-006 | 0.1.0 | Нативный export quantized inputs в float32 может увеличить байты при меньшем числе треугольников. Для Fish-drying rack 307 552 байта исходника против 365 752 выходного LOD0, по архивным пакетам §13 | P2, открыто. Оценить безопасный re-quantize как отдельный кандидат |
| AO-011 | 0.1.0 | Восемь прочитанных Meshy имели `partial` и пустой список. Причина — отсутствие проверки наличия usable LOD0 перед выдачей статуса | P1, открыто на момент v1 |
| AO-016 | 0.1.0 | В ранней пробе установленный ZIP лишал worker execute bit, а GUI падал на отсутствующем `Event.timer` | P1, исправлено до итогового commit; оба GUI smoke прошли |

У стартовой версии нет предыдущего release для регрессионного сравнения. В таблице фиксируются обнаруженные отклонения от задачи и исправленный сбой внутри итерации.

## 19. Текущее соответствие техническому заданию

### Milestones M0–M14 (§15.1)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| M0 | Research & setup | `PARTIALLY_TESTED` | Native skeleton, pinned deps, fixtures и CI | Обе native OS, licensing/SBOM и dependency spikes | macOS сборки, support matrix, actionlint | Начальная фиксация |
| M1 | Vertical slice | `PARTIALLY_TESTED` | Blender/GLB/worker/CLI и отдельный импорт | Проверка на Windows и CPU пакет/профили целиком | Textured fixture, CTest, оба Mac Blender GUI | Начальная фиксация |
| M2 | Analyzer/repair | `NOT_STARTED` | Измерения топологии и freeze в M1 | P02/P03, goldens AT02–AT05 | Доказательств repair нет | Начальная фиксация |
| M3 | Quality engine | `PARTIALLY_TESTED` | BVH и bounded geometry retries | Внешний вид, camera sampling/holdout и интеграция | core/CLI и Decimate metrics | Начальная фиксация |
| M4 | Visibility | `NOT_STARTED` | — | AT07–AT08, holdout render regression; no aggressive deletion for unknown use | NOT_TESTED | Начальная фиксация |
| M5 | Materials & UV | `NOT_STARTED` | — | AT10–AT13, validated texture transfer for new UV | NOT_TESTED | Начальная фиксация |
| M6 | Robust reconstruction | `NOT_STARTED` | — | AT04–AT06 on expanded corpus, reconstruction+rebake end-to-end | NOT_TESTED | Начальная фиксация |
| M7 | Packaging/performance | `NOT_STARTED` | — | AT14–AT20; shared and compatibility packages; resource bounds | NOT_TESTED | Начальная фиксация |
| M8 | Production v1 | `NOT_STARTED` | — | AT01–AT20 и AT23–AT28 в применимом обязательном объёме, оба native CPU релиза, tested clean/moderate/severe categories, known limitations documented | NOT_TESTED | Начальная фиксация |
| M9 | HLOD | `NOT_STARTED` | — | AT21; measured runtime advantage on modular village | NOT_TESTED | Начальная фиксация |
| M10 | Impostors | `NOT_STARTED` | — | AT22, runtime integration and fidelity evidence | NOT_TESTED | Начальная фиксация |
| M11 | GPU profiling & CUDA | `DEFERRED` | — | AT29 on Windows, fallback, measured end-to-end speedup; no mandatory GPU dependency | Владелец перенёс GPU на более поздний этап | Начальная фиксация |
| M12 | Metal | `DEFERRED` | — | AT29 on macOS; same contracts and QA; no forced Vulkan layer | Владелец перенёс GPU на более поздний этап | Начальная фиксация |
| M13 | Linux server | `NOT_STARTED` | — | same CPU corpus, packaging and server resource tests | NOT_TESTED | Начальная фиксация |
| M14 | Advanced R&D | `NOT_STARTED` | — | only merge algorithms that beat baseline on holdout and pass license checks | NOT_TESTED | Начальная фиксация |

### Pipeline P00–P15 (§6–7)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| P00 | Snapshot, transaction, preflight | `PARTIALLY_TESTED` | Снимок, проверка и staging | Crash recovery и полный resource preflight | Worker, отмена, SHA | Начальная фиксация |
| P01 | Decode, canonicalize, normalize | `PARTIALLY_TESTED` | Core GLB и KHR_mesh_quantization | Расширения, форматные варианты и полная canonicalization | GLB roundtrip и malformed fixtures | Начальная фиксация |
| P02 | Analyze / classify | `PARTIALLY_TESTED` | Базовая диагностика и известные дефекты | Adjacency/fan/classification и подробная диагностика | inspect, исходные Meshy отчёты | Начальная фиксация |
| P03 | Conservative mesh repair | `NOT_STARTED` | Freeze опасной зоны используется в упрощении | Консервативный repair и provenance | Проверки freeze, repair отсутствует | Начальная фиксация |
| P04 | Local / global reconstruction (ветвление, не обязательная операция) | `NOT_STARTED` | — | Стратегии локальной и глобальной реконструкции и validation | NOT_TESTED | Начальная фиксация |
| P05 | Visibility analysis, hidden geometry removal, constraints | `NOT_STARTED` | — | Visibility masks и консервативный отбор скрытых граней | NOT_TESTED | Начальная фиксация |
| P06 | LOD geometry candidates | `PARTIALLY_TESTED` | Независимые meshoptimizer кандидаты и ограничения | Proxy/recon, широкие реальные классы | Curved Checker 4 levels, результаты Meshy | Начальная фиксация |
| P07 | Geometry QC (до дорогого baking) | `PARTIALLY_TESTED` | Индексы, bounds, UV/нормали, boundary и близость | Self-intersections и полные quality profiles | core и выборочный BVH | Начальная фиксация |
| P08 | UV / material plan | `NOT_STARTED` | — | План UV/material для переноса внешнего вида | NOT_TESTED | Начальная фиксация |
| P09 | Cast channels / bake | `NOT_STARTED` | — | Native caster и Blender bake | NOT_TESTED | Начальная фиксация |
| P10 | Textures / atlas / GPU data | `NOT_STARTED` | — | Atlas, mipmaps, GPU data и texture compression | NOT_TESTED | Начальная фиксация |
| P11 | Visual QA и candidate selection | `NOT_STARTED` | Геометрический отбор в P07/P12 | Visual renderer, holdout, выбор по рендерам | Рендеры NOT_TESTED | Начальная фиксация |
| P12 | Resolve LOD set | `PARTIALLY_TESTED` | Сортировка/отказ LOD и отчёт | Исключить пустой partial и реализовать все критерии набора | Пустой partial наблюдался на 8 Meshy | Начальная фиксация |
| P13 | Collision / HLOD / impostor | `NOT_STARTED` | — | Collision proxy и отдельно HLOD/impostors | NOT_TESTED | Начальная фиксация |
| P14 | Export / decode validation | `PARTIALLY_TESTED` | GLB export/re-decode и проверка roundtrip | Runtime profiles, compressed paths и QA после упаковки | Khronos и CLI | Начальная фиксация |
| P15 | Commit, report, Blender import | `PARTIALLY_TESTED` | Staging publish, JSON/Blender import | Crash recovery, диагностика и parity | GUI и worker smoke | Начальная фиксация |

### Functional requirements F01–F14 (§1.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| F01 | Импорт GLB/glTF и захват выбранной геометрии Blender; пакетный CLI без UI. | `PARTIALLY_TESTED` | GLB, Blender capture и native CLI | Полный glTF и пакетный режим | GLB fixture, CLI, GUI | Начальная фиксация |
| F02 | Неизменяемый исходник, резервная копия, восстановление после сбоя. | `PARTIALLY_TESTED` | Snapshot и транзакция без модификации входа | Recovery после сбоя и покрытие дисковых отказов | SHA-256 и отмена | Начальная фиксация |
| F03 | Диагностика сетки, материалов, UV, текстур, трансформаций и видимости. | `PARTIALLY_TESTED` | Базовые geometry/payload/transform метрики | Полная диагностика материалов, текстур и видимости | inspect и JSON | Начальная фиксация |
| F04 | Безопасный ремонт; локальная реконструкция дефектов; отдельный путь реконструкции тяжело повреждённых поверхностей. | `NOT_STARTED` | Freeze в M1 | Repair, local и severe reconstruction | Нет repair тестов | Начальная фиксация |
| F05 | Выявление скрытой геометрии с консервативной политикой удаления. | `NOT_STARTED` | — | Полное требование | NOT_TESTED | Начальная фиксация |
| F06 | Атрибутно-зависимое упрощение, сохранение силуэта и критических деталей, независимые кандидаты LOD0–LOD3. | `PARTIALLY_TESTED` | Attribute-aware LOD с геометрической QA | Широкая визуальная проверка и больше классов | Curved Checker, 3 Meshy partial | Начальная фиксация |
| F07 | UV unwrap/packing, объединение совместимых материалов, перенос PBR-каналов, normal map, AO; сохранение исходных UV там, где это выгодно. | `PARTIALLY_TESTED` | Сохранение UV/текстур в поддержанном GLB | Unwrap/packing, merging, PBR/normal/AO transfer | UV/material roundtrip | Начальная фиксация |
| F08 | Оптимизация для GPU: индексные/вершинные буферы, компрессия текстур, mipmaps, экспорт с проверкой совместимости. | `PARTIALLY_TESTED` | Проверенный обычный GLB export | GPU packing, mip и codec paths | Khronos validation | Начальная фиксация |
| F09 | Автоматический контроль геометрии и рендеров; откат или ослабление настроек при дефекте; отчёт о невозможности достигнуть бюджета. | `PARTIALLY_TESTED` | Geometry gates, bounded retry и отчёт | Render gate и строгий fallback | Planar negative fixture | Начальная фиксация |
| F10 | Выходные LOD, коллизии (для поддерживаемого класса объектов), манифест с ошибкой и правилами переключения, машиночитаемый отчёт. | `PARTIALLY_TESTED` | LOD и machine-readable manifest/report | Коллизии, switching/error rules | CLI и output packages | Начальная фиксация |
| F11 | Асинхронный worker относительно интерфейса Blender, отмена, прогресс, ограничение RAM/VRAM, воспроизводимые задания. | `PARTIALLY_TESTED` | Асинхронный worker, progress и отмена | RAM/VRAM budgets и воспроизводимость нагрузок | GUI/CLI smoke | Начальная фиксация |
| F12 | Стабильный SDK API, CLI, конфигурация, логирование, версионирование форматов и тесты. | `PARTIALLY_TESTED` | CLI, JSON schemas, logs и тесты | Стабильный SDK API/ABI и полный configuration model | CTest, JSON Schema | Начальная фиксация |
| F13 | Полный обязательный CPU pipeline на Windows x64 и macOS ARM64 без CUDA, Metal, Vulkan, сети и установки SDK разработчика. Одинаковые обязательные функции и пороги качества, нативные пакеты для обеих ОС, проверенный CPU fallback. GPU-ускорение поэтапное и опциональное; отсутствие GPU не считается `partial`. | `BLOCKED` | CPU Mac runtime локально проверен | Полный CPU pipeline и нативный parity на Windows | Mac GUI/CLI; нет Win runner | Начальная фиксация |
| F14 | Определение возможностей системы и устройств до начала задания; лимиты и телеметрия для discrete/unified memory; автоматический выбор backend по этапам; подробный отчёт о реальном исполнении и fallback. Формат выходного ассета не зависит от ОС обработки. | `PARTIALLY_TESTED` | Capabilities, измерение RSS и backend в отчёте | Выбор устройства по этапам, лимиты и проверка fallback | CLI capability и reports | Начальная фиксация |

### Acceptance tests AT01–AT29 (§14.2)

| ID | Название или требование из ТЗ | Статус | Реализовано | Осталось | Фактическое подтверждение | Изменение |
|---|---|---|---|---|---|---|
| AT01 | Один клик Blender | `PARTIALLY_TESTED` | Кнопка, новый пакет/коллекция, исходник сохранён на Mac | Расширенный корпус и Windows execution | 4 smoke-запуска Blender | Начальная фиксация |
| AT02 | GLB seam split | `PARTIALLY_TESTED` | UV seam GLB сохранился | Intended PartID и расширенная topology QA | CLI GLB seam fixture | Начальная фиксация |
| AT03 | Дубли / degenerate triangles | `NOT_STARTED` | — | Удалены доказуемые дефекты, индексы/атрибуты валидны | NOT_TESTED | Начальная фиксация |
| AT04 | Fold/self-intersection | `NOT_STARTED` | — | На goldens исправление проходит метрики; ambiguous real case явно flagged | NOT_TESTED | Начальная фиксация |
| AT05 | Малый hole vs intended portal | `NOT_STARTED` | — | Случайный тестовый дефект заполнен, дверь/топка не закрыты | NOT_TESTED | Начальная фиксация |
| AT06 | Thin fabric | `NOT_STARTED` | — | Не превращается в solid, границы/alpha/толщина сохранены в пределах профиля | NOT_TESTED | Начальная фиксация |
| AT07 | Скрытый куб в замкнутой коробке | `NOT_STARTED` | — | В static exterior profile безопасно удалён; при interior unknown политика conservative | NOT_TESTED | Начальная фиксация |
| AT08 | Кладка с видимыми швами | `NOT_STARTED` | — | Hard-delete не добавляет дыр из holdout ракурсов | NOT_TESTED | Начальная фиксация |
| AT09 | LOD generation | `PARTIALLY_TESTED` | Четыре distinct LOD в порядке уменьшения | Расширенный corpus и visual gates для штатного пути | Curved Checker 8192→3276/2048/984/410 | Начальная фиксация |
| AT10 | UV repack | `NOT_STARTED` | — | Нет unintended overlaps, chart padding проходит mip тест, atlas корректно перенесён | NOT_TESTED | Начальная фиксация |
| AT11 | Normal transfer | `NOT_STARTED` | — | Known high→low normal fixture корректен на mirrored UV и sharp seams; grazing light QA | NOT_TESTED | Начальная фиксация |
| AT12 | PBR | `PARTIALLY_TESTED` | Проверено сохранение основных texture/material payload | PBR channels, factors, sampler/color-space fixtures полностью | Curved Checker/BoomBox roundtrip | Начальная фиксация |
| AT13 | Texture reuse | `NOT_STARTED` | — | Соседние совместимые LOD не создают лишние unique texture sets в shared runtime profile | NOT_TESTED | Начальная фиксация |
| AT14 | Compression | `NOT_STARTED` | — | Output после decode проходит QA, required extensions соответствуют target capabilities | NOT_TESTED | Начальная фиксация |
| AT15 | Export roundtrip | `PARTIALLY_TESTED` | Проверен GLB roundtrip с исходными bounds и pivot | Расширенные форматы и native parity | 8 Khronos GLB, 0 errors/warnings | Начальная фиксация |
| AT16 | Collision | `NOT_STARTED` | — | Примитив/convex/triangle proxy не перекрывает protected проходы; limits engine соблюдены | NOT_TESTED | Начальная фиксация |
| AT17 | Failure/retry | `PARTIALLY_TESTED` | Вырожденный кандидат отклоняется, есть retries | Пустой partial: нужен валидный fallback или failed | Planar fixture и Meshy отчёты | Начальная фиксация |
| AT18 | Cancel / crash / disk full | `PARTIALLY_TESTED` | Отмена и сохранение источника | Crash/disk-full и восстановление corrupt output | Worker/Blender cancel и SHA | Начальная фиксация |
| AT19 | Malformed input | `PARTIALLY_TESTED` | Враждебные/неверные offsets и индексы отклонены | Fuzz program и контролируемый OOM | CTest malformed, ASan/UBSan | Начальная фиксация |
| AT20 | Batch/CLI | `PARTIALLY_TESTED` | CLI и детерминированные fixtures | 100 jobs, утечки, reuse | CLI tests; stress NOT_TESTED | Начальная фиксация |
| AT21 | HLOD (v2) | `NOT_STARTED` | — | Parent/child selection, portal safety, measured draw calls/culling, shared textures | NOT_TESTED | Начальная фиксация |
| AT22 | Impostor (v2) | `NOT_STARTED` | — | Holdout views и lighting/alpha QA, shader + metadata совместимы с target | NOT_TESTED | Начальная фиксация |
| AT23 | Native CPU parity | `BLOCKED` | Проверены локальные macOS CPU fixtures | Обязательный объём AT01–AT20 на обеих ОС | Windows NOT_TESTED | Начальная фиксация |
| AT24 | Packaging | `PARTIALLY_TESTED` | ARM64 ZIP установлен изолированно, проверена локальная подпись | Windows, clean machines, update/uninstall, release signing | ZIP smoke, codesign и otool | Начальная фиксация |
| AT25 | Backend failure | `NOT_STARTED` | — | Эмулировать driver/device lost, OOM, timeout, incompatible feature; bounded fallback на CPU из checkpoint или явная typed failure; не публиковать повреждённый output | NOT_TESTED | Начальная фиксация |
| AT26 | Cross-platform fidelity | `BLOCKED` | Тестовый corpus существует | Запустить идентичный набор и сравнить обе платформы | Windows runner отсутствует | Начальная фиксация |
| AT27 | Resource accounting | `PARTIALLY_TESTED` | Измерен process RSS на unified memory Mac | Лимиты и давление на discrete/unified, tiling, двойной счёт | Worker reports; стресс NOT_TESTED | Начальная фиксация |
| AT28 | OS filesystem / IPC | `PARTIALLY_TESTED` | Unicode/пробелы, простая отмена и IPC | Windows/long paths/case collisions, stale lock, disk/permission/crash | CLI и Blender smoke | Начальная фиксация |
| AT29 | GPU parity (при выпуске backend) | `DEFERRED` | — | CUDA/Metal сравниваются с CPU reference по operation-level fixtures и end-to-end QA; отсутствие ускорителя не ломает CPU pipeline; ускорение подтверждено полным временем с transfers | Владелец перенёс GPU на более поздний этап | Начальная фиксация |

## 20. Текущая архитектура проекта

| Компонент | Фактическое состояние |
|---|---|
| C++ Core, SceneAsset | Рабочий статический GLB skeleton на C++20; per-corner данные и envelope |
| CPU Backend, Simplification | Применяется в worker, meshoptimizer 1.3 с ограничениями |
| CLI, Worker, Blender Extension | Проверены на ARM64; файловый IPC, прогресс, отмена, отдельная коллекция. Стабильный ABI и crash recovery ещё отсутствуют |
| Mesh Analyzer, Mesh Repair | Статистики и freeze; самостоятельные P02/P03 отложены |
| Reconstruction / visibility / collision | NOT_STARTED |
| Quality Engine | Выборочный BVH и export QA; visual QA отсутствует |
| Material / UV / Texture | Pass-through основных потоков и PNG/JPEG; generation, transfer, bake и GPU compression отсутствуют |
| Export | GLB decode с сопоставлением геометрии/payload; manifests и отчёт |
| Platform abstractions | CMake presets, native ZIP для Mac, CI; Windows не проверен |
| CUDA, Metal | Запланированы, интерфейсы реальных backend отсутствуют |

В нативном ядре используются cgltf 1.15, meshoptimizer 1.3, nlohmann-json 3.12.0#2.

## 21. Platform Support Matrix

Рабочая машина — Apple M2 Max, 32 GiB unified RAM; точное число GPU-ядер NOT_RECORDED. macOS 15.6.1 ARM64, Xcode 26.3, Apple Clang 17.0.0, Ninja 1.13.2 и CMake 4.5.1.

| Цель | Сборка | Тесты | Пакет и backend |
|---|---|---|---|
| macOS ARM64 | Native Debug/Release/ASan+UBSan | Прошли | CPU ZIP реально запущен на 15.6.1. Deployment target 14.0, запуск на 14.0 NOT_TESTED |
| Windows x64 | Пресеты и CI, фактическая сборка NOT_TESTED | NOT_TESTED | Native Windows ZIP и parity не подтверждены |
| Blender 4.5.17 LTS | Host ARM64 | Snapshot, импорт и отмена в background/GUI | Локальный ZIP установлен |
| Blender 5.2.0 LTS | Host ARM64 | Те же проверки | Локальный ZIP установлен |
| CPU / CUDA / Metal | CPU проверен | GPU NOT_TESTED | CUDA/Metal только план |

## 22. Известные проблемы и технический долг

Дата обнаружения записей ниже — 2026-12-02. ID присвоены при миграции, технические свидетельства относятся к этому выпуску.

| ID | Приоритет | Влияние, причина и план на момент v1 | Статус |
|---|---|---|---|
| AO-001 | P1 | Windows native parity неизвестен. Получить runner/remote и прогнать общий корпус | BLOCKED |
| AO-002 | P1 | alcove отклонён по неподдержанному texture transform/WebP. Добавить reader и fixtures | OPEN |
| AO-003 | P1 | Полный успех Meshy 0/12. Топологические дефекты и gates мешают reduction. Внедрить P02/P03 и retry возле дефектов | OPEN |
| AO-005 | P1 | По рендерам нет проверки или автоматического выбора. Добавить внешний renderer и holdout | OPEN |
| AO-006 | P2 | Экспорт float32 может увеличивать GLB. Проверить re-quantization с повторным decode/QA | OPEN |
| AO-007 | P1 | Выборочное расстояние не выявляет все складки и самопересечения. Нужен отдельный тест AT04 | OPEN |
| AO-009 | P2 | Надёжный контроль памяти, отказа и ресурсов не завершён. Выполнить stress, crash/disk-full | OPEN |
| AO-010 | P2 | Deployment target 14.0, чистые системные установки и distribution подписи не проверены | OPEN |
| AO-011 | P1 | `partial` возможен без пригодного LOD0. Исправить P12 и проверить exit codes | OPEN |
| AO-012 | P2 | Нет выделенного корпуса текстурированных AI. Добавить лицензированные или локально разрешённые источники | OPEN |
| AO-014 | P2 | CLI/IPC существуют, стабильный SDK API/ABI и batch stress отсутствуют | OPEN |
| AO-016 | P1 | Разрешение на запуск worker и модальный TIMER исправлены, GUI smoke в обеих версиях | RESOLVED |

## 23. Максимальная автоматизация — One-Click Pipeline

| Компонент | Режим |
|---|---|
| Snapshot, запуск worker, progress, cancellation | Автоматически после Optimize Asset |
| Анализ, классификация, выбор алгоритма | Метрики и фиксированный CPU-профиль автоматически. Полный выбор стратегии не реализован |
| Безопасный ремонт и реконструкция | Freeze дефектной зоны автоматически; рабочий repair/reconstruction не реализованы |
| Выявление и удаление скрытой геометрии | Не реализовано |
| Упрощение и независимые LOD | Автоматически, для поддержанных треугольных GLB |
| UV, перенос материалов, bake | Сохранение известных потоков и payload автоматически. Generation, transfer и bake не реализованы |
| Geometry QA, bounded retries, выбор результата | Автоматически. Уровень может отсутствовать |
| Visual QA | Не реализовано |
| Экспорт, импорт | Автоматически в новый пакет и коллекцию. CLI доступен отдельно |

## 24. Итоговая оценка выполнения задачи

Максимально подтверждённый объём — вертикальный статический CPU срез на macOS с CLI, GLB roundtrip, четырьмя синтетическими LOD, отдельным worker, Blender GUI и численной QA. M0/M1 для двух платформ не завершены. Производственная пригодность Meshy не доказана, Windows не запускался. Историческая запись закрыта как PARTIAL.

## 25. Independent Technical Review

- Точное объединение геометрических позиций в 0.1.0 рискует связать независимые vertex fans. Corner wedges спасают атрибуты, но не исправляют граф контактов. Проверить при переходе на edge-evidence импорт.
- BVH выборка измеряет 6 144 точки для типичной пары, систематические тонкие детали и невидимые поверхности могут быть пропущены. Нужны dense/reference и визуальные кейсы.
- Проверка exact boundary полезна для защиты открытых компонентов, но сериализация Blender создаёт различия даже при близкой форме. Сопоставить границы и отдельно вклад экспортёра.
- Пустой `partial` и число почти одинаковых LOD могут завысить продуктовую оценку. Требуется usable LOD0 contract и подсчёт принятых сокращений.
- GLB может стать больше без ухудшения поверхности из-за float32. Учитывать реальные bytes независимо от triangles.

## 26. Рекомендуемые следующие этапы

1. **P1, M2.** Разобрать topology defects на Scoop, исправлять доказанные дубли, вырождения и конфликтующие fans с сохранением source и provenance. Проверка — хотя бы один сокращённый, пригодный LOD на Scoop и контролируемые тесты защищённых разрывов.
2. **P1, начальный M3.** Внешние фиксированные камеры, holdout и Before/After/Difference. Критерий — воспроизводимые измерения и отчёт о видимых просветах. Ограничение — тестовый корпус пока преимущественно без текстур.
3. **P1, нативная проверка Windows.** Нужен runner и установочный прогон. Критерий — та же версия, набор fixtures, gates и CLI/Blender smoke.
4. Вопрос консультанту — достаточно ли геометрической информации для безопасного fan split и какие случаи должны блокировать ремонт? Вопрос владельцу — какой следующий реалистичный корпус среднего и высокого уровня использовать после Low?

[Снимок прежнего PROGRESS.md](archive/PROGRESS-before-migration.md)
