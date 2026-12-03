# Матрица разработки и проверки

Дата проверки 3 декабря 2026 года. Проверена версия прототипа 0.6.0. Рабочий стенд Apple M2 Max, 32 GiB, macOS 15.6.1 ARM64. Xcode 26.3 (17C529), Apple Clang 17.0.0, macOS SDK 26.2, CMake 4.5.1, Ninja 1.13.2, Git 2.50.1, системный Python 3.9.6. В Blender 5.2.0 LTS встроен Python 3.13.13.

| Платформа | Конфигурация | Статус |
|---|---|---|
| macOS 15.6.1 ARM64 | Debug и Release, CMake/Ninja, Apple Clang | Нативная сборка и CTest фактически выполнены |
| macOS 14.0 ARM64 | Deployment target основного проекта и зависимостей vcpkg | Записан в бинарнике. Запуск на macOS 14 ещё не проверен |
| Blender 4.5.17 LTS ARM64 | Официальный образ, проверенный SHA-256 | Локальная установка ZIP в изолированный профиль, GLB → worker → импорт и отмена, включая модальный оператор в окне |
| Blender 5.2.0 LTS ARM64 | Установленный Blender | Та же фоновая проверка и фактический модальный оператор с отменой в окне |
| Windows x64 | MSVC 2022, Ninja, `x64-windows-static` | Пресеты и GitHub Actions готовы. Нативный запуск ещё не выполнен |
| Linux x64 | После v1 | В текущей матрице отсутствует |

### Зависимости

`vcpkg.json` фиксирует baseline `9eec002df1cd109f8f104cd966a763daf9751489` и версии cgltf 1.15, meshoptimizer 1.3 и nlohmann-json 3.12.0#2. Хостовые порты сборки разрешаются из того же baseline. `otool -L` для worker показывает системные `libc++` и `libSystem`. Проверка локальной подписи через `codesign --verify` прошла. Пакет предназначен для локальной разработки. Подпись для распространения, notarization, чистая машина Windows и минимальная macOS остаются открытыми.

В 0.6.0 проверены Release, Debug и ASan/UBSan, включая новый тест BVH и сравнение на двуслойной поверхности. ZIP устанавливался в изолированные профили Blender 4.5.17 и 5.2.0. Проверены отдельный worker, Cycles CPU, модальный импорт и отмена. Windows, чистая macOS 14 и GPU — NOT_TESTED. [Отчёт v6](../progress/v6/progress-v6.md)

### Исследование P04, отчёт v7

CGAL 6.2.1, отдельный C++ probe, анализ Python и аудит на исходном ядре исполнены на macOS 15.6.1 ARM64. На этом же Mac прошли Release, Debug, ASan/UBSan и регрессии Blender 4.5.17 / 5.2.0 с прежним ZIP 0.6.0. Windows x64 для SDK и исследования — NOT_TESTED. [Измерения и журналы](../progress/v7/progress-v7.md)

Лаборатория v8 с нативным аудитором и локальным fit проверена на macOS 15.6.1 ARM64. Повторены три конфигурации SDK и Blender 4.5.17 / 5.2.0 GUI и background. Windows x64 NOT_TESTED. [Отчёт v8](../progress/v8/progress-v8.md)

Лаборатория v9 с CGAL 6.2.1 и Eigen 5.0.1 проверена на macOS 15.6.1 ARM64. Release, Debug, ASan/UBSan прошли по 6/6. Расширение SDK 0.6.0 прошло background и GUI в Blender 4.5.17 LTS и 5.2.0. Windows x64 для v9 — NOT_TESTED. [Отчёт v9](../progress/v9/progress-v9.md)

Стенд v10 с libigl 2.6.0 и Eigen 5.0.1 фактически собран и запущен на macOS ARM64 15.6.1. Перепроверены три конфигурации SDK 0.6.0 и Blender 4.5.17/5.2.0, GUI и background. Windows x64 — NOT_TESTED. [v10](../progress/v10/progress-v10.md)

