#!/bin/sh
set -eu
lab=research/material
out=out/v11
atlas=.deps/material-v11/xatlas/source/xatlas
prefix=build/mac-arm64-cpu-release
mkdir -p "$out"
cxx=${CXX:-c++}
"$cxx" -std=c++20 -O2 -DNDEBUG -I"$atlas" -c "$atlas/xatlas.cpp" -o "$out/xatlas.o"
"$cxx" -std=c++20 -O2 -DNDEBUG -fno-fast-math -ffp-contract=off \
  -I"$atlas" -I.deps/feature-v9/eigen-5.0.1 -Isdk/include -Isdk/src/pipeline \
  -I"$prefix/vcpkg_installed/arm64-osx/include" -I/opt/homebrew/include \
  "$lab/main.cpp" "$lab/surface.cpp" "$lab/color.cpp" "$lab/bake.cpp" \
  sdk/src/pipeline/content_identity.cpp "$out/xatlas.o" "$prefix/libassetopt_core.a" \
  -L/opt/homebrew/lib -lpng -lwebp -o "$out/material"
