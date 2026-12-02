# AI Asset Optimizer SDK
## Техническое задание на разработку независимого SDK и аддона Blender для автоматического восстановления и оптимизации 3D-ассетов

**Редакция:** 1.1 · 02.12.2026 (кроссплатформенная редакция)  
**Статус:** проект технической спецификации для реализации, не описание готового ПО.  
**Целевые платформы v1:** Windows 11 x86-64 и macOS ARM64 (Apple Silicon) на равных правах; Linux x86-64 — дополнительная серверная цель после v1.  
**Архитектурный принцип:** Cross-Platform / CPU-First / GPU-Accelerated / Backend-Agnostic. CPU обеспечивает весь обязательный функционал поддерживаемого класса моделей; GPU является ускорителем, а не условием работоспособности.  
**Целевое применение:** статические игровые модели, AI-generated meshes, сканы, модульные конструкции, окружение, здания.  
**Принцип:** качество прежде агрессивного сокращения; автоматизация прежде ручного труда; измеряемая производительность прежде предположений.

> Назначение проекта — самостоятельно реализовать класс возможностей Simplygon SDK (reduction, repair, remeshing, material casting, aggregation, visibility, HLOD, impostors), не копируя его закрытый код и не предполагая, что внутренние алгоритмы Simplygon известны. Публичная документация используется как ориентир по функциональности [R01]. Выбранные алгоритмы и пороги ниже — проектные решения, подлежащие проверке на корпусе моделей, а не результаты выполненных бенчмарков.

---

## История изменений редакции 1.1

- macOS ARM64 перенесена из отложенной стадии в обязательные release gates v1, наравне с Windows x64; Linux — дополнительная цель, а не блокер первого релиза.
- Уточнены выбор библиотек, архитектура compute backend, платформенная изоляция, обнаружение устройств, выбор и отказоустойчивость бэкендов, общий бюджет памяти для Apple Silicon.
- Зафиксированы native сборки, упаковка, подпись, установка, CI и тесты качества на обеих ОС; GPU-ускорение вынесено в отдельные milestones после CPU baseline.
- Обновлены сценарий запуска, параметры, схема отчёта, ADR, тесты и план разработки. Алгоритмические требования P00–P15, material casting, fidelity gates и архитектура выходного ассета сохранены.
- Поддержка библиотеками двух платформ проверена по документации только в части указанных возможностей; реальная сборка полного dependency graph и бенчмарки остаются задачей M0. Новые пороги и версии ОС являются предлагаемыми инженерными требованиями, а не измеренными результатами.

## 0. Содержание

1. Цели, границы и пользовательский сценарий
2. Критерии готовности результата и профили качества
3. Языки, технологии и зависимости
4. Архитектура SDK, worker, CLI и аддона
5. Внутренняя модель данных, координаты, инварианты
6. DAG обработки и политика принятия решений
7. Подробная спецификация этапов P00–P15
8. Material casting, UV и оптимизация текстур
9. Математика LOD, контроль качества и автоматические повторные попытки
10. HLOD, impostors и физика
11. API, CLI, протокол событий и конфигурация
12. Архитектура выходного пакета и интеграция Blender
13. Производительность, устойчивость и безопасность
14. Тестирование, бенчмарки и критерии приёмки
15. План разработки, риски, границы автоматизации
16. Источники и обязательные исследования перед фиксацией зависимостей

---

## 1. Цель и границы продукта

### 1.1. Постановка задачи

Пользователь загружает в Blender произвольную статическую AI-модель, выбирает один объект или группу объектов и нажимает **Optimize Asset**. Входная модель может иметь сотни тысяч или миллионы треугольников, рваную/самопересекающуюся геометрию, неправильные нормали, неравномерную плотность, дублированные вершины, островки, отверстия, плохие UV, низкокачественные или множественные текстуры. Также входом может быть аккуратно собранная печь из сотен кирпичей или дом из досок и черепицы.

Программа анализирует вход, выбирает безопасную стратегию ремонта, строит варианты LOD, при необходимости создаёт новую поверхность и переносит внешний вид на неё, проверяет результат, экспортирует и добавляет его в Blender. Исходник остаётся редактируемым и неизменным.

### 1.2. Обязательные функции (MUST)

- F01. Импорт GLB/glTF и захват выбранной геометрии Blender; пакетный CLI без UI.
- F02. Неизменяемый исходник, резервная копия, восстановление после сбоя.
- F03. Диагностика сетки, материалов, UV, текстур, трансформаций и видимости.
- F04. Безопасный ремонт; локальная реконструкция дефектов; отдельный путь реконструкции тяжело повреждённых поверхностей.
- F05. Выявление скрытой геометрии с консервативной политикой удаления.
- F06. Атрибутно-зависимое упрощение, сохранение силуэта и критических деталей, независимые кандидаты LOD0–LOD3.
- F07. UV unwrap/packing, объединение совместимых материалов, перенос PBR-каналов, normal map, AO; сохранение исходных UV там, где это выгодно.
- F08. Оптимизация для GPU: индексные/вершинные буферы, компрессия текстур, mipmaps, экспорт с проверкой совместимости.
- F09. Автоматический контроль геометрии и рендеров; откат или ослабление настроек при дефекте; отчёт о невозможности достигнуть бюджета.
- F10. Выходные LOD, коллизии (для поддерживаемого класса объектов), манифест с ошибкой и правилами переключения, машиночитаемый отчёт.
- F11. Асинхронный worker относительно интерфейса Blender, отмена, прогресс, ограничение RAM/VRAM, воспроизводимые задания.
- F12. Стабильный SDK API, CLI, конфигурация, логирование, версионирование форматов и тесты.
- F13. Полный обязательный CPU pipeline на Windows x64 и macOS ARM64 без CUDA, Metal, Vulkan, сети и установки SDK разработчика. Одинаковые обязательные функции и пороги качества, нативные пакеты для обеих ОС, проверенный CPU fallback. GPU-ускорение поэтапное и опциональное; отсутствие GPU не считается `partial`.
- F14. Определение возможностей системы и устройств до начала задания; лимиты и телеметрия для discrete/unified memory; автоматический выбор backend по этапам; подробный отчёт о реальном исполнении и fallback. Формат выходного ассета не зависит от ОС обработки.

### 1.3. Расширенный объём (SHOULD, после базового SDK)

HLOD кластеров, многовидовые impostors, дополнительные профили движков, GPU baking/raster visibility, семантическая классификация, поиск повторяющихся модулей, ретопология в квады как отдельный опциональный режим, частичное восстановление отсутствующих поверхностей.

### 1.4. Не входит в первую версию

Персонажи со skinning/morph targets, сохранение анимации и симуляций, универсальная реконструкция потерянных деталей по смыслу, автоматическое улучшение художественного стиля, генерация новых PBR-свойств с гарантией физической достоверности, гарантия watertight для всех типов мешей, автоматическое переключение LOD во всех игровых движках. Для разрушимых, движущихся, интерактивных элементов и растительности нужны специальные политики; нельзя агрессивно удалять геометрию в рамках статического профиля.

### 1.5. Сценарий одного нажатия

1. Пользователь выделяет объект/коллекцию; профиль `Quality First` выбран по умолчанию.
2. Аддон фиксирует выбранные объекты, единицы, pivot, evaluated meshes и материалы; сохраняет копию исходного проекта/пакета.
3. Запускается подписанный/проверенный для данной платформы локальный worker. Preflight проверяет совместимость, определяет CPU/GPU capabilities и выбирает бэкенды по этапам. Интерфейс не блокируется, отображает этап, процент, предупреждения, расход памяти, выбранные устройства, Cancel. По умолчанию `auto` с разрешённым CPU fallback.
4. SDK классифицирует модель и строит план. На основе проверок автоматически меняет стратегию, но не перезаписывает источник.
5. Создаёт LOD и варианты материалов, выполняет проверки, выбирает наиболее лёгкие варианты, прошедшие пороги качества.
6. Записывает результаты в staging и валидирует экспорт; публикует их атомарно. Возвращает статус `success`, `partial`, `failed`, `cancelled`.
7. Аддон импортирует прошедшие уровни в отдельную коллекцию, скрывает остальные уровни в viewport, показывает сравнение, отчёт и путь к файлам. Исходник остаётся доступен.

Один клик — способ запуска, не обещание одинакового качества для любой модели. Если данных недостаточно, автоматически выбирается сохранение оригинальной поверхности, помечается дефект или уровень пропускается. Никаких бесконечных повторов или скрытых разрушительных действий.

## 2. Определение качества и профили

### 2.1. Что означает «сделать конфетку» технически

- Визуальный силуэт, масштаб, характерные детали и материалы совпадают с исправным видом источника на заданной экранной дистанции.
- Нет добавленных дыр, сломанных UV, непредусмотренных пересечений, выворачивания, мерцания и явных дефектов переноса текстур.
- Есть монотонно уменьшающиеся по сложности LOD с измеренной ошибкой, а не просто четыре файла с разным процентом Decimate.
- Снижаются расходы на геометрию, материалы, загрузку и видеопамять; измеряются раздельно. Один mesh не равен одному draw call.
- Тонкие части, швы, полости, топки, окна и проходимые двери не исчезают вблизи игрока.
- Новый UV допускается только с соответствующим material casting. При сохранении UV нельзя обещать отсутствие растяжения после изменения формы: это проверяется.

### 2.2. Профили

| Профиль | Предназначение | Приоритет | Стратегия |
|---|---|---|---|
| `quality` (default) | AI-модели, hero props | Fidelity > budget > time | Локальный ремонт; консервативное culling; adaptive LOD; строгие проверки |
| `balanced` | массовые статические props | Fidelity / cost | Более свободный reduction и атласы |
| `mobile` | ограниченная GPU/RAM | бюджет с порогом качества | ниже texel density, лимит материалов, proxy |
| `architecture` | дома, печи, интерьеры | сохранение проёмов | защищённые проходы, двухсторонняя проверка |
| `thin_surface` | ткань, листы, сетки | сохранить поверхность | без принудительного solid remesh; отдельный alpha путь |
| `modular` | кирпичи, доски, крыши | инстансы и редактируемость | сохранить ID частей, shared mesh/material, кластерный HLOD |

Профили не разрешают молча нарушать жёсткие ограничения. Если задан жёсткий бюджет и он несовместим с качеством, итог `partial` с причиной.

## 3. Технологический стек и решение по языкам

### 3.1. Основной стек

| Слой | Технология | Назначение |
|---|---|---|
| Геометрическое ядро | **C++20**, CMake, Ninja | Плотные массивы, BVH, локальный ремонт, QEM, SDF, параллельные вычисления, независимая поставка |
| Публичный native API | C ABI + C++ RAII wrappers | Стабильная ABI, opaque handles, интеграции с движками; без STL-типов через ABI |
| Blender add-on | **Python 3 версии, поставляемой Blender**, bpy | Выбор, snapshot, UI, импорт, коллекции, progress polling |
| CLI/worker | C++20; JSON/JSONL | Обработка без Blender, batch, IPC, управление задачами |
| Опциональные Python bindings | pybind11 | Исследования, автоматизация, offline notebooks; не обязательны для Blender UI |
| CPU parallel | oneTBB + SIMD через библиотеки | BVH, raster/bake tiles, SDF, атласы, метрики |
| GPU (опционально, после CPU baseline) | Windows/Linux: CUDA C++ / OptiX; macOS: Objective-C++ bridge + Metal Shading Language (MSL); Vulkan — R&D | Видимость, ray casting, baking, объёмные вычисления только по результатам профилирования; CPU остаётся эталоном |
| Алгоритмические прототипы | Python + NumPy/SciPy | Быстрые эксперименты и независимый reference; не основной цикл по миллионам граней |
| ML (optional) | PyTorch для R&D; ONNX Runtime при поставке | Классификация и подсказки стратегии; не обязательный облачный сервис |
| Тесты | Catch2/GoogleTest, pytest, sanitizers, fuzzing | Тесты ядра, CLI, адаптера, воспроизводимость |
| CI/доставка | CMake + Ninja + vcpkg manifest, pinned baseline/overlays, native CI runners | Windows x64 / macOS ARM64 с M0; отдельные пакеты; Linux CLI позже |

**Почему не чистый Python/bpy:** Python годится для orchestration, но высокочастотные обходы сетки и трассировка должны выполняться в native-коде. Blender не слаб «во всём»: его Cycles, OpenVDB и экспорт уже полезны. Не следует переписывать хорошие библиотеки без измеренного выигрыша. Decimate — обязательный baseline, но не единственный production backend.

**Почему не Rust/Go как основной стек:** возможно, но C++ обеспечивает наиболее прямой доступ к выбранным библиотекам геометрии и рейтрейсинга. Не добавлять ещё один язык без задачи. SDK должен работать без запуска Blender для поддерживаемых PBR-материалов; для сложных шейдеров Blender используется отдельный адаптер.

### 3.2. Выбор библиотек

| Компонент | Основной кандидат | Резерв / R&D | Задача / ограничение |
|---|---|---|---|
| Сокращение | meshoptimizer [R02] | собственный constrained QEM [R03] | UV/normal-aware simplification; проверить стабильность API выбранной версии |
| Топологический ремонт | собственный half-edge/edge incidence + robust predicates | CGAL PMP [R04] | CGAL для reference или лицензированного backend; не включать GPL в закрытый SDK без решения лицензии |
| Solid boolean | Manifold [R05] | CGAL corefinement | Только валидные solid inputs; не универсальный repair рваной сетки |
| BVH/лучи | Intel Embree CPU [R06,R24] | переносимый CPU BVH; OptiX / Metal RT после spike | Ray queries на x64 и ARM64; отдельные point-query и точные пересечения; GPU API не считать взаимозаменяемыми |
| Inside/outside | generalized/fast winding number [R07,R08] | robust occupancy/flood-fill с барьерами | На открытых мешах знак неоднозначен; использовать confidence |
| Sparse volume | OpenVDB [R09] | адаптивный octree/SDF, ManifoldPlus [R10] | Реконструкция, proxy; ограничить расход памяти и потерю тонких деталей |
| Тетраэдры | не в базовой поставке | fTetWild [R11] | Исследование тяжёлых triangle soups; не считать быстрым default surface repair |
| UV | xatlas [R12] | UVAtlas [R13], LSCM/ABF++ R&D | Charts, packing, remap индексов, контроль растяжения |
| Tangents | MikkTSpace [R14] | встроенный compatible backend | Согласовать basis при bake/export/runtime |
| Baking | собственный UV raster + Embree | Blender Cycles headless [R15] | Перенос PBR; Cycles для произвольных поддерживаемых nodes и проверки |
| Image processing | OpenImageIO или малый стек PNG/EXR [R16] | Pillow только в Python adapter | Color management, mipmaps, padding, channel packing |
| GPU textures | KTX-Software / Basis Universal [R17] | PNG/JPEG fallback | UASTC/ETC1S по типу карты и качеству; совместимость движка |
| glTF | cgltf + собственный exporter или проверенная обвязка [R18] | Blender glTF exporter | Сериализация атрибутов, материалов и метаданных |
| GPU mesh encoding | meshoptimizer + gltfpack | базовый GLB | После QA: quantization, buffer compression; не повторять reduction |
| Collision | CoACD [R19] + primitives | convex hull, triangle proxy | Только поддерживаемые solid/static классы; не перекрывать проёмы |
| Validation | Khronos glTF Validator [R20] | собственные проверки | Формат + семантические проверки; валидность GLB не равна качеству визуала |

**Лицензирование.** Планируем потенциально коммерческий SDK. meshoptimizer/xatlas/Manifold/Embree/OpenVDB — кандидаты с permissive лицензиями (проверять точный commit и transitives); CGAL имеет пакетно-зависимые GPL/LGPL и коммерческий вариант [R21]; fTetWild и исследовательские реализации проверять отдельно. Нельзя считать лицензионный вопрос решённым из-за запуска GPL-компонента отдельным процессом. Для Blender-аддона и связей с закрытым SDK получить заключение о GPL и распространении. Сформировать SBOM, notices, SPDX, список патентов/лицензий; запретить неподтверждённые зависимости в релизном CI. Quad Remesher/Simplygon не являются runtime-зависимостями.

### 3.3. Платформы и версии

**Windows и macOS — первичные платформы с первого коммита.** Нельзя реализовать Windows-версию целиком, а затем портировать монолит. Одна спецификация, один CPU Core, один CLI/API/формат данных, один Python-аддон; отдельные native binaries и тонкие системные адаптеры. Основную машину разработчик выбирает произвольно; Windows + NVIDIA RTX удобна для R&D CUDA/OptiX, но не обязательна для разработки SDK.

