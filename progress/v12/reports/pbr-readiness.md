# Контракт переноса PBR для рассмотрения после v12

Вход — проверенные source/target SHA, per-corner POS/NORMAL/UV, transform узлов, handedness системы, соответствие граней с доверенным источником. Для каждого textureInfo нужны отдельные texCoord, KHR_texture_transform, wrap/filter, factor/scale/strength и color space. Неподдерживаемая активная привязка даёт veto всего преобразования. Одобрение Base Color само по себе не распространяется на другие каналы.

**Tangent basis.** Сгенерировать MikkTSpace по конечным позициям, corner normals и выбранной UV до выпуска нового материала. Сохранять разрывы hard normals, швы и знак mirrored islands. После ортонормализации B = tangent.w × cross(N,T), при смене базиса учитывать orientation матрицы узла, inverse-transpose для нормали и determinant для handedness. Проверить известные оси и знак нормали на плоских, отражённых и отрицательно масштабированных примерах. Для вырожденной UV или конфликтующей tangent basis вернуть отказ. При разных transform/UV нормальной карты отдельно проверить производные tangent frame и соответствие рендереру. [MikkTSpace](https://github.com/mmikk/MikkTSpace) · [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)

**Две задачи нормалей.** Перенос существующей normal texture декодирует linear RGB из [0,1] в [-1,1], применяет normalTexture.scale к XY, нормализует, переводит через source TBN в общее пространство и проецирует в target TBN. Для запекания геометрических деталей нормаль берётся с согласованной high-poly поверхности при bounded ray и проверенной стороне. Нужны разные provenance, отчёты и тесты. Проверять angular error p95/p99/max, seam continuity и grazing-light render. Для отрицательных и неоднозначных попаданий сохранять запрет на заполнение.

| Канал | Представление и проверка |
|---|---|
| Base Color и alpha | sRGB для RGB, линейная alpha. Factors и vertex color применить один раз. Отдельный контроль coverage и порога MASK |
| Roughness / metallic | Линейные G/B с независимыми множителями. При упаковке сверять обе выборки по отдельности; постоянные каналы и fallback factors сохранять |
| Occlusion | Линейный R и strength. Перенос существующего сигнала требует подтверждённой UV. Расчёт нового AO — другая задача |
| Emissive | sRGB color и линейный factor. Учитывать emissive strength при поддержке расширения. Сравнить unlit сигнал и энергетику под фиксированным exposure |
| Общий texture set | Комбинировать каналы только при совместимости UV, sampler, разрешения, color space и material slots. Учитывать shared resources, mips, padding и стоимость уникальных sets |

До включения PBR нужны независимый рендер с вращающимся источником, аналитические mirrored/hard-edge cases, компактные реальные материалы и конечная проверка на обеих нативных платформах. В v12 выполнены Base Color, MASK и блокировка небезопасного повторного использования tangents. Результатов normal baking и измерений GPU/VRAM в этой итерации нет.
