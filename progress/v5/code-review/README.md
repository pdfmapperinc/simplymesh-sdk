# Материалы для проверки

Базовый Git commit 57b918a, реализация 1e98f44dd99b8c860cc6c1c6dd43fd816e589126. Перечень файлов и два патча покрывают весь diff между ними. [Файлы](files.txt) · [Ядро и CMake](geometry.patch) · [Pipeline, Blender, схемы и тесты](pipeline-tests.patch)

В первом патче находятся обход BVH, классификатор, expansion predicates, восстановление идентичности seam, exact lineage и ограниченные свидетельства. Во втором находится обязательный вызов gate из общей ветки подготовки optimized и fallback, тесты отказов и повторяемый benchmark. Код guarded collapse в этой итерации сохраняет алгоритм v4.

Независимую проверку одной пары Scoop можно запустить из автономной копии папки командой `python3 -B code-review/check_scoop_witness.py`. Для этого достаточно Python 3 и шести извлечённых углов с authored IDs. [Проверка](check_scoop_witness.py) · [Неизменённый Fraction oracle](intersection_oracle.py) · [Числовое свидетельство](../reports/scoop-witness.json)