| Платформа | Целевая конфигурация | Обязательства |
|---|---|---|
| Windows x64 | Windows 11, MSVC x64, C++20 | Tier 1: CPU pipeline, Blender extension, CLI/SDK, пакет и тесты; GPU NVIDIA опционально |
| macOS ARM64 | Apple Silicon M1 и новее; начальный кандидат macOS 14+ (проверить в M0) | Tier 1: тот же CPU pipeline, native arm64, без Rosetta, Blender extension, CLI/SDK; Metal опционально |
| Linux x64 | Ubuntu LTS, GCC/Clang, glibc baseline по M0/серверному spike | Tier 2: после v1 CLI/worker, batch/headless; желательно ранний compile smoke, не блокер v1 |
| Windows ARM64 / macOS Intel | не входят в v1 | Будущие отдельные targets, не обещать поддержку |

Blender 4.5 LTS — минимальный тестовый baseline; конкретный Blender 5.x пользователя добавить в матрицу по результатам M0, а не обещать все 5.x. Минимум ОС, Xcode/MSVC, точные версии Blender/Python, CPU ISA и драйверов фиксируются в `docs/support-matrix.md` до M1. При несовместимости зависимости на ARM64 менять библиотеку, конфигурацию или повышать обоснованный минимум ОС; исключение macOS из v1 требует отдельного явного ADR и согласования владельцем продукта.

### 3.4. Платформенная проверка библиотек и вычислений

| Компонент | Windows x64 | macOS ARM64 | Политика |
|---|---|---|---|
| meshoptimizer, xatlas, MikkTSpace, cgltf | native CPU кандидат | native CPU кандидат | Pin и build/run тесты обеих платформ |
| Embree CPU | x86 SIMD | ARM64 Apple Silicon [R24] | Поддержка документирована; проверить выбранный release, ISA, filters/point query; не включать SYCL/GPU по умолчанию |
| OpenVDB, oneTBB, Manifold, CoACD, OpenImageIO, KTX | native CPU кандидаты | native CPU кандидаты | Проверить весь граф транзитивных зависимостей, memory и license; при блокере адаптер/замена, не отказ от ОС |
| CGAL | reference / лицензированный backend | то же | Проверка exact predicates, GMP/MPFR и лицензий; не runtime MUST без решения M0 |
| Cycles | CPU, CUDA/OptiX/HIP/oneAPI по hardware | CPU, Metal по hardware | Использовать существующий адаптер Blender [R25]; подтвердить фактическую поддержку bake/render каждого режима smoke test, CPU fallback |
| CUDA / OptiX | опционально NVIDIA | не поддерживается в нашем target | Не линковать core с обязательным CUDA runtime; [R26] |
| Metal Compute / RT | не применяется | опционально Apple GPU | Runtime feature checks; не считать поддержку любого RT алгоритма гарантированной [R27] |
| Vulkan | R&D для AMD/Intel/NVIDIA | R&D, переносимость ограничена | Не обязательная зависимость; возможности Vulkan-on-Metal ограничены, проверить актуальное состояние portability implementation [R28] |

C++20 CPU path обязателен; никакого AVX2-only глобального флага для portable release. x86 ISA dispatch согласно конкретным библиотекам; ARM NEON и SIMD по профилированию. Не использовать x86 intrinsics в общем коде без ARM реализации и scalar reference. `-ffast-math`/`/fp:fast` не применять к robust predicates, winding sign и QA gates; разрешать только локально после differential tests. Дорогие алгоритмы исследуются независимо от ОС; выбирать по качеству, memory и end-to-end времени, а не наличию CUDA. Качество не ухудшается автоматически из-за отсутствия GPU.

### 3.5. Сборка и зависимости

- Единый CMake graph: `assetopt_core`, `assetopt_backend_cpu`, `assetopt_cli`, `assetopt_worker`, `assetopt_tests`; `assetopt_backend_cuda` и `assetopt_backend_metal` отдельные optional targets. В чистом CPU build нет обязательных CUDA/Metal/Vulkan loader dependencies. CMake options `AO_ENABLE_CUDA=OFF`, `AO_ENABLE_METAL=OFF`, `AO_ENABLE_VULKAN=OFF` по умолчанию.
- CMakePresets: `win-x64-cpu-debug/release` (MSVC + Ninja), `mac-arm64-cpu-debug/release` (Apple Clang + Ninja, `CMAKE_OSX_ARCHITECTURES=arm64`, `CMAKE_OSX_DEPLOYMENT_TARGET`), отдельные `win-x64-cuda`, `mac-arm64-metal`; `linux-x64-cpu` позднее. Устанавливать SDK через явный install prefix, не через системные глобальные библиотеки.
- vcpkg manifest + `builtin-baseline` + overlays/pinned commits; `x64-windows`, `arm64-osx` как стартовые triplets, согласовать static/shared linkage и CRT в M0 [R29]. Native `host_triplet` для build tools. Не смешивать x64/arm64 библиотеки. Записать точные версии компилятора, toolchain, dependency commit, deployment target и build flags в `build-info.json` и SBOM.
- Офлайн runtime: поставлять необходимые DLL/dylib/codecs и shaders с пакетом, с соблюдением лицензий; разработческие CUDA Toolkit/Xcode/vcpkg не требуются пользователю. Не скачивать исполняемый код при обработке модели. Проверять dependency closure на чистой системе, а не только машине сборщика. Если сторонняя библиотека не компилируется нативно на обеих ОС, M0 spike решает замену/адаптер/ограничение конкретного необязательного режима.


## 4. Архитектура приложения

```mermaid
flowchart TB
    UI[Blender Python Add-on] --> SNAP[Snapshot / scene adapter]
    SNAP --> IPC[Job manifest + binary buffers]
    CLI[Standalone CLI / batch] --> IPC
    IPC --> W[Native worker process]
    W --> ORCH[Pipeline DAG / scheduler]
    ORCH --> CORE[C++ geometry SDK]
    ORCH --> MAT[Material casting / texture SDK]
    ORCH --> QA[Quality evaluator]
    MAT --> CB[Optional headless Blender / Cycles adapter]
    CORE --> BACK[Portable libraries / Meshoptimizer / OpenVDB / xatlas]
    CORE --> COMPUTE[Compute capability and backend interface]
    MAT --> COMPUTE
    QA --> COMPUTE
    COMPUTE --> CPU[CPU reference / Embree / oneTBB]
    COMPUTE --> CUDA[Optional CUDA / OptiX]
    COMPUTE --> METAL[Optional Metal]
    W --> SYS[Platform services / Windows or macOS]
    ORCH --> PKG[Exporter / staging / validation]
    PKG --> OUT[Asset package + JSON report]
    OUT --> UI
    W --> EV[JSONL progress / cancel]
    EV --> UI
```

### 4.1. Разделение ответственности

- **Addon:** bpy только в основном потоке; снимок scene/evaluated depsgraph; modal timer или polling; импорт результата; UI preferences; Undo для добавленных объектов; никакой тяжёлой геометрии в Python callbacks.
- **Worker:** изоляция падений, чтение задания, ресурсы, отмена, логирование, checkpoints. Отдельный процесс не означает обязательную сеть; локальные файлы/pipe достаточно.
- **SDK:** алгоритмы без зависимости от bpy, UI, сети или файлов проекта; immutable inputs, версионированные структуры, backend interfaces.
- **Material adapter:** для типовых PBR читает текстуры и параметры; для procedural Blender nodes готовит channels через headless Blender. Native SDK не пытается интерпретировать произвольный Python/OSL.
- **QA:** независимая от simplifier проверка. Сохраняет изображения, маски и метрики; может запустить следующий кандидат через scheduler.
- **Exporter:** только валидированные варианты; выполняет quantization/компрессию и повторную проверку после decode.

### 4.2. Структура репозитория

```text
asset-optimizer/
  CMakeLists.txt
  CMakePresets.json
  vcpkg.json                  # manifest + pinned builtin-baseline
  vcpkg-configuration.json
  deps.lock                   # собственный build/dependency manifest при необходимости
  cmake/ toolchains/ ports/
  .github/workflows/          # native Windows x64 + macOS ARM64 CI
  LICENSE / THIRD_PARTY_NOTICES / sbom/
  sdk/
    include/ao/api.h          # C ABI
    include/ao/cpp.hpp        # RAII wrappers
    src/
      scene/                  # SceneAsset, transforms, buffers
      geometry/               # predicates, adjacency, components, BVH
      repair/                 # weld, orient, holes, intersections
      visibility/             # cameras, raster, ray, confidence
      reconstruction/         # SDF, topology, patches, surface extraction
      simplification/         # attribute-aware, constraints, LOD
      uv/                     # chart + pack + metrics
      materials/              # PBR IR, sample, casting, tangents
      textures/               # image IO, dilation, mip, KTX2
      collision/              # hulls, CoACD, triangle proxy
      hlod/ impostor/
      quality/                # metrics and independent reference render
      io/                     # glTF, internal binary, manifest
      pipeline/               # DAG, policy, cache, retry
      compute/                # backend contracts, planner, device capability registry
      backends/
        cpu/                  # Embree, portable reference kernels
        cuda/                 # optional CUDA C++ / OptiX
        metal/                # optional ObjC++ bridge / .metal shaders
        vulkan/               # experimental; off by default
      platform/
        common/               # interfaces, filesystem, resource accounting
        windows/              # process/job object, DLL policy, memory
        macos/                # process groups, dylib/signing, unified memory
        linux/                # future server adapter
  worker/                     # runner, limits, JSONL, cancel
  cli/                        # optimize, inspect, validate, batch
  blender_addon/
    blender_manifest.toml
    __init__.py
    operators.py panels.py preferences.py
    snapshot.py process.py import_result.py
    material_bridge.py
    binaries/                 # platform-specific worker packages
  blender_headless/           # isolated scripts, Cycles fallback
  schemas/                    # job/result/report/event JSON Schema
  presets/
  tests/ unit/ integration/ regression/ fuzz/ fixtures/
  benchmarks/                 # corpus manifest, runners, baseline results
  docs/                       # API, ADRs, algorithm notes, manuals
  tools/                      # dependency audit, packaging, viewer
  packaging/
    windows-x64/              # .zip / SDK distribution
    macos-arm64/              # .zip / signed native SDK distribution
  docs/support-matrix.md      # tested OS, Blender, CPU/GPU capabilities
```

Не использовать JSON для миллионов вершин: JSON — только metadata; геометрия/изображения — бинарные буферы или файлы.

### 4.3. Compute backend contract и выбор устройства (MUST)

Интерфейсы по операциям, а не один гигантский GPU API: `IRayQuery`, `IVisibilityRaster`, `IClosestPointQuery`, `IVolumeCompute`, `IMaterialCaster`, `IImageCompute`. Робастная топология, QEM, UV и коллизии остаются CPU-алгоритмами, пока нет доказанного выигрыша альтернативы. Схематичный контракт (проект, не готовый header):

```cpp
struct ComputeCaps {
    BackendKind kind; // cpu, cuda, metal, cycles_cpu, cycles_gpu, ...
    DeviceId device;
    FeatureMask features; // ray queries, alpha filters, fp64, etc.
    MemoryModel memory_model; // discrete, unified, host
    uint64_t allocatable_bytes; // estimate, not a guarantee
    VersionInfo versions;
};
struct StageRequirements {
    FeatureMask required;
    uint64_t estimated_peak_bytes;
    QualityContract quality;
};
// Each operation has its own versioned request/result DTO.
// Scheduler selects an implementation only if all requirements pass.
```

- `probe` возвращает возможности CPU и установленных GPU, версии драйвера/runtime, лимиты памяти, self-test status. Проверка capability per operation: наличие GPU или RT не означает поддержку alpha filtering, closest-point, нужной точности либо формата texture sampling. Metal: проверять API availability, GPU family и `supportsRaytracing`, при необходимости GPU acceleration structures [R27]. CUDA/OptiX: проверять устройство, драйвер, SDK-compatible runtime и минимальную compute capability выбранного release. Backend не принимает объекты bpy/OS-specific handles из core.
- `auto`: фильтровать по доступности, feature set, прошедшему self-test, режиму качества, памяти и измеренным оценкам стоимости (upload/build/compute/download). Без достоверного профиля предпочитать CPU; только профилированные ускорители включаются в production auto. `cpu` принудительно выбирает CPU; `cuda`/`metal` запрашивают предпочтительный backend для поддерживаемых им этапов, а не требуют GPU для всех операций. При несовместимости явно сообщить причину, fallback либо typed failure согласно настройке.
- Алгоритм: проверка → резервирование памяти → выполнение в изолированном worker → проверка outputs → commit stage checkpoint. При OOM/device lost/timeout/driver failure/непройденном QA освободить GPU ресурсы или перезапустить worker, восстановить последний валидный checkpoint, выполнить этап на CPU с тем же quality contract; не переиспользовать частично записанные GPU результаты. Если CPU тоже не укладывается, применить tiling/retry в пределах limits либо `partial`/`failed` с причиной. Никакого бесконечного переключения.
- Shared semantics: world/frame, precision policy, ray t-min/t-max, alpha cutoff, hit tie-break, barycentrics, triangle ID, miss codes, self-hit tolerance, material sampling и color space должны иметь один контракт и общие golden tests. GPU ускоряет вычисление, но не заменяет независимые quality gates. При неоднозначном результате геометрической классификации GPU использовать conservative policy или CPU robust predicates.
- GPU вызовы и загрузка плагинов из доверенного package manifest. CUDA и Metal в отдельных targets/process boundary; не связывать core с одним вендором. Для нестабильных драйверов допускается stage-specific child process с checkpoint/restart. Формат бинарных буферов и ownership одинаковы, без сериализации указателей.

### 4.4. Platform services и IPC

Общий интерфейс `IPlatformServices`: spawn/terminate child tree, memory/CPU telemetry, monotonic clock, Unicode paths, atomic commit, secure temp dir, verified binary location. Windows: `CreateProcessW` или Python subprocess с массивом аргументов, Job Objects для ограничения дерева процессов, безопасный DLL search path, packaged runtime. macOS: native Mach-O ARM64, process groups, сигнал отмены + контролируемое завершение, `@loader_path`/`@rpath`, Developer ID distribution. Никаких shell-команд с подставленным пользовательским путём; UTF-8 на границе API, системное преобразование путей, проверка symlink/reparse traversal, Unicode и пробелов. Пути пакета — относительные POSIX-style UTF-8, без зависимости от регистра файлов на ОС. Atomic staging на том же volume, платформенный replace/rename, fsync/FlushFileBuffers по необходимости; гарантию после power loss проверять отдельно. Не требовать admin/root. Linux adapter позже.


## 5. Внутренняя модель данных и инварианты

### 5.1. Представление сцены

```cpp
// Концептуально; не готовый заголовок.
struct SceneAsset {
    AssetId id;
    std::vector<Mesh> meshes;
    std::vector<Instance> instances;
    std::vector<Material> materials;
    std::vector<ImageRef> images;
    CoordinateFrame frame;
    SemanticHints hints;
};
struct Mesh {
    Buffer<Vec3d> positions;       // топологические вершины
    Buffer<uint32_t> cornerVertex;// 3 corner indices per triangle
    Buffer<Vec2f> cornerUV0;       // per-corner, швы не теряются при weld
    Buffer<Vec3f> cornerNormal;
    Buffer<Vec4f> cornerTangent;   // xyz + handedness when available
    Buffer<Vec4f> cornerColor;
    Buffer<uint32_t> faceMaterial;
    Buffer<uint64_t> faceSourceId;
    Buffer<uint32_t> facePartId;
    Buffer<uint32_t> edgeFlags;    // boundary, hard, seam, protected
};
```

Все опциональные атрибуты имеют явное состояние отсутствия; не подменять неизвестную roughness нулём. Геометрические позиции и corner attributes раздельны. GPU-вершина создаётся только на этапе render mesh путем dedup полного tuple: position, normal, tangent, UV, color и прочих атрибутов. Такое разделение предотвращает повторение проблемы GLB → каждый треугольник отдельно и не разрушает UV-швы при топологическом weld.

Для triangle soup сначала использовать edge-incidence/CSR, не требовать manifold half-edge. После ремонта строить half-edge на подходящих компонентах. Хранить связи с исходным triangle/part/material, confidence и barycentric mapping, а не исходные имена как единственный идентификатор. Новая вершина/грань может ссылаться на несколько источников; mapping обязателен для baking, QA и отладки.

### 5.2. Координаты и точность

