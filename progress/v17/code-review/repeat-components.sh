#!/bin/sh
# Run from the repository root. Build products go into a fresh local directory.
set -eu
export VCPKG_ROOT="${VCPKG_ROOT:-$PWD/.deps/vcpkg}"
export TEST_ASSET_ROOT="${TEST_ASSET_ROOT:-$PWD/3D Models For Tests}"
export ASSETOPT_BLENDER="${ASSETOPT_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
export ASSETOPT_CLI="$PWD/build/mac-arm64-cpu-release/assetopt"
py="${RESEARCH_PYTHON:-$PWD/.deps/research-py/bin/python}"
mkdir -p out
export V17_WORK="$(mktemp -d "$PWD/out/v17-repeat.XXXXXX")"
export ASSETOPT_STUDY="$V17_WORK"
export V16_WORK="$V17_WORK/placement-regress"
export PYTHONPATH="$PWD/tests${PYTHONPATH:+:$PYTHONPATH}"
echo "$V17_WORK"
cmake --preset mac-arm64-cpu-release
cmake --build --preset mac-arm64-cpu-release
ctest --preset mac-arm64-cpu-release --output-on-failure
cmake -S research/components -B "$V17_WORK/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  "-DCMAKE_PREFIX_PATH=$PWD/build/mac-arm64-cpu-release/vcpkg_installed/arm64-osx"
cmake --build "$V17_WORK/build" --target component_study placement baselines finding_cost
bin="$V17_WORK/build/component_study"
export V16_PLACEMENT="$V17_WORK/build/placement_study/placement"
export V16_BASELINES="$V17_WORK/build/placement_study/baseline_study/baselines"
"$py" research/components/smoke.py "$bin"
"$py" research/adaptive_geometry/fixtures16.py
sphere="$(PYTHONPATH="$PWD/research/adaptive_geometry:$PYTHONPATH" "$py" -c 'from bench import source; print(source("sphere"))')"
"$V16_PLACEMENT" update "$sphere" "$V17_WORK/sphere.glb" 0.5 "$V17_WORK/sphere.json"
"$py" research/components/series.py "$V17_WORK/full" "$bin" "$V17_WORK/sphere.glb"
"$py" research/components/controls.py "$V17_WORK/controls" "$bin" "$TEST_ASSET_ROOT/Models/buterfly.glb"
"$V17_WORK/build/finding_cost" "$TEST_ASSET_ROOT/Models/metla.glb" >"$V17_WORK/memory.json"
"$py" research/adaptive_geometry/bench.py sphere,ellipsoid,curvature update 50
meter=research/material/density/measure.py
lab=research/components
mkdir -p "$V17_WORK/baseline-timed" "$V17_WORK/classify"
for name in cargo buterfly pet_bed mauser; do
  src="$TEST_ASSET_ROOT/Models/$name.glb"
  "$py" "$meter" "$V17_WORK/classify/$name-rss.json" "$py" "$lab/run.py" "$bin" inspect "$src" "$V17_WORK/classify/$name"
  V16_WORK="$V17_WORK/baselines" "$py" research/adaptive_geometry/bench.py "$name" sdk,decimate 50
  for mode in sdk decimate; do
    d="$V17_WORK/baseline-timed/$name-$mode"
    V16_WORK="$d" "$py" "$meter" "$d-rss.json" "$py" research/adaptive_geometry/bench.py "$name" "$mode" 50
  done
done
for name in buterfly mauser; do
  "$py" "$meter" "$V17_WORK/$name-external-resource.json" "$py" "$lab/external_qa.py" "$V17_WORK/$name-external" "$bin" "$name"
done
echo "$V17_WORK/full/buterfly/decision.json"
