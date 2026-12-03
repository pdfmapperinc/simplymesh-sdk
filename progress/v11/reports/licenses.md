# Зависимости проверенного macOS-стенда

| Компонент | Версия и лицензия | Где исполняется |
|---|---|---|
| xatlas | f700c7790aaa030e794b52ba7791a05c085faf0c, MIT. В исходном xatlas.cpp сохранены MIT notices thekla_atlas, NVIDIA и Fast-BVH | Компиляция одного C++ translation unit, стандартные потоки и системная C/C++ runtime. Generate/Pack, progress callback, xref. В бинарник Extension не входит |
| Eigen | 5.0.1, преимущественно MPL-2.0 с отдельными совместимыми notices. Использованы Geometry и SVD из локального архива v9. SHA-512 b337d3bc38440db190a8f1fbc4eabc0098e69fcc95bfba195fe039ffb942cae2a7f0153f3094f35fa26325750d1c62e20cccaf916a41f5c7f248ec5e5d30a942 | Header-only в исследовательском executable |
| libpng | 1.6.50, PNG Reference Library License v2 с историческими уведомлениями | Динамическая Homebrew libpng16, системная zlib (otool current 1.2.12) |
| libwebp | 1.6.0, BSD-3-Clause и upstream patent grant | Динамическая libwebp. Зависит от libsharpyuv того же выпуска. SDK вызывает decoder |
| SDK core | cgltf 1.15 MIT, meshoptimizer 1.3 MIT, nlohmann-json 3.12.0 MIT, существующий vcpkg baseline | Статический production core, без изменения манифеста |
| Evaluation | Python 3.9, NumPy 1.26.4 BSD, SciPy 1.13.1 BSD, trimesh 4.6.13 MIT, Pillow 11.3.0 MIT-CMU | Внешние тесты и рисунки. Blender/Cycles поставляется пользователем отдельным процессом |

Проверены upstream LICENSE, заголовок translation unit, локальные notices Homebrew, git revision и динамические зависимости рабочего бинарника. Условия распространения конкретного будущего пакета требуют собственной проверки компонентов и notices. Изменений лицензии SDK в v11 нет. [xatlas revision](https://github.com/jpcy/xatlas/tree/f700c7790aaa030e794b52ba7791a05c085faf0c) · [libpng](https://github.com/pnggroup/libpng/tree/v1.6.50) · [WebP](https://chromium.googlesource.com/webm/libwebp/+/refs/tags/v1.6.0/) · [Eigen](https://gitlab.com/libeigen/eigen/-/tree/5.0.1) · [EXT_texture_webp](https://github.com/KhronosGroup/glTF/tree/main/extensions/2.0/Vendor/EXT_texture_webp)