- Снимок хранит исходный world transform и pivot; локальное пространство объекта либо общего asset frame фиксируется один раз. `unit_scale_m`, `up_axis`, `handedness`, `asset_to_world` входят в manifest.
- Для численных алгоритмов нормализовать координаты: `x_n = (x - center) / D`, где `D` — диагональ AABB обрабатываемого ассета. `D > 0`. Преобразования обратимы. Все пороги записывать в нормализованных единицах и метрах (если scale известен).
- Float64 для predicates/ремонта и ошибок; float32 для GPU буферов, где допустимо. Адаптивные точные предикаты для близких к вырожденным пересечений. Float64 сам по себе не гарантирует робастность.
- Нормали трансформировать inverse-transpose; отрицательный determinant требует корректировки winding и tangent handedness. Для nonuniform scale учитывать реальные расстояния.
- Единый pivot и размер для всех LOD. Не центрировать каждый LOD отдельно. glTF Y-up и Blender Z-up конвертировать ровно один раз в адаптере.
- Инварианты: конечные координаты, индексы в границах, три угла на грань, валидные ID материалов, корректные размеры массивов, нет непредусмотренных нулевых граней. Открытая поверхность может быть валидным результатом.

### 5.3. Источники и кэш

`source_original` — неизменяемый snapshot визуального источника; `source_repaired` — рабочая поверхность. Для каждого кандидата сохранять `mapping_source_id`, настройки, hash, parent artifact и измеренные ошибки. В повреждённых местах source_original может быть неверен, поэтому нужен `repair_mask` с уверенностью, сравнение с обоими источниками и отчёт о предположениях.

Ключ кэша: SHA-256 canonical buffers + texture content hashes + transforms + resolved config + algorithm/backend/version + schema version + seed. Кэш локальный, bounded LRU, атомарный; не использовать изменяемый путь файла в качестве идентичности.

## 6. Конвейер (DAG) и выбор стратегии

```mermaid
flowchart TD
  P00[Snapshot] --> P01[Normalize / decode]
  P01 --> P02[Analyze / classify]
  P02 --> P03[Conservative repair]
  P03 --> G{Defects remain?}
  G -->|No| P05[Visibility and constraints]
  G -->|Local| P04[Local reconstruction]
  G -->|Severe solid| P04
  G -->|Ambiguous| P05
  P04 --> P05
  P05 --> P06[Generate reduction / proxy candidates]
  P06 --> P07[Geometry QC]
  P07 -->|Pass| P08[UV / material plan]
  P08 --> P09[Cast channels / bake]
  P09 --> P10[Textures / atlas / GPU data]
  P10 --> P11[Visual QC / budget]
  P07 -->|Retry bounded| P06
  P11 -->|Retry bounded| P06
  P11 -->|Pass or degraded| P12[Select LOD set]
  P12 --> P13[Collision / optional HLOD / impostor]
  P13 --> P14[Export / decode validation]
  P14 --> P15[Commit / import / report]
```

P05 может вычисляться повторно для новой топологии; P08–P11 могут повторяться без повторного геометрического ремонта. HLOD и impostors — отдельные jobs, переиспользующие P06–P14 для кластера. Коллизия строится по repaired reference, а не по самому дальнему LOD. Приоритет: invariant validity → fidelity → соблюдение hard budgets → минимизация стоимости. Если fidelity и бюджет конфликтуют, вернуть лучший валидный кандидат с флагом `budget_unmet`, а не ухудшать его молча.

### 6.1. Дерево решений

| Наблюдение | Автоматическое решение |
|---|---|
| Чистая сетка, валидные UV | Не пересоздавать; attribute-aware reduction, reuse textures |
| Дубликаты/разрыв индексов после GLB | Weld по позиции с проверкой частей и швов; per-corner данные сохраняются |
| Локальные дырки, folded triangles | Локальный ремонт / patch; проекция на reference; если нельзя — protected area |
| Сильная самопересечённость у уверенно solid prop | SDF/occupancy reconstruction candidate + bake + QA |
| Тонкая ткань, лист, плоскость | Surface-only, защитить границы; не замыкать автоматически |
| Здание с внутренним пространством | Сохранить проёмы, проверять камеры внутри; ограничить volumetric closure |
| Повторяющиеся модули | Сохранить instance metadata; dedup; HLOD только для статической группы |
| Неизвестная семантика/низкая confidence | Консервативный вариант, fallback; выдать предупреждение |
| Материалы несовместимы / transparent | Раздельные группы; no merge with opaque; альфа-aware visibility |

Heuristic classifier использует геометрию и материал, а не обещает распознать назначение предмета. Пользовательские hints сильнее автоматических. ML — только опциональное улучшение, не критическая зависимость.

## 7. Спецификация этапов обработки

Каждый stage реализует `analyze / execute / validate`, имеет typed input/output, cancellation token, лимит памяти, progress и diagnostic codes. Ниже приведены обязательные алгоритмы и условия остановки. Начальные численные параметры — гипотезы для калибровки; не абсолютные правила моделирования.

### P00 — Snapshot, transaction, preflight

**Input:** выделенные Mesh-объекты Blender или GLB/glTF в CLI.  
**Output:** original scene bundle, manifest, unique job ID, source hash.

- Проверить, что выбран хотя бы один поддерживаемый объект. Skinning/animation/morph не удалять молча: отклонить или требовать явно выбранный static evaluated snapshot. Снимать evaluated geometry с модификаторами, инстансами и фактическими трансформациями; зафиксировать исходные mesh data IDs.
- Сохранить `.blend`-копию (при запуске из Blender) либо копию исходного файла со всеми зависимостями. Захватывать unsaved state, не изменять рабочий `.blend`. Сохранить packed/external textures, материал, UV sets, vertex colors, object IDs, трансформации и semantic hints. Missing texture → диагностировать, не придумывать картинку без явной политики.
- Убедиться в доступности диска, памяти, worker, поддерживаемых codecs. Проверить native OS/arch, ABI/schema handshake, backend capabilities, доступную память и лимиты, совместимость Blender; выполнить CPU fallback при отсутствии GPU. Планировать ресурсы до запуска с учётом unified/discrete memory; если превышены, выбрать tiling/out-of-core или завершить с понятной причиной.
- Входной файл не удалять. Выход создаётся в job-specific staging; оригинал никогда не участвует в commit как перезаписываемый файл.

**Gate:** snapshot read-back и hash, размеры и количество элементов согласуются с источником. Для сложных материалов возможен headless snapshot непосредственно из `.blend`.

### P01 — Decode, canonicalize, normalize

- glTF читать через cgltf: проверка chunk/accessor bounds, sparse/interleaved accessors, normalized integer, data URI, texture sampler, texture transform, primitive modes. Треугольники из strip/fan конвертировать с корректным winding; точки/линии отдельно unsupported. Декодировать только поддерживаемые extensions, неизвестные required extensions → fail.
- Blender quads/n-gons: triangulate evaluated geometry стабильным методом, сохранить corner data. Нельзя произвольно менять диагонали после normal bake. Не запекать весь мир в одно координатное пространство без учёта instance/pivot.
- Перенести материал в PBR IR: baseColorFactor/Texture, metallic, roughness, normalScale, occlusionStrength, emissiveFactor/Texture, alphaMode/cutoff, doubleSided, UV set/transform, texture sampler, vertex color. Не умножать один factor дважды. Расширенные lobes (transmission, clearcoat и т.д.) сохранять или явно помечать unsupported, не смешивать с opaque.
- Найти идентичные buffers/images по хешу; хранить instances, не размножать все вершины в памяти без необходимости. Разные материалы на общих mesh учитывать per instance.
- Создать asset frame и normalized working positions, bbox, diagonal. Если координаты NaN/Inf — карантин повреждённых faces с отчётом; полностью пустая модель → fail.

**Gate:** корректные indices, dtype, orientation transforms, mapping IDs; test roundtrip без оптимизации не меняет геометрию/материалы сверх численного допуска.

### P02 — Analyze / classify

**Цель:** измерить проблемы, разделить дефекты и художественные детали. Построить `AnalysisReport` и карту риска на faces/edges/components.

| Группа метрик | Детали |
|---|---|
| Complexity | render vertices и geometric vertices, tris, primitives, instances, material slots, draw-call estimate, площадь, bbox |
| Topology | connected components, boundary loops/chains, edge incidence >2, non-manifold vertices/bow ties, Euler characteristic для корректных компонент, orientation consistency |
| Geometry | нулевые и близкие к нулю площади, edge lengths, aspect ratios, needle triangles, duplicates, BVH broad-phase + robust narrow-phase пересечения, min thickness |
| Appearance | UV absent/degenerate/overlap (отличать намеренный tiling), texel density, UV distortion, material classes, missing images, alpha coverage |
| Spatial | signed/unsigned confidence, enclosed shells, near-contact parts, distance fields, component size and visibility |
| Semantic | solid confidence, thin-sheet score, interior/portal hints, protected parts, repetitive patterns, deformable flag |

**Методы:** spatial hash/KD-tree, union-find, adjacency CSR, BVH overlap, robust orient2d/orient3d predicates. Для self-intersection исключать общие допустимые вершины/рёбра, но проверять coplanar overlap за пределами общего ребра. Ограничивать O(n²) worst case, возвращать `analysis_truncated` с conservative policy при превышении лимита.

**Thickness:** двунаправленные нормальные raycasts + nearest non-adjacent triangle; это оценка, не точная толщина у открытой поверхности. Порог тонкости зависит от feature size и запланированного voxel pitch. Для ткани важны alpha, двойная поверхность и протяжённые boundary loops. Semantic hints могут быть заданы в Blender custom properties или JSON.

**Gate:** метрики конечны, повторяемы при одинаковых inputs; risky areas маркированы; никакого удаления на этапе анализа.

### P03 — Conservative mesh repair

Порядок операций важен. После каждой топологической модификации пересчитать incidence и необходимые локальные BVH данные.

1. Удалить невалидные индексы/неиспользуемые рёбра/точки из рабочей копии, сохранить отчёт о потерях.
2. Найти точные дубликаты faces с учётом winding, material и corner attributes; удалять только эквивалентные дубликаты. Противоположно направленные faces могут быть намеренной двухсторонней тканью — не удалять автоматически.
3. Weld совместимых позиций. Начальный `eps_weld = 1e-6 * D`, upper bound `min(1e-4*D, 0.05*local_feature_size)`; допускается 0 для точных совпадений. Проверять не только парное расстояние, но и итоговый диаметр группы (не склеивать длинную цепочку). Не weld через protected PartID без явного разрешения. UV/normal corner discontinuities сохраняются. Для GLB без PartID использовать conservative topology/appearance clues, не гарантировать восстановление исходных кирпичей.
4. Удалить вырожденные треугольники (повтор индекса или площадь ниже scale-aware threshold). Тонкий валидный треугольник не обязательно дефект; needle triangles сначала анализировать.
5. Orient face adjacency через BFS; конфликтные участки маркировать. Для валидной замкнутой компоненты использовать знак signed volume с учётом вложенных полостей. Не делать blanket `Recalculate Outside` для открытых sheets и намеренных внутренних поверхностей.
6. Non-manifold: разделить bow-tie vertices и неоднозначные fans только с сохранением атрибутов; edge incidence >2 разбить или локально реконструировать при уверенной классификации. Не обещать автоматическое восстановление первоначальной топологии.
7. Boundary stitching: искать подходящие противоположные edges по длине, углам, proximity, normals/material; применять только при геометрической и семантической согласованности.
8. Hole fill: только уверенно случайные небольшие отверстия. Начальные ограничения: диаметр <0.005D и площадь проекции <0.1% площади компоненты (оба ограничения, плюс near-planarity и отсутствие portal/thin flags). Использовать constrained triangulation с локальным curvature-aware refinement. Заполнять отверстие — не то же самое, что восстанавливать потерянную деталь. Новая область отмечается `inferred`.
9. Локальное сглаживание по маске дефекта: tangent-plane Laplacian/HC/Taubin или bilateral normal filtering, с constraints на границах/crease, ограничением displacement и проекцией на доверенный reference. Не сглаживать весь ассет автоматически. Taubin уменьшает shrinkage, но не устраняет произвольные self-intersections.

**Тест:** две соприкасающиеся плитки с одним material ID не должны склеиваться при известных отдельных PartID; разрезанный по UV куб должен стать связным геометрически, сохраняя UV seams. Операции reversible на уровне stage artifacts, отчёт содержит affected IDs.

### P04 — Local / global reconstruction (ветвление, не обязательная операция)

**Принцип:** качественная, но неровная AI-модель не должна всегда проходить через destructive voxel remesh. Сначала локальный ремонт; global reconstruction — кандидат, а не безусловная замена.

#### P04a. Локальные патчи

- Найти кластеры пересекающихся, перевёрнутых, non-manifold faces; расширить маску на 1–3 rings, защитить стабильный контур.
- Для однозначных пересечений: robust triangle-triangle split / corefinement, затем классификация patches. Autorefinement разбивает грани в точках пересечения, но само по себе не решает, какие поверхности должны остаться. Использовать CGAL как reference при разрешённой лицензии [R04].
- Если дефект — fold, попробовать локальное reposition/retriangulate с ограничением на максимальное смещение, surface fitting (MLS/локальная quadric), edge-length regularization, reprojection. Проверить, что локальное исправление не создаёт новых пересечений.
- При неудаче: localized SDF/occupancy patch, извлечение поверхности, stitching к зафиксированной границе; если шов не получается без дефекта, не принимать patch. Сохранить альтернативу с исходной поверхностью, отметить defect_unresolved.

#### P04b. Global solid reconstruction

Для уверенно объёмных статических props и неприменимости локального ремонта.

1. Построить unsigned distance `u(x)=min_{t in triangles} dist(x,t)` через nearest triangle BVH. Для ориентированных поверхностей оценить generalized winding `w(x)=Σ Ω_t(x)/(4π)`. Для хорошо ориентированного замкнутого тела w близок к 1 внутри и 0 снаружи; на грязном меше неопределённость, не универсальное правило. Использовать fast winding hierarchy и confidence возле разрывов [R07,R08].
2. Создать signed/occupancy field только там, где inside/outside достаточно надёжен; для ambiguous открытых зон использовать unsigned representation, conservative flood-fill с barriers или отложить reconstruction. Не применять signed flood-fill к открытой оболочке как гарантию правильного interior.
3. Sparse adaptive narrow-band grid (OpenVDB) с pitch `h` по допустимой error и protected thickness: старт `D/256`–`D/512` для proxy, мелкие важные элементы требуют finer local grid. Желательно `h <= t_min/3` для защищённой толщины; если ресурсный лимит не позволяет, отдельная компонента или другой метод. Реальный threshold калибровать. Sparse grid не исключает memory explosion, ограничить active voxels/levels.
4. Малое morphological closing/opening разрешено только для дефектов с подтверждённой маской; не заделывать топку, двери, окна, полости, намеренные швы. Сохранить occupancy samples в защищённых проходах.
5. Извлечь iso-surface: OpenVDB VolumeToMesh baseline; альтернативы — adaptive dual contouring / manifold variant для sharp features, constrained QEF с robust topology checks. Обычный marching cubes/dual contouring не гарантирует желаемую топологию; проверять output.
6. Project/snap доверенные участки к reference с bound на displacement и проверкой углов/part association; feature-aware smoothing только при необходимости.
7. Перенести mapping, назначить confidence, проверить manifold/orientation, отверстия, topology, thickness, volume и silhouette. Не требовать равенство объёма для открытого источника. Порог geometry QC применяется к неповреждённым зонам; inferred zones имеют отдельный бюджет и отчёт.
8. При провале — меньший pitch, локальный patch, separate reconstruction per component либо сохранение repaired surface; не перезапускать бесконечно.

**Исследовательские альтернативы:** ManifoldPlus (watertight reconstruction from triangle soup) [R10]; fTetWild (робастная тетраэдрализация, дорогостоящий по сравнению с surface pipeline кандидат) [R11]; собственная robust adaptive occupancy. Выбор после сравнения fidelity, RAM, времени и лицензии. Screened Poisson полезен для ориентированных point samples, но может закрывать намеренные отверстия; не применять к любому AI mesh по умолчанию.

#### P04c. Thin surfaces и здания

Для ткани, листвы, листов: boundary-constrained surface repair, сохранение двухстороннего материала и thickness если она присутствует. При необходимости локальная triangulation и feature-aware simplification. Для зданий — обработка логических частей/комнат, сохранение внутреннего пространства; отдельная внешняя proxy допустима только на дистанции, где интерьер не виден и не требуется. Не заменять cloth закрытым solid только ради watertight.

**Gate:** нет новых unintended intersections; topology соответствует профилю; геометрические метрики проходят раздел 9; открытые/неразрешённые зоны явно указаны. Сохранить до и после, repair_mask и mapping.

### P05 — Visibility analysis, hidden geometry removal, constraints

**Зачем:** у модульной печи тысячи граней внутри кладки; обычное объединение объектов их не удаляет. Удаление допустимо только при сохранении наблюдаемого внешнего вида для целевого использования.