**v11.** Исследовательский CPU executable с xatlas, Eigen, libpng и libwebp собран на macOS 15.6.1 ARM64. Проверены native Release, Debug и ASan/UBSan и предыдущий ZIP в Blender 4.5.17/5.2.0. Windows x64, чистая macOS 14 и GPU — NOT_TESTED. [Платформы и пределы](../progress/v11/progress-v11.md)

В v12 на том же Mac прошли CMake/Ninja Release лаборатории, Debug и ASan/UBSan, SDK CTest 6/6 в каждой из трёх конфигураций, Blender 4.5.17/5.2.0 GUI/background и unlit-контроли. После унификации FP-флагов xatlas четыре сборки кастера дали идентичный GLB. Переносимые пути CMake и ветвь Windows для peak working set ожидают нативной проверки. [Протокол v12](../progress/v12/progress-v12.md)

### Проверка лаборатории материалов v13

На текущем Mac прошли 6/6 CTest в Release, Debug и ASan/UBSan, тесты существующего пакета в фоне и GUI Blender 4.5.17/5.2.0, реальный пилот и три новых ORM holdout. Независимый GLTFLoader Three.js r180 работал в Chrome с программным WebGL2. Windows x64, реальный ORM, GPU backend и VRAM NOT_TESTED. [Отчёт v13](../progress/v13/progress-v13.md)

### Проверка v14

macOS 15.6.1 ARM64 — Release, Debug, ASan/UBSan SDK по 6/6, отдельный native material cast в каждой сборке, background и GUI Blender 4.5.17 и 5.2.0. Третий glTF renderer — Babylon.js 8.38.0 в Chrome/SwiftShader. Лабораторное покрытие Base Color до 2048² и linear ORM до 128². Для Windows x64 нативная проверка по-прежнему NOT_TESTED. [Журнал платформ](../progress/v14/progress-v14.md)

### Проверка v15

macOS 15.6.1 ARM64, M2 Max. Проверены Release, Debug и ASan/UBSan (6/6 в каждой), Blender 4.5.17 и 5.2.0 в GUI и background. Сравнительный стенд с Decimate и meshoptimizer работал на CPU, повторены 36 отдельных заданий с замером дерева процессов. Валидация профессиональных clean GLB — BLOCKED, Windows x64 — NOT_TESTED. [Результаты](../progress/v15/progress-v15.md)

### Проверка v16

SDK 0.6.0. На macOS 15.6.1 ARM64 прошли Release, Debug и ASan/UBSan по 6/6, тесты расширения в GUI и background на Blender 4.5.17 и 5.2.0. Внешний `placement` собран и проверен на сфере в трёх конфигурациях. Blender 5.2 выполнил исследовательский статический FBX roundtrip на fixture и обнаружил rig у robot.FBX. Native FBX, Windows x64 и GPU для этой серии — NOT_TESTED. [Журналы v16](../progress/v16/logs/) · [FBX](../progress/v16/reports/fbx-workflow.md)

### Исследовательский профиль v17

| Платформа / вход | Подтверждение |
|---|---|
| macOS ARM64 Release, Debug, ASan+UBSan | Нативные сборки, 6/6 CTest в каждой конфигурации, компонентный smoke и идентичный GLB buterfly |
| Blender 4.5.17 и 5.2.0 | Штатный Extension 0.6.0 прошёл background и GUI. Выбор по компонентам выполнялся отдельным процессом |
| Один статический mesh instance, скалярный KHR_materials_specular | В lab проверены source passthrough и селективное изменение buterfly, включая WebP. Текстурированные specular и изменённый tangent frame вне подтверждённого профиля |
| Windows x64 CPU | READY_TO_TEST. Добавлены сборка research target и Unicode smoke в CI. Нативный результат NOT_TESTED |

[Нативная инструкция Windows](windows-first-run.md) · [Измерения, отказы и границы применимости](../progress/v17/progress-v17.md)
