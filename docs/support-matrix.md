# Матрица разработки и проверки

Дата проверки 2 декабря 2026 года. Проверена версия прототипа 0.3.0. Рабочий стенд Apple M2 Max, 32 GiB, macOS 15.6.1 ARM64. Xcode 26.3 (17C529), Apple Clang 17.0.0, macOS SDK 26.2, CMake 4.5.1, Ninja 1.13.2, Git 2.50.1, системный Python 3.9.6. В Blender 5.2.0 LTS встроен Python 3.13.13.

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

Для 0.3.0 пройдены по три CTest в Release, Debug и ASan/UBSan. Установочный ZIP прошёл фоновый тест и модальный Optimize Asset с отменой активного renderer на обеих указанных версиях Blender. WebP-регрессия прошла на Cycles CPU 5.2. GPU backend, чистая macOS 14 и Windows имеют статус NOT_TESTED. [Отчёт v3](../progress/v3/progress-v3.md)