- Сформировать камеры на sphere/Fibonacci distribution вокруг AABB (старт 48–96 направлений + шесть ортографических осей; верх/низ включать по профилю). Дополнить perspective closeups, направления из проёмов и внутренние камеры/hints. Camera envelope хранить в отчёте. Не считать невидимость снаружи доказательством невидимости изнутри.
- Быстрый проход: offscreen ID/depth raster (CPU reference, GPU optional) с face IDs, double-sided semantics, достаточным разрешением, supersampling/несколькими субпиксельными сдвигами. Alpha MASK учитывать по texture UV и cutoff. BLEND не считать полностью непрозрачным occluder; при неоднозначности сохранять faces.
- Для плохо покрытых faces — stratified barycentric samples, bidirectional visibility rays (Embree). Ray origin offset зависит от масштаба и локальной толщины; исключать self-hit, проверять near-coplanar контакты. BVH occlusion queries с фильтрацией прозрачности. Пересечения лучей дают наблюдение, а не доказательство невидимости.
- `v_i` — weighted visible coverage по камерам/пробам, `c_i` — уверенность по покрытию/толщине/закрытости/alpha. Вес важности учитывать площадь, silhouette, feature/part constraints. Редко видимые faces можно упростить сильнее; low confidence faces не удалять.
- Hard-delete разрешать только в static mode при высокой уверенности (старт `c_i>=0.99`, параметр heuristic, не статистическая гарантия), подтверждённом enclosed region / occlusion, отсутствии protected semantic/alpha/boundary flags и прохождении повторного render QC. Для movable, destructible, interior-unknown — no deletion, только weights. Для solid reference держать отдельную закрытую копию до culling, иначе дальнейшие SDF/коллизии могут сломаться.
- Смешанные видимые/скрытые треугольники не удалять целиком; optional split по фактическому visibility boundary — отдельный R&D этап.
- Удалять полностью скрытые компоненты прежде частичного culling только при тех же условиях; сохранять original part ID в отчёте. Никакого удаления внутренних граней из исходного `.blend`.

**Gate:** render comparison с новых (holdout) камер, а не только тех, по которым рассчитана видимость; отсутствие новых видимых дыр. При провале восстановить удалённые faces/отключить hard-delete.

### P06 — LOD geometry candidates

Стратегия A: атрибутно-зависимое упрощение из одной очищенной reference поверхности для всех ближних LOD. Стратегия B: новая proxy геометрия для дальних уровней. Не каскадировать LOD3 из повреждённого LOD2 как default; независимые кандидаты от reference упрощают контроль накопления ошибок. Progressive LOD допустим позже при доказанном преимуществе.

#### A. Reduction

- База: Quadric Error Metrics (Garland & Heckbert) [R03]; для плоскости p=(a,b,c,d) с нормализованной нормалью Q=p p^T, стоимость схлопывания v^T(Q1+Q2)v. Edge collapse priority queue с обновлением соседних costs. В extended cost учитывать position/normal/UV/color и importance.
- Использовать `meshopt_simplifyWithAttributes` и поддерживаемые flags выбранной версии meshoptimizer [R02]. Формировать GPU-like tuples для attribute-aware algorithm, а топологический weld держать отдельно. `target_index_count` кратно 3, `target_error` и режим абсолютной/относительной ошибки переводить по API и отдельно калибровать. Returned error не считать точным Hausdorff.
- Защитить UV seams с высоким риском, границы материалов, sharp creases, открытые границы, thin/portal constraints, feature landmarks. При множестве seams benchmark permissive mode + selective locking; разрешать изменения только если backend поддерживает и QA подтверждает. `simplifyWithUpdate`/experimental modes не считать обязательным production API: feature detection и pin версии.
- Не использовать `simplifySloppy` для ближних LOD; возможно для дальнего кандидата с texture rebake, но не default. Если simplifier останавливается раньше бюджета из-за seams, это корректное поведение; переключиться на proxy/новые UV либо увеличить бюджет.
- Для собственной constrained QEM реализации: отвергать collapse с inverted normals, illegal link condition, protected boundary crossing, excessive aspect ratio, self-intersection local BVH; weights normalized, журнал отказов. Не переписывать библиотеку до доказанной необходимости.
- Per-component budgets распределять не только по числу faces, но по projected area, visibility, silhouette, material seam density, importance. Минимальный бюджет для важных мелких компонентов. При большом количестве одинаковых кирпичей лучше proxy/aggregation, чем оставить один треугольник от каждого.

#### B. Proxy/remeshing

- Для дальнего LOD выбрать surface wrapping / adaptive SDF / volumetric remesh с protected openings. Допускается устранение внутренних стыков, сглаживание мелких швов и объединение static components. Использовать solid reference до visibility hard-delete; не пытаться построить SDF из порезанной shell без проверки.
- Создать оболочку по P04b, затем QEM reduction до screen-space error. Preserve material separation where needed, mandatory unique atlas + rebake, проверка проёмов и silhouette. Для thin surfaces — упрощённая surface proxy, не solid union.
- Если manifold input и static overlapping solids, разрешён Manifold Boolean union как альтернативный кандидат. Boolean не гарантирует уменьшение tris; после него reduction и bake.

### P07 — Geometry QC (до дорогого baking)

Отфильтровать invalid topology, NaN, bad indices, excessive displacement, unintended self-intersections, silhouette/portal/thickness failure. Сравнивать с оригиналом и repaired reference с маской повреждений. Если кандидат не прошёл, повторить simplification с меньшей агрессивностью/другим backend. Не тратить полный 4K bake на заведомо плохой mesh.

### P08–P10 — UV, casting, texture / GPU optimization

См. полный контракт раздела 8. Не перепекать материалы, если reduction сохраняет UV и внешний вид проходит QA. Не делать новый UV без соответствующего bake. Порядок для новой поверхности: final topology → normals/smoothing → UV → tangent basis → mapping → PBR cast → dilation/mips/compression → validation. Если export triangulation/normal basis меняется, bake считается недействительным.

### P11 — Visual QA и candidate selection

См. раздел 9. Проверять внешность, память, число primitives и размер пакета. Quality profile допускает более высокий triangle count, если это нужно для результата. При плохом bake сначала корректировать correspondence/cage/UV, а не автоматически увеличивать полигоны.

### P12 — Resolve LOD set

- LOD0 обязателен: оптимизированный максимально близкий вариант или original-compatible fallback. Если ни один вариант невалиден — fail.
- LOD1–LOD3: каждый прошёл свои пороги, tri counts не растут; желательно строго меньше, но если допустимое упрощение невозможно, пропустить redundant level с причиной или manifest alias, без копирования одинаковых файлов. Quality first не означает обязательные четыре distinct meshes для простого куба.
- Зафиксировать max deviations, экранные пороги, hysteresis, текстурные ссылки и estimated resident memory. Пересчитать ошибки после GPU quantization.
- Принять набор только если asset bounds/pivot соответствуют; переключение LOD в одинаковой позе не вызывает скачок позиции. В UI выбрать LOD0 по умолчанию.

### P13 — Collision / HLOD / impostor

См. раздел 10. Для базового SDK обязательна простая коллизия для подходящих статических props; HLOD/impostor — отдельные optional stages. Не помечать отсутствующий collider как готовый.

### P14 — Export / decode validation

- Записать canonical, совместимый GLB без необязательных required extensions; дополнительный compressed profile только при наличии runtime support. Base Color/normal/ORM в корректных slots; glTF texture color space семантически определён [R22].
- GPU pack: split vertices по attributes, deduplicate full tuple, reorder vertex cache / vertex fetch; optional overdraw reorder измерять на целевой GPU. Quantization error включить в итоговую геометрию. Index type uint16/uint32 по диапазону; не отрезать indices.
- `gltfpack` или meshoptimizer encoder использовать в режиме без повторного simplification/автоматического merge, если это не прошло QA; конкретные flags фиксировать в adapter tests.
- Khronos glTF Validator: zero errors; warnings классифицировать. Декодировать output обратно, проверить counts, bbox, materials, UV, tangents, images, extensions, визуальное соответствие. Validator не заменяет QA.
- Сжатие (KTX2, meshopt) включать согласно target capabilities. KTX2 и meshopt extensions не универсально поддерживаются всеми Blender/engine версиями. Не выдавать compressed-only файл без совместимого fallback профиля, если неизвестен движок.

### P15 — Commit, report, Blender import

- Validate all files and hashes; publish через atomic rename внутри одного volume, либо атомарный manifest pointer после завершения записи на целевом volume. Существующий asset version не заменять без политики overwrite. Cancelled/failed job сохраняет logs и optional diagnostics, но не публикует incomplete package как success.
- `report.json` содержит фактические метрики, не только пожелания, unresolved defects, thresholds, candidate attempts, rejected reasons, asset support classification, versions, timings, peak RAM/VRAM, checksums. `partial` при отсутствующих запланированных LOD/картах/коллизии либо несоблюдённом hard budget.
- Blender импортирует только завершённый package. Проверить статус worker и schema, не исполнять произвольный скрипт из результата. Создать отдельную collection и показать warning summary.

---
## 8. Материалы, UV, baking и текстуры: отдельный production pipeline

### 8.1. Три режима переноса внешнего вида

| Режим | Когда выбирать | Результат |
|---|---|---|
| `reuse` | валидные исходные UV и достаточное сходство после reduction | общие оригинальные текстуры, сохранённые material slots и UV |
| `repack` | исходные карты пригодны, нужно объединить совместимые материалы | новый atlas UV, перенос через исходные UV, при необходимости пересчёт normal map |
| `reproject` | новая геометрия, плохие UV, proxy, реконструкция | уникальные UV и новый PBR atlas; ray projection / material casting |

Выбирать режим независимо для каждого LOD или группы LOD. При одинаковых UV и совместимых tangent bases текстуры могут быть общими. Новые карты на каждом LOD увеличивают память и время загрузки; выбирать на основании resident/streaming budget. Не разрушать tileable текстуры кирпичей ради уникального 4K атласа каждого дома, если instancing/reuse выгоднее.

### 8.2. Материальная модель и группировка

PBR IR должен поддерживать glTF metallic-roughness, normal scale, vertex colors, texture transforms, alpha modes, double-sided, emissive, UV set и sampler. Для Blender nodes:

- Прямой перевод поддерживаемых Principled BSDF сетей в PBR IR, включая факторы и image textures.
- Для сложных, но переносимых процедурных материалов — отдельный headless Cycles job, выпекающий необходимые свойства на source UV или сразу в target atlas. Не использовать lit beauty render как Base Color; baking property выполняется без освещения через соответствующий pass или emission override, с сохранением исходных настроек.
- Если материал зависит от камеры/времени/объёмных эффектов или не представим PBR, сохранить отдельный материал, отметить unsupported либо использовать явно выбранное приближение. Не подменять произвольные шейдеры молча.

Группировать только совместимые render states (opaque, alpha mask, blend, double-sided, material lobes). Alpha и opaque нельзя безусловно склеивать в один материал. Светящиеся части могут быть в общем opaque PBR atlas при корректной emissive map; стекло/transmission — отдельная группа. Цель 1–3 материала — предпочтение для простого prop, не жёсткий лимит для всей сцены.

### 8.3. UV generation и упаковка

1. Определить итоговую topology, smoothing normals и sharp seams. Для `reuse` проверить наличие UV и отсутствие unintended UV degeneracy; намеренные overlaps/repeat допустимы.
2. Для `repack/reproject` создать неперекрывающиеся charts через xatlas [R12]. Альтернативный unwrap — UVAtlas/собственный chart segmentation + LSCM/ABF++ после сравнения. Передать normals/material boundaries/feature flags; xatlas возвращает remap vertices/indices, не просто новый массив UV.
3. Назначить texel density в пикселях на метр (если масштаб известен), учитывая экранный размер, важность, площадь и texture memory budget. Приближённая площадь атласа: `A_px = sum(area_i * density_i^2) / packing_efficiency`; сторону округлять вверх в поддерживаемую степень двойки и ограничивать профилем. Для неизвестного масштаба использовать texels per normalized unit. Не допускать произвольного upscale исходной карты как «повышения качества».
4. Стартовые разрешения: 512–2048 для мелкого/среднего prop, 2048–4096 для hero/large asset; выбирать вычислением и QA, а не названием модели. При atlas overflow — ещё atlas/material group или изменение density под budget.
5. Packing: padding с учётом минимального mip, bilinear/anisotropic filtering, compression block alignment. Стартовый gutter 8–16 px на 2K, но необходимая величина рассчитывается под число безопасных mip и максимальное footprint; если невозможна, разделить charts/material или ограничить mip chain в поддерживаемом runtime. Нужны mip-aware dilation и проверка bleeding; фиксированный padding сам по себе не гарантирует все mip уровни.
6. UV QA: finite, диапазон [0,1] для уникального atlas, unintended overlaps = 0 в пределах raster precision, orientation consistency per chart, no zero UV triangles, packing efficiency, local stretch singular values, coverage. Измерять площади, не только количество островов.

### 8.4. Native Material Caster: алгоритм

**Основной путь для стандартных glTF/PBR:** CPU tiles + Embree BVH, затем GPU backend при наличии измеренного выигрыша.

Для каждого target texel:

1. Растеризовать target triangles в UV-space в G-buffer: triangle ID, barycentric weights, target position P, shading/geometric normal, tangent frame, chart ID, part/material group. Supersampling 2x2 или adaptive на границах, не смешивать несвязанные charts. Незанятые texels отметить отдельно.
2. Определить correspondence: при сохранении topology использовать mapping исходных corner UV и barycentric weights; для новой поверхности построить cage/local ray offsets. Cage с безопасными outward/inward limits, не глобальный огромный ray distance.
3. Искать hit по обе стороны target normal и ограниченному набору направлений, фильтруя по distance, normal angle, source PartID/material compatibility, backface policy. Ближайшая поверхность сама по себе не гарантирует правильный hit — например, соседний кирпич, обратная сторона ткани или внутренняя стена.
4. Оценить score `cost = w_d * normalized_distance + w_n * (1-dot(Nt,Ns)) + penalties(part, material, visibility)`; веса калибровать. При отсутствии надёжного ray hit — closest-point fallback на подходящей компоненте, если distance/normal constraints проходят; иначе texel `unmapped`.
5. Записать `SourceHit {sourceTriangleId, barycentric, signedDistance, normalAngle, confidence, status}`. Mapping переиспользовать для всех каналов, не трассировать отдельный луч для каждого PBR свойства.
6. Интерполировать source UV и vertex color, применить texture transform/sampler, sample source mip по footprint; прочитать соответствующие PBR каналы. sRGB декодировать в linear до фильтрации; scalar/normal карты — linear. Для baseColor учитывать color factor и vertex color только один раз.
7. Normal map: преобразовать source tangent-space normal в общий asset/world frame с source TBN; затем в target tangent frame (`n_t = transpose(TBN_target) * n_world` при ортонормальном TBN). Нормализовать, сохранить handedness; использовать MikkTSpace и согласованную триангуляцию. Если source normal map отсутствует, перенести геометрическую/shading normal. Не копировать source normal RGB напрямую на новую UV/топологию.
8. AO: отдельные локальные hemisphere rays с заданным radius и samples; source baked AO и recomputed AO — разные режимы, не умножать оба без политики. Для независимого ассета не запекать постоянные тени от окружения; AO отличается от глобального освещения.
9. Сформировать карты и quality mask. Небольшие unmapped texels на границах charts заполнять chart-aware dilation; большие дыры внутри поверхности требуют retry cage/mesh/mapping. Inpainting новых областей — маркировать inferred, не выдавать за перенесённую исходную текстуру.
10. Записать per-channel statistics, coverage, ray distance distribution, mismatch flags, source mapping artifact для диагностики. Отдельно проверять переходы швов, тонкие детали и alpha.

### 8.5. Каналы и семантика

| Карта | Color space / формат master | Комментарий |
|---|---|---|
| Base Color + Alpha | RGB sRGB при записи, alpha linear | Цвет без направленного освещения, корректная прозрачность |
| Tangent Normal | linear RGB | MikkTSpace, glTF +Y, нормализация после фильтрации |
| Roughness | linear scalar | Не смешивать с metallic; учитывать особенности фильтрации нормалей |
| Metallic | linear scalar | Не придумывать металличность неизвестной поверхности |
| AO | linear scalar | Radius и source/recomputed режим записываются |
| Emissive | sRGB или HDR master по необходимости | intensity/factor, поддерживаемые extensions |
| ORM | linear RGB | R=AO, G=roughness, B=metallic; glTF occlusionTexture и metallicRoughnessTexture могут ссылаться на одно изображение |

Не генерировать roughness/metallic из Base Color без явной политики inference. Если вход не содержит карты, сохранять материал factors/документированные defaults. AI-генерация отсутствующего материала может быть optional feature, но должна отличаться от fidelity-preserving оптимизации.

