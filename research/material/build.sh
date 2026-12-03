#!/bin/sh
# Native research target. Paths and binary are independent of the release worker.
set -eu
lab=research/material
config=${1:-release}
out=${ASSETOPT_BUILD_DIR:-out/v11}
atlas_repo=.deps/material-v11/xatlas
atlas="$atlas_repo/source/xatlas"
test "$(git -C "$atlas_repo" rev-parse HEAD)" = f700c7790aaa030e794b52ba7791a05c085faf0c
test -z "$(git -C "$atlas_repo" status --porcelain -- source/xatlas)"
prefix="build/mac-arm64-cpu-$config"
case "$config" in
    release) set -- -O2 -DNDEBUG ;;
    debug) out="$out/debug"; set -- -O0 -g ;;
    sanitized) out="$out/sanitized"; set -- -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined ;;
    *) exit 2 ;;
esac
mkdir -p "$out"
cxx=${CXX:-c++}
"$cxx" -std=c++20 "$@" -fno-fast-math -ffp-contract=off -I"$atlas" -c "$atlas/xatlas.cpp" -o "$out/xatlas.o"
"$cxx" -std=c++20 "$@" -fno-fast-math -ffp-contract=off \
  -I"$atlas" -I.deps/feature-v9/eigen-5.0.1 -Isdk/include -Isdk/src/pipeline \
  -I"$prefix/vcpkg_installed/arm64-osx/include" -I/opt/homebrew/include \
  "$lab/main.cpp" "$lab/surface.cpp" "$lab/lattice.cpp" "$lab/color.cpp" "$lab/linear_maps.cpp" "$lab/bake.cpp" \
  sdk/src/pipeline/content_identity.cpp "$out/xatlas.o" "$prefix/libassetopt_core.a" \
  -L/opt/homebrew/lib -lpng -lwebp -o "$out/material"
