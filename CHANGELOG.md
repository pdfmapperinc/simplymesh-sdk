# История изменений SDK

Техническая история, исходные задачи, измерения и подтверждения находятся в [архиве отчётов](PROGRESS.md). Нумерация выпусков SDK и отчётов независима.

## Unreleased

- Перенесены отчёты 0.1.0 и 0.2.0 в версионированный архив, добавлены правила ревью, актуальный реестр проблем и индекс решений.

## 0.4.0 — 2026-12-02

- Подготовка, ранжирование и ограниченный перебор GLB до финальной проверки. Проверенный резервный LOD0 импортируется с предупреждением.
- Candidate ID и SHA-256 закрепляют принятый файл. Manifest и report получили версию 3.0.
- Scoop и WebP сохранили побайтово идентичные LOD0. Fish получил подтверждённый LOD0 с сокращением 9,35%. [Отчёт v4](progress/v4/progress-v4.md)

## 0.3.0 — 2026-12-02

- Диагностика восьми стадий связывает source, raw meshoptimizer indices, topology и decoded GLB. Для position-only поверхностей добавлены ограниченные локальные схлопывания с link-проверкой.
- Optimize Asset запускает в фоне Cycles, делает bounded retry и использует holdout для проверки выдаваемого GLB. Контракты manifest/report/events получили версию 2.0.
- Scoop сократился до 19 210 треугольников и 194 156 байт. На Fish финальный визуальный контроль отклонил LOD0. [Отчёт v3](progress/v3/progress-v3.md)

## 0.2.0 — 2026-12-02

- Добавлены Mesh Analysis P02, консервативная часть Mesh Repair P03, provenance и карта изменений.
- LOD строятся от repaired reference. Введены adaptive locks, явный fallback и отказ при отсутствии пригодного LOD0.
- Добавлен отдельный визуальный QA на Cycles CPU с фиксированными видами и holdout.
- Добавлены KHR_texture_transform и EXT_texture_webp для поддержанного GLB. Проверена компактная фикстура.
- Для Scoop проверены четыре принятых LOD. Выполнен один пилот Medium Level. Windows runtime остаётся неподтверждённым. [Progress Report v2](progress/v2/progress-v2.md)

## 0.1.0 — 2026-12-02

- Создан независимый CPU Core C++20, GLB roundtrip, CLI и worker. Добавлены четыре отдельных LOD и геометрическая QA.
- Проверен пакет macOS ARM64 для Blender 4.5.17 и 5.2.0 LTS. Настроена native CI для Windows x64.
- Проверены 12 Meshy GLB и выполнено сравнение с Blender Decimate. [Progress Report v1](progress/v1/progress-v1.md)