### 8.6. Texture optimization, mipmaps, GPU compression

- Дедуп по hash + color space + semantic usage; одинаковые байты не всегда означают одинаковую интерпретацию. Сжатие и resize после baking и padding.
- Создавать mipmaps в линейном пространстве для цвета с обратным sRGB encode; alpha coverage preservation для MASK, premultiplied filtering где применимо; vector renormalization normal maps; проверять roughness/specular aliasing (optional normal variance-aware filtering).
- KTX2/Basis Universal [R17]: ETC1S — кандидат для цветных карт при приоритете размера; UASTC — кандидат для normals/ORM и высококачественных текстур. Реальное качество/размер/скорость transcode измерять; не считать формат автоматически лучшим для всех изображений. KTX2 сжатие для доставки не равно конкретному GPU resident format.
- glTF `KHR_texture_basisu` и mesh compression включать по capabilities. Default editable/interoperable GLB использует PNG/JPEG, master texture normal/ORM lossless. Для standalone runtime GLB можно embed textures; для библиотеки с общей памятью — `.gltf + shared external images` или runtime resolver на основе content hash. Четыре независимых GLB с одной картой внутри каждого могут дублировать дисковую и GPU память.
- Пример памяти: RGBA8 2048² = 16 MiB, полный mip chain ~21.33 MiB; BC7/BC5 8 bits/pixel ~4 MiB на базовом уровне, ~5.33 MiB с mips (без overhead). Реальный VRAM измерять по runtime allocation/residency. Mipmaps не гарантируют освобождение high-res уровней; это задача texture streaming движка.
- Отдельно логировать transfer size (bytes), decoded pixels, estimated GPU memory, actual measured GPU memory если engine harness доступен, shared unique images, material switches/primitives. Не обещать снижение VRAM только из-за уменьшения GLB на диске.

---

## 9. Математика LOD, метрики качества, автоматический feedback loop

### 9.1. Не фиксированные проценты, а геометрическая и экранная ошибка

Для perspective camera с вертикальным FOV θ, высотой viewport H, расстоянием z до консервативно ближайшей видимой части AABB и абсолютной геометрической погрешностью e:

```text
f_px = H / (2 * tan(theta / 2))
projected_error_px ≈ f_px * e / z
z_min ≈ f_px * e / allowed_error_px
```

Это приближение малого смещения, не точная гарантия для близких к камере/широкоугольных объектов. Для orthographic camera: `error_px ≈ H * e / view_height_world`. Порог переключения должен учитывать camera FOV, screen resolution, silhouette, alpha, material deviations, temporal popping. Для широкого объекта использовать closest bounds distance или projected bounding size. Если неизвестна camera, сохранить error в метрах/normalized units и пример thresholds для reference viewport; движок вычислит динамически.

### 9.2. Начальный профиль `quality` (для калибровки)

| LOD | Начальный бюджет от repaired tris | Экранный сценарий проверки* | Геометрия p95 / D | Approx max / D | Silhouette IoU worst view | Masked SSIM median |
|---|---:|---|---:|---:|---:|---:|
| 0 | 40–100% | 1024 px projected asset | ≤0.0005 | ≤0.002 | ≥0.995 | ≥0.98 |
| 1 | 15–50% | 512 px | ≤0.001 | ≤0.005 | ≥0.985 | ≥0.96 |
| 2 | 5–20% | 256 px | ≤0.003 | ≤0.012 | ≥0.97 | ≥0.93 |
| 3 | 1–5% | 128 px | ≤0.008 | ≤0.03 | ≥0.94 | ≥0.88 |

*Экранный сценарий — размер проекции ассета при QA, а не фиксированная дистанция. Дополнительные closeup/portal камеры обязательны для LOD0 и architecture profile. Эти значения — предлагаемые стартовые acceptance thresholds, не проверенная норма индустрии. Для разрушенного source отделить trustworthy surface от repair_mask, не оценивать создание нового осмысленного участка только по SSIM исходного дефекта. Для thin/alpha/hero asset использовать более строгие локальные ограничения.

Для печи из обсуждения (ранее сообщалось ~54 084 tris, 12 материалов, 30 карт; эти числа — исторический пример, не новый анализ файла): стартовые цели LOD0 35–54k, LOD1 18–27k, LOD2 5–10k, LOD3 1–3k. Если proxy заделает топку или ухудшит силуэт, такой уровень отклоняется независимо от tris. Для AI mesh в 250k tris: можно начать с 100k/50k/15k/2.5k, затем искать минимальный допустимый бюджет. У маленьких простых props абсолютные проценты бессмысленны.

### 9.3. Geometry metrics

- Bidirectional closest-point distances `d(A→B), d(B→A)` с area-weighted samples, edge/feature samples и deterministic stratified sampling. Записывать mean, RMS, p95, p99 и approximate max (sampled Hausdorff). Не называть sampled max математически точной верхней границей. Увеличивать sampling при приближении к порогу; optional certified bounds через adaptive subdivision для high assurance.
- Chamfer distance (симметричная средняя квадратов расстояний; записать конкретную формулу и units). Использовать вместе с percentile/max: средняя метрика скрывает потерю мелкой детали.
- Normal deviation — median/p95 углов в degrees; различать geometric/shading normals; на sharp seams сравнивать соответствующую сторону.
- Boundary/portal preservation: количество protected loops, расстояние до исходных границ, occupancy samples, проход заданного clearance. В архитектуре collision path тесты обязательны.
- Topology metrics: components, boundary loops, edge incidence, non-manifold, duplicate faces, intersection counts, degenerate faces. Цель zero unintended defects для подходящих валидных solid outputs; для намеренных открытых surfaces — сохранение легитимных границ. Не считать все self-intersections одинаково: контакт компонентов может быть преднамеренным.
- Для closed solid: relative volume change и orientation; для open surface — area change, boundary continuity, thickness preservation. Инварианты применяются после каждого этапа и export decode.

### 9.4. Visual QA

- Рендер reference и candidate в одинаковом asset frame, camera matrices, resolution, color management, освещении, background. Не auto-fit каждый отдельно (скрывает scale/pivot errors).
- Набор 24–48 deterministic external cameras для QA + holdout направления, близкие ракурсы, интерьер/проёмы. Генерация visibility и финальный тест должны использовать независимые дополнительные views. В quick режиме 8–12 камер — допускается как ранний фильтр, но не единственная финальная проверка.
- Сравнить silhouette masks (IoU, boundary distance pixels), depth maps (masked overlap), normals, unlit baseColor, PBR под несколькими фиксированными освещениями (neutral, grazing, bright/dark environment). Проверять отдельно alpha edges и emissive. Beauty images без geometry/normal passes недостаточны.
- SSIM/PSNR/ΔE на корректно совпадающей области и с отдельно оценёнными масками missing/extra pixels. Не считать фон частью SSIM, иначе большая пустая область искусственно улучшит результат. LPIPS optional research metric с зафиксированной сетью и лицензией; не единственный gate.
- Записывать median/worst views и локальные hotspots; отклонять catastrophic defect даже при хорошем среднем результате. Начальные bake targets: ≥99% confidence-valid texels внутри charts для LOD0/1, ≥98% для LOD2/3; unmapped interior coverage не должна маскироваться dilation. У inferred regions отдельная метрика. Thresholds калибровать.
- Проверять после texture compression и GPU quantization на декодированном результате. Для runtime-specific shader variations использовать engine harness при возможности, а не только Blender render.

### 9.5. Целевая функция и поиск параметров

Задача — constrained multi-objective optimization, а не «максимальный процент удаления». Выбираем среди допустимых кандидатов `C`:

```text
minimize cost(C) = a*T_norm + b*P_norm + c*V_norm + d*S_norm + e*runtime_norm
subject to:
    invariants_pass == true
    geometry_error <= lod_threshold
    silhouette_error <= lod_threshold
    material_error <= lod_threshold
    protected_features_pass == true
    hard_platform_limits_pass == true (если выполнимо)
```

T=tris, P=render primitives/material switches estimate, V=resident texture+mesh memory, S=transfer size, runtime — измерение на target harness либо исключить term при отсутствии данных. Все метрики нормализовать к baseline и задать веса профиля. Хранить Pareto frontier; предпочитать вариант, который реально уменьшает несколько затрат. Не сводить всё к неподтверждённому единому FPS score.

**Алгоритм:**

```python
# Псевдокод orchestrator; не фактическая реализация SDK.
source = snapshot(selection)
ref = decode_analyze_repair(source, config)
constraints = analyze_visibility_and_features(ref)
accepted = []
for lod in requested_lods:
    candidates = plan_candidates(ref, constraints, lod)
    for params in bounded_search(candidates, max_geometry_attempts=6):
        mesh = generate_geometry(ref, params)
        if not geometry_gate(mesh, ref, lod):
            continue
        material_plan = choose_reuse_repack_or_reproject(mesh, source, lod)
        for bake_params in bounded_bake_search(material_plan, max_attempts=3):
            asset = cast_pack_optimize(mesh, source, bake_params)
            metrics = compare(asset, source, ref, lod)
            record_attempt(metrics, params, bake_params)
            if all_quality_gates_pass(metrics):
                accepted.append(asset)
                break
    select_pareto_best_or_fallback(lod, accepted)
result = enforce_monotonic_lod_set(accepted)
result = export_decode_validate(result)
commit_or_report_partial(result)
```

- Сначала quick geometry/UV/low-res bake preview (например 256–512 px), затем полный bake только для прошедших кандидатов. Полный bake всё равно обязан пройти финальный QA.
- Параметры: target tris/error, attribute weights, protected flags, culling threshold, voxel pitch, chart/texel density, cage offsets, compression quality. Если reduction приблизительно монотонен, bracket search; если topology/atlas дискретны, bounded candidate search, не полагаться на монотонность.
- Если silhouette/geometry fail — больше tris, другой reduction/proxy, меньше агрессивность culling, finer field. Если material fail — вернуть source UV, улучшить projection/cage/padding/resolution; если memory fail — общие текстуры, сжатие, compatible atlas, а не произвольное ухудшение.
- 6 геометрических и 3 bake attempts на кандидата — верхние стартовые лимиты; job wall-time/memory ограничивают фактическое число. Не запускать полный перебор 18 дорогих bake без необходимости. Кэшировать reusable mapping/reference renders.
- Всегда иметь fallback: clean source/repaired surface с оригинальным материалом. Если original сам невалиден и приемлемый ремонт не найден, статус failed/partial с диагностикой; не представлять его как исправленный.

### 9.6. LOD switching metadata

Сохранять абсолютную/нормализованную ошибку, рекомендованный maximum projected error (старт 1 px для quality, 1.5–2 px для balanced/mobile), min distance reference, screen coverage thresholds, hysteresis (например 15% относительно порога) и optional crossfade duration. Crossfade/dither и streaming — runtime функции; shader support проверять. Уровни переключаются от projected error/coverage, а не одинаковых расстояний для кирпича и целого дома. При движении камеры тестировать popping и стабильность выбора.

---

## 10. Агрегация, HLOD, impostors, коллизии

### 10.1. Модульные постройки и instancing

- Сохранять источник с отдельными кирпичами/досками, mesh sharing, PartID, transforms. Не считать GLB после Join надёжным форматом восстановления исходной иерархии.
- Для одинаковых mesh+material делать exact hash dedup; для близких геометрий — optional canonicalized matching с QA, не объединять различающиеся детали автоматически. Runtime GPU instancing полезен для повторяющихся модулей; агрегация всех модулей в один гигантский mesh может ухудшить frustum/occlusion culling.
- Разделять static opaque, alpha, movable/destructible, interior/exterior. Сохранять семантические границы и локальный pivot. Нельзя bake динамическую дверь в неподвижную proxy, если она должна открываться.
- Visibility removal на уровне собраной конструкции экономит больше, чем независимая оптимизация всех кирпичей. Reuse material library на близких LOD; atlases/proxies для дальних кластеров.

### 10.2. HLOD (расширенная версия)

Вход — сцена или collection с инстансами, bounding boxes, grouping/semantic hints. Строить spatial hierarchy (BVH, loose octree, grid cells или SAH-like clustering) по близости, размеру, материалам и runtime culling cost. Не объединять несмежные объекты только по материалу; учитывать portals/rooms и динамические элементы.

```text
World
  Region / block HLOD
    Building exterior HLOD
      Roof / wall / fireplace group LODs
        Reusable bricks / tiles / beams (source + instanced near geometry)
```

На каждый cluster строить aggregation-only candidate (mesh merge + shared/atlas materials) и proxy candidate (remesh + cast). Сравнивать quality/cost, выбирать Pareto best. Сохранять child IDs, bounds, screen error, residency group. Runtime включает parent или children, не оба сразу за исключением контролируемого crossfade. Интерьерные LOD отдельны, активируются по доступности игроку; нельзя удалить interior только по внешним камерам. Тестировать переходы cluster borders и seams, culling efficiency и traversal.

### 10.3. Impostor (расширенная версия)

- Для удалённых объектов или групп: capture atlas 8–16 азимутов либо octahedral sampling (например сетка 8x8, выбрать по error). Render baseColor/opacity, normals, depth, optional roughness/emission; единые bounds и projection. Неподвижная beauty картинка теряет реакцию на свет, поэтому для dynamic lighting нужны relightable channels.
- Runtime shader выбирает и смешивает подходящие кадры, использует depth/parallax если требуется; atlas padding и alpha coverage учитывают mip levels. Geometry может быть billboard или billboard cloud, не обещать ровно 2 tris для любого impostor.
- Metadata: camera directions, UV tiles, bounds, depth encoding/units, normal coordinate frame, shader version, transition threshold. Без runtime shader выдавать impostor только как optional artifact, не «готовый универсальный GLB».
- QA: видимость с промежуточных направлений, silhouette, depth/parallax, alpha bleeding, изменения света, popping. Для зданий с заметной глубиной не заменять полноценную 3D-модель слишком рано.

### 10.4. Коллизии

Строить по repaired reference и semantic hints независимо от render LOD. Выбор: primitive fit (box/sphere/capsule/cylinder approximation), convex hull, CoACD decomposition [R19], simplified static triangle collision для зданий. Не использовать невыпуклый triangle mesh как универсальную динамическую коллизию: ограничения движка различаются.

- Для primitive/hull измерять coverage, penetration, volume error для закрытых объектов; число hulls/vertices в пределах target engine. CoACD использовать на подходящих входах, проверять preprocess и лицензию; не считать repair заменённым decomposer.
- Для дома/печи проверять отверстия, проходимость, высоту пола, отсутствие collider в дверном проёме. При необходимости отдельные floor/wall colliders, clearance заданной капсулы. Для thin sheet collision optional, не автоматически solid.
- Экспорт `collision.glb` и `collision.json` с типом, transforms, bounds, hull IDs, usage static/dynamic. В glTF нет универсального core стандарта физики для всех движков; engine adapter интерпретирует manifest. Если не удалось сохранить проходы, не выдавать ложноположительную collision success.

---

## 11. SDK API, CLI, протокол задания и конфигурация

### 11.1. Native API (проект контракта)

```c
/* ABI version, explicit ownership. Illustrative signatures. */
typedef struct ao_context ao_context;
typedef struct ao_job ao_job;
typedef enum ao_status {
    AO_OK, AO_PARTIAL, AO_FAILED, AO_CANCELLED,
    AO_INVALID_ARGUMENT, AO_UNSUPPORTED, AO_RESOURCE_LIMIT
} ao_status;
uint32_t ao_abi_version(void);
ao_status ao_create_context(const char* config_json, ao_context** out);
ao_status ao_create_job(ao_context*, const char* job_json, ao_job** out);
ao_status ao_run_job(ao_job*);              /* blocking, native worker thread */
void ao_cancel_job(ao_job*);               /* thread-safe cancellation */
ao_status ao_poll_event(ao_job*, char* buffer, size_t capacity, size_t* required);
ao_status ao_get_report(ao_job*, char* buffer, size_t capacity, size_t* required);
void ao_destroy_job(ao_job*);
void ao_destroy_context(ao_context*);
```

В реальном header добавить `extern "C"`, export macros, fixed-width types, ABI struct size/version, documented UTF-8, allocator и buffer ownership, thread-safety. Caller-owned buffers для strings; не передавать exceptions, STL, shared_ptr через ABI. `ao_run_job` не должен выполняться в Blender main thread. Отдельные processors (`Analyze`, `Repair`, `Reduce`, `Remesh`, `Cast`, `Aggregate`, `Validate`) должны быть доступны из C++ API, а не только общий Optimize. Plugin backend contracts объявляют capabilities и version; тестировать lifetime.

### 11.2. CLI

