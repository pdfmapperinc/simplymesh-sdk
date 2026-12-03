# Откуда берётся цвет одного texel

## Исходные данные и ревизии

Read-only Source строится из SceneAsset исходного GLB. В таблице keys.json ключ имеет поля snapshot (SHA-256 файла), node, mesh, primitive, triangle и ordered_wedges[3]. Дополнительно записываются material и локальная компонента смежности по топологическому ребру. Ревизией target служит SHA его входного GLB до unwrap. Внутренний Source хранит world-позиции трёх углов, ориентированную нормаль, длину минимального ребра и адрес исходного render wedge. Замена файла или порядка углов требует нового mapping. В лаборатории опубликованный GLB получает собственный SHA. Повторный instance имеет отдельные ключи. Для exact-атласа повторные instances разделяют image и локальные веса первой ноды, которые обращаются к соответствующему ключу конкретного instance. Spatial projection разрешена для одного instance данного mesh.

SDK Quality Surface предоставляет ограниченный ближайший запрос для метрик. Replay index поддерживает изменяемые грани при схлопывании. Для кастинга нужен read-only индекс с несколькими пересечениями луча, мировыми трансформациями, сохранёнными corner IDs и material context. Реализован отдельный Source с median-split AABB BVH и листьями до восьми граней. Проверка проекции на плоскость и рёбра даёт closest point. Запрос луча перебирает пересечения обеих полупрямых в локальном радиусе. Полный перебор в Python служит отдельным контролем. Face orientation получается из oriented cross в world space с поправкой знака determinant. Так отражение instance учитывается однократно.

## Политика соответствия

EXACT требует совпадения SHA двух файлов и ordered key. Новый atlas может использовать exact provenance при сохранённом порядке xatlas xref. Для другой сетки требуется разрешение на projection. В серии C дополнительно проверяется исходный manifest, хеш принятого LOD, предшествующие проверки и уменьшение количества граней. Каждый кандидат проектируется на геометрическую нормаль target в обе стороны до 0,30 длины его минимального мирового ребра. Принимаются совпадающие node/mesh/primitive/material и dot ≥ 0,85. Луч учитывает противоположные листы с dot < −0,7. Подходящее расстояние должно быть ≤ 0,80 расстояния до обратной стороны. Конкуренты на расстоянии в пределах 0,04 длины ребра ведут к отказу, кроме одинаковой точки на одном wedge-ребре. Соседние PROJECTED в одном target chart на разных компонентах источника получают AMBIGUOUS. Это ограниченные условия допуска для лаборатории. Семантическая истинность на произвольной AI-геометрии остаётся открытой.

## Бинарная карта

Для каждого материала сохраняется отдельный квадратный raster в row-major порядке, y вниз, центр (x+0,5, y+0,5). Один record занимает 56 байт little endian, формат Python struct `<4i6f4i`. Последовательно записаны target ID, source ID, chart, state, target w1/w2, source w1/w2, signed distance, normal dot, число гипотез, код причины, первая и альтернативная гипотезы. Таблицы ключей интерпретируют ID в рамках конкретной пары SHA. w0 = 1 − w1 − w2. Для принятого образца target position и normal восстанавливаются из его трёх world-углов и весов, material из face key. При пространственном соответствии сумма исходных углов с source weights воспроизводит target point + distance × target normal. Неиспользуемые source ID и гипотезы равны −1. Два поля гипотез в AMBIGUOUS предназначены для разбора причины. Нулевые веса/расстояния отказов не являются измерением соответствия.

| State | Значение |
|---|---|
| 0 | OUTSIDE_CHART |
| 1 | EXACT |
| 2 | PROJECTED |
| 3 | AMBIGUOUS |
| 4 | UNMAPPED |
| 5 | Padding за пределами измеренного interior |
| 6 | Повторное растровое покрытие |

Локальные reason codes расшифровывает cast.json. Число гипотез само по себе не служит вероятностью. Массивы из 8 материалов по 128² записей занимают до 7 MiB на диске, маски/записи обрабатываются последовательно по одному материалу. Полные карты остаются вне пакета ревью. [Выборка из реальных карт](map-samples.json)

## GLB и степень поддержки

Аудит на процедурном примере проследил два UV-набора, COLOR_0, NORMAL, TANGENT, POSITION, material slot, иерархию нод, sampler, transform, bytes изображения и surviving wedges при чтении, conservative repair, упрощении и повторном чтении. Получено 800 / 800 / 320 граней. Полные JSON material и sampler и байты изображения совпадают. SceneAsset владеет позициями топологии и углами vertex/wedge. Потоки UV, normals, tangents и colors адресуются через wedge. GLB envelope сохраняет дополнительные исходные семантические данные. Прежний WebP pass-through подтверждён отдельным регрессионным заданием. [Аудит](material-audit.json) · [SHA и штатные LOD](regressions.json)

Кастер принимает встроенные PNG/WebP и постоянный фактор, обычный static triangle mesh, OPAQUE и проверенный nearest MASK. Учитывает textureInfo.texCoord и override, scale → rotation → offset, верхний левый origin, REPEAT, CLAMP_TO_EDGE, MIRRORED_REPEAT. Расшифровка sRGB предшествует bilinear, alpha и factors линейны. Цвет угла конкретного wedge интерполируется с теми же barycentric weights. Новая lossless PNG содержит результирующий RGBA. Её активный binding использует UV0 с единичным фактором, нейтральным vertex color и без старого transform. Alpha mode, cutoff, doubleSided и остальные скалярные PBR-свойства сохраняются. Источник и исходные image payloads остаются доступны. [KHR_texture_transform](https://github.com/KhronosGroup/glTF/tree/main/extensions/2.0/Khronos/KHR_texture_transform) · [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)

Отказ вызывают BLEND, другие карты PBR, неизвестный texture extension, неподдерживаемые кодеки, mip/mixed filter, общая material slot у разных примитивов, отсутствие совместимых UV, неоднозначная projection и превышение бюджета. Конфигурации с цветовым менеджментом произвольных ICC-профилей, анимацией, меняющимися IDs сцены и general material graph находятся вне проверенного профиля. Tangent переносится как угловой атрибут, генерация нового tangent basis и normal casting отложены. Прототип не распространяет эти экспериментальные зависимости вместе с Blender Extension.