```bash
assetopt inspect input.glb --report analysis.json
assetopt optimize input.glb --preset quality --out ./output --seed 42
assetopt optimize --job job.json --events stdout
assetopt batch --manifest assets.json --preset architecture --jobs 2
assetopt validate ./output/manifest.json
assetopt --version
```

Exit codes: 0=success; 2=partial; 3=invalid/unsupported input; 4=processing/validation failed; 5=resource limit; 130=cancelled. stdout machine mode только JSONL; human logs stderr. CLI может работать в CI и генераторе построек без GUI. Никакой обязательной облачной авторизации.

### 11.3. Конфигурация (пример полного preset)

```json
{
  "schema_version": "1.0",
  "profile": "quality",
  "seed": 42,
  "platform": "generic",
  "compute": {
    "backend": "auto", "allow_cpu_fallback": true,
    "deterministic": false, "device_id": null,
    "max_backend_retries_per_stage": 1,
    "memory_budget_mode": "auto"
  },
  "usage": {"static": true, "destructible": false, "interior": "unknown"},
  "repair": {
    "weld_relative": 0.000001,
    "max_weld_relative": 0.0001,
    "hole_fill_max_diameter_relative": 0.005,
    "preserve_open_surfaces": true,
    "global_reconstruction": "auto",
    "protect_part_boundaries": true
  },
  "visibility": {
    "enabled": true,
    "mode": "conservative",
    "external_views": 64,
    "hard_delete_when_interior_unknown": false,
    "respect_alpha": true
  },
  "lods": [
    {"level": 0, "strategy": "reduction", "start_ratio": 0.7, "max_error_relative": 0.002},
    {"level": 1, "strategy": "reduction", "start_ratio": 0.4, "max_error_relative": 0.005},
    {"level": 2, "strategy": "auto", "start_ratio": 0.15, "max_error_relative": 0.012},
    {"level": 3, "strategy": "proxy_or_reduction", "start_ratio": 0.04, "max_error_relative": 0.03}
  ],
  "materials": {
    "mode": "auto", "prefer_shared_textures": true,
    "max_atlas_resolution": 4096, "default_atlas_resolution": 2048,
    "bake_channels": ["base_color", "normal", "roughness", "metallic", "ao", "emissive", "alpha"],
    "normal_basis": "mikktspace", "allow_inferred_pbr": false,
    "allow_unsupported_approximation": false
  },
  "qa": {
    "external_views": 32, "holdout_views": 12,
    "max_geometry_attempts_per_lod": 6,
    "max_bake_attempts_per_candidate": 3,
    "strict_invariants": true,
    "allow_partial": true
  },
  "collision": {"mode": "auto", "preserve_portals": true},
  "hlod": {"enabled": false},
  "impostor": {"enabled": false},
  "export": {
    "editable_blend": true, "compatibility_glb": true,
    "compressed_runtime_package": false,
    "shared_gltf_package": true, "write_report": true
  },
  "limits": {
    "ram_mib": 12288, "vram_mib": 4096,
    "wall_time_sec": 1800, "threads": 8,
    "max_input_triangles": 10000000
  }
}
```

`platform` — целевая платформа игрового ассета/экспорта, а не ОС запуска SDK. `compute.backend`: `auto|cpu|cuda|metal` (Vulkan только экспериментальный feature flag); `device_id` — необязательный ID из probe, не индекс в списке адаптеров. `deterministic=true` использует CPU reference, стабильные seed/tie-break, фиксированную reduction order и конфигурацию потоков; битовая идентичность между x64 и ARM64 не обещается. `memory_budget_mode=auto` означает вычисляемый preflight бюджет не больше заданных limits и доступной памяти; `fixed` также не разрешает превышать безопасные device limits. `vram_mib` — лимит GPU working set, а не дополнительная физическая RAM на Apple Silicon. CPU fallback допускается для сбоя выбранного ускорителя; обязательные CPU-only этапы работают независимо от этого флага. CLI `assetopt capabilities --json` (новый контракт) выдаёт доступные backend/features, build info, self-test, memory model, текущие лимиты. Результат probe сохраняется в report.

Числа конфигурации — исходный пресет для экспериментов. `max_error_relative` здесь означает QA max/D, не прямой параметр meshoptimizer. Resolved config после анализа может содержать больше настроек; schema обязана их описывать. Отдельно `JobRequest` хранит job ID, `input`, `output`, asset frame, selected IDs, hints, config, runtime capabilities. Defaults versioned. Unknown required fields/unsupported enum — понятная ошибка, а не молчаливая игнорировка.

### 11.4. IPC и события

```jsonl
{"schema_version":"1.0","seq":1,"job_id":"example","event":"started","stage":"P00"}
{"schema_version":"1.0","seq":2,"job_id":"example","event":"progress","stage":"P06","lod":1,"stage_fraction":0.6,"job_fraction":0.41,"ram_mib":2300}
{"schema_version":"1.0","seq":3,"job_id":"example","event":"warning","code":"LOD_BUDGET_UNMET","lod":1,"message":"Protected seams limit reduction"}
{"schema_version":"1.0","seq":4,"job_id":"example","event":"finished","status":"partial","manifest":"output/manifest.json"}
```

Каждая строка валидный JSON, размер события ограничить, logs не должны блокировать pipe. Время в ISO 8601 UTC для аудита; durations monotonic clock. `job_fraction` монотонна или явно unknown; при retries не обещать точное ETA. Cancel через контрольный pipe/file/token, cooperative polling в hot loops; после grace period terminate только дочернюю группу процессов (Windows Job Object / macOS process group). Событие `backend_selected` содержит stage, operation, device, backend, reason; `backend_fallback` — from/to, typed failure, checkpoint ID, retry; `resource_sample` — host/gpu/unified memory без двойного учёта. При crash GPU child worker supervisor перезапускает его или CPU stage из проверенного checkpoint в пределах retry budget. Событие finished не заменяет проверку exit code/manifest/hash.

---

## 12. Архитектура результата и Blender UI

### 12.1. Формат пакета

```text
Fireplace__asset_v001/
  manifest.json                 # единственная точка входа runtime
  source/                       # неизменяемая ссылка/копия; не часть runtime
    original.blend              # если Blender snapshot
    original.glb                # если импортировано из GLB и доступно
    source_manifest.json
    dependencies/               # при необходимости
  editable/
    Fireplace_Optimized.blend   # SOURCE, REPAIRED, LOD0..3 collections
  models/                       # совместимые автономные файлы
    Fireplace_LOD0.glb
    Fireplace_LOD1.glb
    Fireplace_LOD2.glb
    Fireplace_LOD3.glb          # только если прошёл QA
  runtime/                      # optional; общие texture assets
    lod0.gltf / lod0.bin
    lod1.gltf / lod1.bin
    lod2.gltf / lod2.bin
    lod3.gltf / lod3.bin
    textures/
      <content_hash>_basecolor.ktx2
      <content_hash>_normal.ktx2
      <content_hash>_orm.ktx2
  textures_master/              # PNG/EXR, uncompressed editable source
    <atlas_id>/basecolor.png
    <atlas_id>/normal.png
    <atlas_id>/orm.png
  physics/
    collision.glb
    collision.json
  optional/
    hlod/                       # cluster meshes + hierarchy
    impostor/                   # atlas + geometry + shader metadata
  qa/
    report.json
    report.md                   # краткий человекочитаемый итог
    thumbnails/
    comparisons/                # reference vs LOD, silhouette/normal maps
    masks/                      # repair / visibility / bake confidence
  logs/
    events.jsonl
    worker.log
  provenance/
    resolved_config.json
    dependency_versions.json
    checksums.json
```

Слеши в отдельных строках дерева означают альтернативные связанные файлы, а не буквальное имя. Source и master artifacts могут быть отдельным workspace/cache при большом размере, но manifest должен содержать проверяемые ссылки и hashes. Не публиковать пустые заглушки для не созданных optional outputs. Пакет self-contained для выбранного runtime профиля, editable output — отдельный слой. Совместимые GLB могут дублировать текстуры; runtime вариант с общими внешними картами решает это при поддержке загрузчиком. Не делать все GLB ссылками на общую папку без подтверждения, что потребитель умеет их разрешать.

### 12.2. Манифест (пример данных, не фактический результат)

```json
{
  "schema_version": "1.0",
  "asset_id": "fireplace-example",
  "asset_version": 1,
  "status": "success",
  "source_hash": "<sha256>",
  "frame": {"unit_scale_m": 1.0, "up_axis": "Y", "handedness": "right", "pivot": [0, 0, 0]},
  "bounds_m": {"min": [-0.8, 0, -0.4], "max": [0.8, 2.4, 0.4]},
  "lods": [
    {"level": 0, "path": "models/Fireplace_LOD0.glb", "triangles": 41000, "primitives": 3, "sampled_max_error_m": 0.002, "strategy": "reduction", "quality_pass": true, "texture_set_ids": ["brick_shared", "wood_shared"]},
    {"level": 1, "path": "models/Fireplace_LOD1.glb", "triangles": 21000, "primitives": 3, "sampled_max_error_m": 0.006, "strategy": "reduction", "quality_pass": true, "texture_set_ids": ["brick_shared", "wood_shared"]},
    {"level": 2, "path": "models/Fireplace_LOD2.glb", "triangles": 7500, "primitives": 2, "sampled_max_error_m": 0.02, "strategy": "reduction", "quality_pass": true, "texture_set_ids": ["brick_shared", "wood_shared"]},
    {"level": 3, "path": "models/Fireplace_LOD3.glb", "triangles": 1800, "primitives": 1, "sampled_max_error_m": 0.055, "strategy": "proxy", "quality_pass": true, "texture_set_ids": ["proxy_atlas"]}
  ],
  "texture_sets": [
    {"id": "brick_shared", "storage": "embedded"},
    {"id": "wood_shared", "storage": "embedded"},
    {"id": "proxy_atlas", "storage": "embedded"}
  ],
  "switching": {"mode": "projected_error", "target_px": 1.0, "hysteresis_fraction": 0.15, "error_kind": "sampled_max_not_bound"},
  "collision": {"path": "physics/collision.glb", "metadata": "physics/collision.json"},
  "required_runtime_extensions": [],
  "report": "qa/report.json",
  "warnings": []
}
```

Числа — иллюстрация схемы. Для production нужны точные transforms, hash каждого файла, texture references и capability list, фактически измеренные ошибки, sample count, error units, warning/partial reasons. Manifest `success` разрешён только после schema validation и всех обязательных проверок. GLB core не задаёт единый переносимый способ переключения LOD; runtime читает этот manifest либо используется engine-specific adapter/extension. Не рассчитывать на то, что один GLB сам автоматически переключит модели во всех движках.

### 12.3. Report contract

`report.json` обязательные секции: `input`, `classification`, `resolved_config`, `stages`, `repair_actions`, `visibility`, `lod_candidates`, `accepted_lods`, `materials_textures`, `collision`, `quality`, `performance`, `export_validation`, `warnings`, `errors`, `status`. Каждая stage содержит `id`, backend/version, input/output hashes, duration, peak resources, status. Дополнительные обязательные секции `execution_environment` (host OS/arch, SDK build, compiler, dependency versions, Blender, device/driver, memory model), `compute_plan` (requested/actual backend per stage, feature checks, selection reason), `fallbacks` (failure, attempt, checkpoint, result), `resource_accounting` (host/gpu/unified bytes, measurement method, estimated vs measured). Эти сведения — в отчёте, не в required runtime capabilities игрового ассета. Для каждого LOD — before/after tris/render vertices/primitives, texture bytes и unique sets, geometry/visual metrics с units, selected/rejected reasons, confidence/unsupported info. Не ставить 0 вместо отсутствующего измерения; использовать null + reason.

### 12.4. Blender UI и editable результат

Панель `3D Viewport → Sidebar → Asset Optimizer`:

```text
Selected: Fireplace (1 mesh / N triangles)
Profile: Quality First  [advanced settings]
Compute: Automatic (CPU fallback)  [Device details]
Output directory: ...
[ OPTIMIZE ASSET ]
Progress: stage / percent / warnings    [Cancel]

LOD     Triangles   Materials   Error   Status
0       ...         ...         ...     passed
1       ...         ...         ...     passed
2       ...         ...         ...     passed
3       ...         ...         ...     skipped / reason
[Preview LOD] [Compare Original] [Open Report] [Open Output]
```

Одна кнопка с defaults, advanced settings раскрываются отдельно. После завершения в текущей сцене/новом editable `.blend` создать коллекции `SOURCE` (неизменённый объект), `REPAIRED_REFERENCE`, `LOD0`, `LOD1`, `LOD2`, `LOD3`, `COLLISION`, `DEBUG` (по необходимости). Для preview включать один render LOD, collider wireframe/non-render. Сохранить pivot, transforms, original selection mapping. Аддон не заменяет выбранный объект автоматически. Undo import удаляет только добавленные datablocks/collections, не затрагивает файлы. Предложить переключение LOD по экранному размеру только как preview, если реализовано; runtime adapter отдельно.

### 12.5. Поставка и установка на Windows/macOS

- Два нативных пакета одного SDK release: `assetopt-<version>-windows-x64.zip`, `assetopt-<version>-macos-arm64.zip` (имена проектные). Blender extension ZIP отдельно для каждой платформы, один Python source tree, platform-specific manifest (`windows-x64`, `macos-arm64`) и packaged worker. Blender extension CLI поддерживает `--split-platforms` [R30]; отдельные staged packages обязательны, если split не исключает лишние native файлы. Проверить реальные ZIP contents и platform tags.
- Публичный SDK/CLI поставлять отдельно от аддона: headers, C ABI library, CLI/worker, schema/presets, sample input, licenses/SBOM, SHA-256, support matrix и build info. Windows: signed release binaries/installer по выбранной политике Authenticode, side-by-side DLL/CRT redistributable; macOS: подписать Mach-O и dylib Developer ID, notarize дистрибутив через `notarytool`/поддерживаемый workflow, проверить Gatekeeper на чистом Mac [R31]. Не требовать отключать Gatekeeper, SIP или антивирус. Предрелизные unsigned dev builds — только для внутреннего тестирования, не пользовательский релиз.
- При отсутствии GPU driver/Metal capabilities установленный CPU package обязан стартовать; optional GPU package/module загружается после проверки. Не распространять драйверы или весь CUDA Toolkit без необходимости; проверять права redistribution runtime. Для Blender extensions соблюдать manifest permissions, policy на native executables/внешние процессы и GPL; публичный Blender Extensions store не обещать до review, собственный проверенный install-from-disk — базовый путь.
- Не записывать в каталог установки Blender/addon; job/cache/results — в выбранной пользователем writable папке и platform user data/temp dir. Установка, обновление, удаление не уничтожают пользовательские ассеты/кэш без подтверждения. Handshake `sdk_version`, `protocol_version`, `schema_version`, `arch`, `build_id`; несовместимость — понятная ошибка, без silent replacement. Никаких сетевых запросов для обычной оптимизации.
- Результат GLB/PBR/JSON/LOD не должен зависеть от установленного GPU или ОС потребителя: на обеих ОС проходят одинаковые import/export schema и QA; runtime codec capabilities определяются движком, а не GPU машины оптимизации.


---
## 13. Производительность, устойчивость и безопасность

### 13.1. Инженерные требования

- Использовать SoA / contiguous buffers, 32-bit indices там, где хватает диапазона, arena allocation для временных структур. Не хранить отдельный heap object на каждую вершину/грань. Измерять peak memory, а не только итоговый размер меша.
- BVH строить один раз на immutable reference, переиспользовать для distance, visibility и baking; разделять acceleration structures source/target. Обновлять локально только при изменениях, если backend позволяет.
- Параллелить независимые components, texel tiles, views, LOD candidates под единым thread/memory budget. Не допускать oversubscription oneTBB + Embree + Cycles. SIMD и GPU применять в hot paths после profiling; не делать GPU единственным рабочим backend.
- Sparse volumes, adaptive resolution, chunked raster/bake, cache mapping and reference render, lazy decode images. При необходимости out-of-core; не материализовать весь dense voxel cube (512³ float32 ≈ 512 MiB только один канал; 1024³ ≈ 4 GiB).
- Повторные jobs с одинаковыми source/config должны переиспользовать валидированные intermediate artifacts; каждый stage пишется атомарно. После отмены или сбоя можно продолжить с последнего подтверждённого checkpoint при совпадении ключа кэша.
- Детерминированный seed, стабильная сортировка ID и tie-break; воспроизводимость в пределах одной версии/платформы в deterministic mode. Между GPU/CPU/архитектурами сравнивать метрики с допуском, не обещать побайтовое совпадение рендеров.
- Worker сообщает progress не реже 1–2 секунд при длительных этапах; UI получает события через неблокирующий polling. Контроль отмены в длинных циклах, bounded grace period. Тяжёлый bpy snapshot также разбивать на порции там, где API позволяет; измерить его отдельно. Не обращаться к bpy из фоновых Python threads.

### 13.2. Стартовые SLO (цели, НЕ измеренные результаты)

Две reference machine для initial benchmark: (A) Windows 11 x64, CPU 8–16 физических ядер, RAM 32 GiB, дискретная GPU 8–12 GiB VRAM, NVMe; (B) Apple Silicon ARM64, кандидат M-серии Pro/Max, unified memory 32 GiB или ближайшая конфигурация, SSD. Дополнительно проверить Mac базовой конфигурации с 16 GiB и Windows без поддерживаемого GPU. Это предлагаемые стенды, а не сведения о компьютере пользователя. Зафиксировать модель CPU/GPU, число ядер, RAM, OS, драйвер/Metal family, Blender/SDK версии, power/thermal mode, холодный/тёплый кэш. CPU-only обязан работать на обеих ОС, но не обязан выполнять GPU SLO; нижележащие исходные SLO — цели для калибровки, после M0 отдельные p50/p95 для платформ и backend, одинаковые quality thresholds.

| Нагрузка | Целевой wall time p50 / p95, initial target | Ресурсы / условия |
|---|---|---|
| 50k tris, clean, reuse UV, 4 LOD | 10 / 30 s | без нового bake; CPU |
| 250k tris, moderate defects, 4 LOD | 30 / 120 s | reuse или ограниченный preview bake |
| 250k tris, full 2K PBR rebake + proxy | 120 / 300 s | все карты, fixed QA views, GPU или CPU measured separately |
| 1M tris, severe damage, 2K/4K | 300 / 900 s | bounded reconstruction, QA, no OOM |
| 10M tris | измерить в spike, не обещать время | memory-limited mode или корректный resource-limit status |

SLO тестируются на representative corpus, отдельно cold/warm cache. Выше не абсолютные гарантии. Измерять stage duration, CPU utilization, GPU utilization, RAM/VRAM peak, IO throughput, texels/sec, rays/sec, throughput triangles/sec, p50/p95, failure/partial rates. Если качественный результат медленнее, сначала profile, затем оптимизировать bottleneck, а не отключать проверки.

### 13.2.1. Бюджет памяти: discrete vs unified (MUST)

- Windows/discrete: отдельно учитывать host RSS/commit, GPU allocated/resident budget (например, DXGI budget при доступности), staging buffers и дублирование CPU↔GPU. Не считать номинальную VRAM гарантией доступной; учитывать Blender/другие процессы. Измерять время передач и построения acceleration structures.
- macOS/Apple Silicon: CPU и GPU используют общий физический memory pool. Общий peak budget включает Blender, worker, textures, BVH/SDF, CPU/GPU allocations; не складывать физическую RAM и `vram_mib` как независимые ресурсы. Использовать доступную memory pressure telemetry, Metal `recommendedMaxWorkingSetSize`/allocation accounting при доступности, ограничивать общий бюджет с запасом для ОС/Blender; shared buffers применять только при корректной синхронизации и доказанном выигрыше. RSS и GPU allocations могут пересекаться, report помечает оценки и не удваивает их механически.
- `auto` budget планируется на стадии preflight, уточняется между этапами; исходная политика reserve не менее 20% физической памяти для системы и Blender (калибровать), при высоком текущем потреблении системы и Blender увеличивать резерв и уменьшать рабочий бюджет; фиксированные user limits являются верхней границей, не резервом. При pressure уменьшать concurrency/tile size, сбрасывать кэш, переключаться на CPU при необходимости; не снижать качество без прохождения gates. Разделять host/gpu limits и unified effective cap. Не обещать абсолютный контроль внешних аллокаций драйвера; наблюдать пики, отменять до аварийного исчерпания ресурсов.
- Windows TDR / macOS GPU command failure: дробить dispatch на ограниченные batches, поддерживать cancellation и checkpoint, не менять системные timeout settings. Driver errors и GPU OOM не должны приводить к падению Blender.

### 13.3. Защита от повреждённых и недоверенных файлов

- Входные GLB/glTF и текстуры считать недоверенными. Validate before allocation: overflow-safe размеры, ограничение accessor/count/image dimensions, JSON nesting, data URI size, decompression ratio, indices, chunk boundaries. Запретить path traversal, symlink escape, URL fetch по умолчанию, чтение внешних файлов вне разрешённой папки.
- Не исполнять Python/OSL/scripts из моделей; headless Blender с выключенным auto-execution и изолированными temp/config dirs. Worker без elevated privileges, network off by default; использовать аргументы subprocess массивом, не shell string.
- Ресурсные пределы: размер входа/decoded images, triangle/voxel count, max allocations, wall time, process count, disk quota. Cancellable algorithms, watchdog, OS job/process groups. Ошибки зависимостей возвращать typed errors, не закрывать Blender.
- Native memory safety: ASan/UBSan, fuzz cgltf/manifest/adapters, bounds-checked parsing, clang-tidy. Crash logs не содержат текстуры или пользовательские пути без разрешения при внешней отправке. Телеметрия opt-in.
- Вся обработка по умолчанию локальная. Не отправлять AI-модели в сторонние сервисы. Лицензии входных ассетов не изменяются оптимизацией.

## 14. Тестирование и критерии приёмки

### 14.1. Корпус данных

1. Synthetic goldens с известным правильным результатом: cube/torus, thin sheet, полый куб с отверстием, коробки внутри коробок, контактные solids, nested cavities, зеркальные UV, nonuniform/negative scale, textured grid.
2. Controlled corruptions: duplicated vertices/faces, GLB seam splits, случайно перевёрнутые faces, missing triangles, bow-tie, coplanar duplicates, folds, intersecting components, noisy surface, outliers, NaN/Inf, intentionally overlapping UV, missing texture, bad indices. Сохранять чистый reference для оценки ремонта.
3. Реальные AI-generated модели: камни, мебель, посуда, кирпичи, печи, здания с интерьером, крыши, ткань, верёвки, прищепки, прозрачные/alpha-модели. Разные генераторы, сложность и качество.
4. Собственная библиотека пользователя: Fireplace.glb и его исходный `.blend` при наличии, крыши/кирпичи, бельё на верёвке. Не использовать текущий исторический пример как выполненный benchmark; необходим реальный запуск прототипа.
5. Thingi10K для geometry stress tests [R23], glTF sample assets для материала/формата [R22], только с проверенными лицензиями отдельных моделей. Thingi10K не заменяет текстурированный AI corpus.

Минимум до v1: 50 synthetic/controlled fixtures, 100+ реальных ассетов разных классов, фиксированный holdout не менее 20% реальных моделей; не подгонять thresholds только под печь. Для расширения — 1000+ batch assets. Данные/лицензии/seed/hashes и параметры corruption записать в corpus manifest.

### 14.2. Проверки и acceptance tests

| ID | Сценарий | Условие приёмки |
|---|---|---|
| AT01 | Один клик Blender | Результат в коллекциях и на диске, UI responsive, исходная сцена не разрушена |
| AT02 | GLB seam split | Weld не меняет видимые UV/materials; сохраняет intended PartID boundaries |
| AT03 | Дубли / degenerate triangles | Удалены доказуемые дефекты, индексы/атрибуты валидны |
| AT04 | Fold/self-intersection | На goldens исправление проходит метрики; ambiguous real case явно flagged |
| AT05 | Малый hole vs intended portal | Случайный тестовый дефект заполнен, дверь/топка не закрыты |
| AT06 | Thin fabric | Не превращается в solid, границы/alpha/толщина сохранены в пределах профиля |
| AT07 | Скрытый куб в замкнутой коробке | В static exterior profile безопасно удалён; при interior unknown политика conservative |
| AT08 | Кладка с видимыми швами | Hard-delete не добавляет дыр из holdout ракурсов |
| AT09 | LOD generation | 4 distinct levels на fixture с достаточной сложностью; monotonic tris, QA gates passed; redundancy/partial честно указаны |
| AT10 | UV repack | Нет unintended overlaps, chart padding проходит mip тест, atlas корректно перенесён |
| AT11 | Normal transfer | Known high→low normal fixture корректен на mirrored UV и sharp seams; grazing light QA |
| AT12 | PBR | Цвет/roughness/metallic/emission/alpha/normal правильно сохранены на тестах факторов, samplers и color space |
| AT13 | Texture reuse | Соседние совместимые LOD не создают лишние unique texture sets в shared runtime profile |
| AT14 | Compression | Output после decode проходит QA, required extensions соответствуют target capabilities |
| AT15 | Export roundtrip | glTF Validator zero errors; pivot, bbox, geometry/materials в допусках; warning list |
| AT16 | Collision | Примитив/convex/triangle proxy не перекрывает protected проходы; limits engine соблюдены |
| AT17 | Failure/retry | Намеренно плохой candidate отклоняется; bounded retry или partial, no silent downgrade |
| AT18 | Cancel / crash / disk full | Source hash не меняется; нет опубликованного corrupt package; UI не падает |
| AT19 | Malformed input | Нет OOB/OOM без контроля, typed failure, fuzz tests pass |
| AT20 | Batch/CLI | 100 jobs без утечки памяти и неправильного reuse, повторяемость deterministic profile |
| AT21 | HLOD (v2) | Parent/child selection, portal safety, measured draw calls/culling, shared textures |
| AT22 | Impostor (v2) | Holdout views и lighting/alpha QA, shader + metadata совместимы с target |
| AT23 | Native CPU parity | Все обязательные AT01–AT20 в применимом обязательном объёме выполняются на Windows x64 и macOS ARM64; без GPU toolkits, без сети, без Rosetta; те же hard/visual gates |
| AT24 | Packaging | На чистых системах установить правильный ZIP, выполнить probe, запустить Blender one-click и CLI, экспорт и import; проверка подписи, dependency closure, update/uninstall; нет ручной установки библиотек |
| AT25 | Backend failure | Эмулировать driver/device lost, OOM, timeout, incompatible feature; bounded fallback на CPU из checkpoint или явная typed failure; не публиковать повреждённый output |
| AT26 | Cross-platform fidelity | Один corpus, config, seed: одинаковые hard gates, приемлемые differences по метрикам; не требовать совпадения числа треугольников/байтов при различном допустимом результате; отсутствие платформенной деградации |
| AT27 | Resource accounting | На discrete и unified memory профилях проверены limits, pressure, tiling, cancel, отсутствие double counting; peak metrics и метод измерения в report |
| AT28 | OS filesystem / IPC | Unicode/пробелы/длинные пути, case collisions, disk full, permissions, stale lock, process tree cancellation, crash/restart, no admin requirement |
| AT29 | GPU parity (при выпуске backend) | CUDA/Metal сравниваются с CPU reference по operation-level fixtures и end-to-end QA; отсутствие ускорителя не ломает CPU pipeline; ускорение подтверждено полным временем с transfers |

### 14.3. Baseline comparisons и release gates

Сравнить минимум с Blender Decimate, Blender Voxel Remesh+Decimate+Cycles, meshoptimizer standalone и выбранной альтернативой reconstruction. При доступной законной лицензии Simplygon — отдельный сравнительный benchmark на тех же ассетах/бюджетах; не является обязательной зависимостью или обещанием превосходства.

- Сравнивать при одинаковом triangle budget **и** при одинаковом пороге визуальной ошибки. Фиксировать render cameras, shader, texture resolution, platform, seed. Отдельно сравнивать UV quality, normal error, draw calls estimate, реальные GPU timings/VRAM при наличии движка.
- До production: 100% structural/export/safety fixtures pass, zero source mutations, zero known crashes на regression corpus; в отчёте отдельно доля complete success, partial, fail. Стартовая цель для поддерживаемых clean/moderate static assets: ≥95% complete success; severe arbitrary damaged assets публикуются отдельной категорией, не скрывать их за общим процентом.
- Вручную проверить randomized sample реальных результатов и все outliers (особенно LOD0/LOD3). Blind side-by-side review с исходником и baseline. Включить missed details, bleeding, чрезмерно сглаженные формы.
- Performance regression: не ухудшать p95 stage time >15% без обоснования и принятого ADR; память не превышает limits. Числа уточнить после первой серии замеров. Quality regression — блокирующий дефект.

### 14.4. CI/CD и платформенные release gates (MUST)

| Контур | Обязательный запуск |
|---|---|
| PR / push | Native Windows x64 + native macOS ARM64: CMake configure/build, unit tests, ABI/schema, deterministic CPU geometry/UV/bake microfixtures, CLI smoke |
| Nightly | CPU full corpus обеих ОС, Blender 4.5 LTS и зафиксированная 5.x, regression renders, malformed inputs, cancellation, peak memory, batch tests; Linux compile smoke — опционально |
| GPU nightly / release backend | Self-hosted или доступные физические машины NVIDIA RTX / Apple Silicon; GPU operation parity, driver failure tests, profiler traces. Не считать hosted CPU runner доказательством GPU работоспособности |
| Release candidate | Native signed packages обеих ОС, fresh-machine offline install/smoke, full mandatory AT, manifests/SBOM/license audit, output import roundtrip в Blender; GPU add-on только после AT29 |

Один и тот же regression corpus и versioned thresholds. Сравнивать каждый результат с независимым reference, а не только Windows с macOS; дополнительно проверять cross-platform variation. Hard invariants совпадают (0 invalid indices, no new forbidden intersections, protected openings и т.п.); для численных метрик использовать согласованные abs/relative допуски (начальные предложения: геометрические значения на синтетических одинаковых fixtures 1e-6·D, float scalar sampling 1e-4, mask coverage 0.5 percentage point; откалибровать в M0/M3). Для разных валидных LOD не требовать одинаковой topology, а проверять каждый порог и отсутствие систематической деградации качества. Разницу скорости оценивать по отдельным hardware baselines; не сравнивать Mac и Windows без указания конфигурации. SLO и регрессии не переносить автоматически между устройствами.

**v1 нельзя выпустить только на Windows под названием кроссплатформенного релиза.** Блокеры ARM64 исправлять до release; допускается внутренний Windows-first прототип, но публичный v1 требует обеих Tier 1 CPU платформ. Если GPU CUDA готов раньше Metal, можно выпустить optional CUDA отдельно, сохраняя полноценную macOS CPU версию. GPU паритет возможностей не блокирует CPU v1; одинаковые пороги качества — блокируют.

## 15. План разработки с нуля

### 15.1. Порядок реализации

| Milestone | Реализация | Definition of Done / зависимости |
|---|---|---|
| M0 — Research & setup | C++20/CMake/Ninja/vcpkg, native CI Windows/macOS, SDK skeleton, licensing/SBOM, dependency spikes, datasets, baseline tools | native build/run на обеих ОС, support matrix, pinned dependencies, первые fixtures, perf baseline; ADR по backend и форматам |
| M1 — Vertical slice | Blender snapshot → worker → cgltf/canonical mesh → meshoptimizer LOD → GLB export → import | one-click для чистого textured prop на Windows и macOS; source untouched; CLI; logs; cancellation; CPU-only packages |
| M2 — Analyzer/repair | topology, spatial hash, robust predicates, weld, degenerate/duplicate cleanup, orientation, small holes | AT02–AT05 на controlled goldens, diagnostic report, per-corner attributes |
| M3 — Quality engine | BVH distances, camera sampling, software/engine reference raster, silhouette/normal/texture metrics, retry | quality gates + bounded fallback; не ждать конца проекта для контроля качества |
| M4 — Visibility | Embree, ID/depth views, alpha-aware constraints, conservative removal | AT07–AT08, holdout render regression; no aggressive deletion for unknown use |
| M5 — Materials & UV | PBR IR, xatlas, repack, native material caster + Cycles fallback, tangent basis | AT10–AT13, validated texture transfer for new UV |
| M6 — Robust reconstruction | local patches, winding/occupancy, sparse SDF, surface extraction, thin profiles, proxy | AT04–AT06 on expanded corpus, reconstruction+rebake end-to-end |
| M7 — Packaging/performance | GPU buffer packing, KTX2, texture reuse, collision, final manifest, QA after decode | AT14–AT20; shared and compatibility packages; resource bounds |
| M8 — Production v1 | polishing UI, docs, signed packages Windows/macOS, benchmark suite, license review | AT01–AT20 и AT23–AT28 в применимом обязательном объёме, оба native CPU релиза, tested clean/moderate/severe categories, known limitations documented |
| M9 — HLOD | scene cluster tree, proxy groups, instancing preservation, runtime adapter | AT21; measured runtime advantage on modular village |
| M10 — Impostors | relightable multi-view atlas, runtime shader, CPU-capable generation | AT22, runtime integration and fidelity evidence |
| M11 — GPU profiling & CUDA | measure CPU hot paths; optional NVIDIA CUDA/OptiX per-stage backend | AT29 on Windows, fallback, measured end-to-end speedup; no mandatory GPU dependency |
| M12 — Metal | port only proven GPU kernels and RT operations; Objective-C++ bridge/MSL; unified memory scheduler | AT29 on macOS; same contracts and QA; no forced Vulkan layer |
| M13 — Linux server | native Linux x64 CLI/worker, batch/headless, optional CUDA | same CPU corpus, packaging and server resource tests |
| M14 — Advanced R&D | adaptive sharp-feature remeshing, semantic ML, meshlets, learned metrics, optional quad retopology | only merge algorithms that beat baseline on holdout and pass license checks |

M2–M5 могут частично идти параллельно после M1, но reconstruction нельзя объявить готовым без baking и QA. Сроки не фиксируются до оценки команды, платформ, бюджета и M0. Один разработчик может начать с M1, не реализуя сразу весь функционал уровня коммерческого SDK.

### 15.2. Первые конкретные задачи для разработчика

- Создать repository и build targets `assetopt_core`, `assetopt_backend_cpu`, `assetopt_cli`, `assetopt_worker`, `assetopt_tests`; сразу настроить native CI Windows x64/macOS ARM64, `--version`, `capabilities --json`, JSON schema validation, status/diagnostics; build dependency spikes до M1.
- Подключить cgltf и meshoptimizer pinned releases; написать immutable SceneAsset import/export и roundtrip tests. Реализовать geometric/corner separation до любых weld операций.
- Сделать minimal Blender extension (manifest, operator, panel), snapshot выделенного объекта, subprocess worker и импорт результата. Проверить Cancel, Undo и GLB с UV seams.
- Реализовать начальный reduction path 4 LOD из одного reference, но уже с error limits, source textures и отчётом. Затем встроить geometry QC и golden renderer baseline.
- Добавить robust repair и material casting по интерфейсам, не меняя UI contract. Каждый новый backend включать через capability flag, а не переписывать pipeline.

### 15.3. Ключевые ADR (Architecture Decision Records)

ADR-001: native SDK independent of Blender; addon is adapter. ADR-002: immutable sources and atomic results. ADR-003: corner attributes separate from topology. ADR-004: quality/error-driven LOD selection, not fixed percentage. ADR-005: conservative visibility culling and protected openings. ADR-006: multiple reconstruction strategies, no universal remesh. ADR-007: PBR material mapping and tangent correctness. ADR-008: generic manifest plus engine-specific adapters. ADR-009: permissive-first dependencies with legal review. ADR-010: deterministic reference CPU and optional GPU acceleration. ADR-011: bounded retries and explicit partial result. ADR-012: benchmarks before replacing mature libraries. ADR-013: Windows x64 и macOS ARM64 как равноправные Tier 1 release targets, Linux позднее. ADR-014: CPU-first, operation-level compute contracts, GPU optional and checkpointed fallback. ADR-015: distinct native packages, vcpkg pinned manifests, platform system adapter. ADR-016: unified-memory-aware scheduler, independent output quality contract. ADR-017: do not require Vulkan portability or CUDA for core.

### 15.4. Риски и ограничения

| Риск | Решение |
|---|---|
| AI-модель имеет отсутствующую сторону или неверную анатомию предмета | Нет достаточной информации для точного восстановления; inferred patch с confidence или partial; generative repair отдельный режим |
| Winding/SDF неправильно закрывает открытые объекты | Классификация, protected openings, thin surface path, holdout QA |
| Слишком много UV seams тормозит simplifier | Attribute-aware modes, selective lock, отдельный repack/proxy кандидат |
| Ошибочная проекция текстуры на соседнюю поверхность | Part/material-aware correspondence, cage bounds, mapping confidence, retry |
| GPU/память не хватает для 4K bake или dense volume | Sparse/tiling, budget-aware scheduling, lower resolution только после QA, resource-limit status |
| Метрики пропускают художественный дефект | Несколько независимых метрик, holdout views, visual sample audit; не обещать полную замену художника |
| Лицензионный конфликт | Pin/audit exact version and transitive licenses; юридическая проверка до поставки |
| SDK работает хорошо на печи, плохо на произвольных моделях | Разнообразный corpus, controlled corruptions, separate class success rates |
| Все LOD имеют разные карты, VRAM увеличивается | Reuse, shared texture sets, streaming-aware packaging |
| Неизвестный игровой движок | Generic GLB/manifest baseline; runtime-specific capabilities позже |
| ARM64 dependency не собирается / x86 ISA hardcoded | Native CI с M0, portable scalar/reference path, pin/replace dependency, license check; не silently drop macOS |
| CUDA/OptiX unavailable на Mac или Windows без NVIDIA | CPU path обязателен; optional Metal отдельно; per-stage capability check |
| macOS unified memory OOM | общий memory budget, pressure telemetry, tiling/checkpoint; не считать VRAM отдельным пулом |
| Native package не стартует на чистой ОС | dependency closure, signing/notarization, clean install gates, no developer tools required |
| GPU kernels дают разные результаты | independent CPU robust predicates, QA and parity fixtures, bounded fallback, recorded precision policy |
| GPU backend не окупает разработку | профилировать full stage с transfers/build/readback; оставлять CPU там, где GPU не выигрывает; отдельный ADR для ускорения |

**Финальное требование:** система должна по умолчанию отдавать максимально качественный проверенный результат, а не любой результат любой ценой. Если исправление невозможно без значимых догадок, сообщить об этом и сохранить лучший безопасный вариант. Автоматизация не должна означать потерю контроля, редактируемости или исходника.

## 16. Источники и обязательные исследования

Публичные документы и исследования проверены при подготовке ТЗ 02.12.2026. Ссылки предназначены для реализации и уточнения контрактов; спецификация не фиксирует версии, которые ещё не прошли build/license/benchmark spike. Содержимое приведено в виде самостоятельного проектного синтеза.

- **[R01] Simplygon SDK** — [API, pipelines and examples](https://documentation.simplygon.com/SimplygonSDK_10.4.516.0/api/reference/index.html), [pipeline concepts](https://documentation.simplygon.com/SimplygonSDK_10.1.3300.0/api/concepts/pipelines.html). Ориентир по набору processors/casters; не источник закрытой реализации.
- **[R02] meshoptimizer** — [репозиторий](https://github.com/zeux/meshoptimizer), [API header](https://github.com/zeux/meshoptimizer/blob/master/src/meshoptimizer.h). Изучить attribute weights, locking, absolute error, quantization, cache/fetch optimization, stable vs experimental flags. Pin release.
- **[R03] Garland, Heckbert** — [Surface Simplification Using Quadric Error Metrics (1997), и расширение color/texture (1998)](https://www.cs.cmu.edu/~garland/quadrics/). Базовая математика QEM и атрибутной ошибки.
- **[R04] CGAL PMP / Mesh Repair** — [manual](https://doc.cgal.org/latest/Polygon_mesh_processing/), [repair manual](https://doc.cgal.org/latest/PMP_Mesh_repair/). Robust predicates, polygon soup, intersection refinement, stitching. Проверить требования и лицензии отдельных пакетов.
- **[R05] Manifold** — [репозиторий](https://github.com/elalish/manifold), [algorithm and assumptions](https://github.com/elalish/manifold/wiki/Manifold-Library). Robust solid booleans; manifold preconditions.
- **[R06] Intel Embree** — [overview](https://github.com/RenderKit/embree/blob/master/doc/src/overview.md). CPU/GPU ray tracing kernels, BVH, filtering/point query APIs; выбрать поддерживаемую конфигурацию.
- **[R07] Jacobson, Kavan, Sorkine-Hornung (2013)** — [Robust Inside-Outside Segmentation using Generalized Winding Numbers](https://igl.ethz.ch/projects/winding-number/). Inside/outside на неидеальных поверхностях.
- **[R08] Barill et al. (2018)** — [Fast Winding Numbers for Soups and Clouds](https://www.dgp.toronto.edu/projects/fast-winding-numbers/), [DOI](https://doi.org/10.1145/3197517.3201337). Быстрая иерархическая аппроксимация winding.
- **[R09] OpenVDB** — [MeshToVolume API](https://www.openvdb.org/documentation/doxygen/MeshToVolume_8h.html), [source](https://github.com/AcademySoftwareFoundation/openvdb), [license](https://github.com/AcademySoftwareFoundation/openvdb/blob/master/LICENSE). Sparse signed/unsigned fields, surface extraction; проверить предпосылки.
- **[R10] Huang et al.** — [ManifoldPlus: A Robust and Scalable Watertight Manifold Surface Generation Method for Triangle Soups](https://arxiv.org/abs/2005.11621), [implementation](https://github.com/hjwdzh/ManifoldPlus). Research comparator, не безусловная production dependency.
- **[R11] Hu et al.** — [fTetWild: Fast Tetrahedral Meshing in the Wild](https://github.com/wildmeshing/fTetWild). Benchmark для сложных soup/volumetric cases, проверить MPL2 и transitives.
- **[R12] xatlas** — [repository and usage](https://github.com/jpcy/xatlas), [header](https://github.com/jpcy/xatlas/blob/master/source/xatlas/xatlas.h). Chart generation, packing, vertex remap, padding, texels per unit.
- **[R13] Microsoft UVAtlas** — [repository](https://github.com/microsoft/UVAtlas). Альтернативная isochart UV parameterization.
- **[R14] MikkTSpace** — [repository](https://github.com/mmikk/MikkTSpace). Tangent basis consistency for normal maps.
- **[R15] Blender Cycles Baking** — [manual](https://docs.blender.org/manual/en/latest/render/cycles/baking.html), [Blender 4.5 LTS CLI](https://docs.blender.org/manual/en/4.5/advanced/command_line/arguments.html), [extension packaging](https://docs.blender.org/manual/en/4.5/advanced/extensions/getting_started.html). Selected to Active, cage, ray distance, headless adapter.
- **[R16] OpenImageIO** — [repository](https://github.com/AcademySoftwareFoundation/OpenImageIO). Image processing, IO, color management integration, dependency/license audit.
- **[R17] KTX / Basis Universal** — [KTX specification and ecosystem](https://www.khronos.org/ktx/), [ktx create tool](https://github.khronos.org/KTX-Software/ktxtools/ktx_create.html), [KTX Developer Guide](https://github.com/KhronosGroup/3D-Formats-Guidelines/blob/main/KTXDeveloperGuide.md). GPU texture distribution, UASTC/ETC1S, compatibility and quality.
- **[R18] cgltf** — [repository](https://github.com/jkuhlmann/cgltf). glTF load/write API; not a complete renderer/material evaluator.
- **[R19] CoACD** — [Approximate Convex Decomposition for 3D Meshes with Collision-Aware Concavity and Tree Search](https://github.com/SarahWeiii/CoACD). Collision decomposition research/implementation.
- **[R20] Khronos glTF Validator** — [repository](https://github.com/KhronosGroup/glTF-Validator), [web validator](https://github.khronos.org/glTF-Validator/). Automated conformance testing.
- **[R21] CGAL license** — [official license overview](https://www.cgal.org/license.html). GPL/LGPL vs commercial licensing; verify specific packages.
- **[R22] glTF** — [core 2.0 specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html), [registry/extensions](https://registry.khronos.org/glTF/), [sample assets](https://github.com/KhronosGroup/glTF-Sample-Assets). Check `KHR_texture_basisu`, mesh compression extensions, material semantics and target support.
- **[R23] Thingi10K** — [dataset](https://github.com/Thingi10K/Thingi10K). Real-world problematic meshes; individual model licensing, not complete visual benchmark.

Дополнительные платформенные источники редакции 1.1 (проверены 02.12.2026; не являются доказательством готовности сборки SDK):

- **[R24] Embree** — [overview](https://www.embree.org/), [compilation](https://github.com/RenderKit/embree/blob/master/doc/src/compilation.md). Native macOS ARM64 и Windows x64 CPU support; сверять requirements выбранного release.
- **[R25] Blender Cycles** — [GPU Rendering](https://docs.blender.org/manual/en/4.5/render/cycles/gpu_rendering.html), [device preferences](https://docs.blender.org/manual/en/4.5/editors/preferences/system.html). CPU/CUDA/OptiX/HIP/oneAPI/Metal, runtime availability; baking smoke отдельно.
- **[R26] NVIDIA** — [CUDA Windows installation](https://docs.nvidia.com/cuda/cuda-installation-guide-microsoft-windows/), [CUDA Linux installation](https://docs.nvidia.com/cuda/cuda-installation-guide-linux/), [OptiX developer documentation](https://developer.nvidia.com/optix). Проверить версию, драйвер, redistribution и device requirements в GPU spike.
- **[R27] Apple Metal** — [ray tracing with acceleration structures](https://developer.apple.com/documentation/metal/ray-tracing-with-acceleration-structures), [MTLAccelerationStructure](https://developer.apple.com/documentation/metal/mtlaccelerationstructure). Metal Compute/RT отдельный native backend; проверять доступность API и hardware features.
- **[R28] Vulkan portability** — [MoltenVK project and current status](https://github.com/KhronosGroup/MoltenVK), [runtime guide](https://github.com/KhronosGroup/MoltenVK/blob/main/Docs/MoltenVK_Runtime_UserGuide.md). Слой совместимости и subset возможностей; не фундамент SDK, статус и поддержка меняются.
- **[R29] vcpkg** — [triplets](https://learn.microsoft.com/en-us/vcpkg/concepts/triplets), [triplet variables](https://learn.microsoft.com/en-us/vcpkg/users/triplets). Native build targets, deployment target, host/toolchain; выбранные ports проверить.
- **[R30] Blender extension packaging** — [manifest](https://docs.blender.org/manual/en/4.5/advanced/extensions/getting_started.html), [platform-specific packages](https://docs.blender.org/manual/en/4.5/advanced/extensions/python_wheels.html), [extension CLI](https://docs.blender.org/manual/en/4.5/advanced/command_line/extension_arguments.html). Platform tags и split builds.
- **[R31] Apple distribution** — [Developer ID](https://developer.apple.com/developer-id/), [notarizing macOS software](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution), [common notarization issues](https://developer.apple.com/documentation/security/resolving-common-notarization-issues). Проверка подписей и notarization на fresh system.

### 16.1. Обязательный исследовательский spike перед фиксацией production algorithms

| Исследование | Сравниваемые варианты | Решение принимается по |
|---|---|---|
| Reduction | meshoptimizer modes, Decimate, constrained QEM | quality at fixed budget, time, memory, seam preservation |
| Repair | local robust patches, CGAL reference, OpenVDB/winding, ManifoldPlus, fTetWild | correct topology, portal/thin preservation, reconstruction fidelity |
| Surface extraction | VolumeToMesh, adaptive dual contouring, optional surface wrapping | sharp edges, manifold/geometry validity, RAM |
| Visibility | CPU ID raster, Embree sample rays, GPU ID/depth | missed visible regions, conservative false positives, throughput |
| UV | xatlas vs UVAtlas, custom parameterization only if needed | texel distortion, atlas utilization, seam count, packing time |
| Material caster | native UV raster + Embree vs Cycles selected-to-active | valid texel coverage, PBR/normal fidelity, time, portability |
| Compression | PNG/JPEG baseline, KTX2 ETC1S/UASTC, target GPU formats | decoded visual metrics, bytes, VRAM, loading/transcode time |
| CPU portability (M0) | Native Windows/MSVC and macOS/Apple Clang, scalar/SIMD, pinned dependencies | build/test pass, ABI, predicate robustness, package closure, license |
| GPU backend (после CPU baseline) | CPU vs CUDA/OptiX, Metal Compute/RT; Vulkan only R&D | actual bottleneck speedup incl. transfers, portability, complexity, memory, quality parity |
| Platform memory | discrete vs unified, tiling, memory pressure, allocation telemetry | peak and cancellation safety, no double counting |
| Packaging (M0/M8) | platform-specific ZIP, runtime libraries, clean installs and signing | native launch, offline CPU pipeline, no dev tools, correct dependency/permission/ABI |

Не выбирать «самую передовую» математическую модель по году публикации или популярности. Выбирать воспроизводимо лучший backend для конкретного класса входов. Современный коммерческий optimizer — это комбинация робастной геометрии, быстрых численных методов, качественного material transfer и независимой валидации; один алгоритм не заменяет остальные.

---

**Конечный результат проекта:** независимый SDK + CLI + Blender extension, который позволяет одним нажатием преобразовать сложный статический AI-ассет в проверенный набор редактируемых и игровых LOD с материалами, коллизиями, метаданными и измеримым отчётом. Система готова к автоматической обработке библиотеки модулей и целых построек, а не только к ручному использованию в Blender.
