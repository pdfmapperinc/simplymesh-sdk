#!/bin/sh
# Repeat the verified macOS CPU path in fresh output folders.
set -eu
work=${1:-out/v8/regress}
logs=${2:-out/v8/regression-logs}
mkdir -p "$work" "$logs"
cli=build/mac-arm64-cpu-release/assetopt
worker=build/mac-arm64-cpu-release/assetopt_worker
blender=/Applications/Blender.app/Contents/MacOS/Blender
scoop='Test AI glb models/Low level/Scoop/meshy-2026-11-30T16-09-31-033Z.glb'
for mode in independent staged; do
    status=0
    python3 tools/run_visual_job.py --worker "$worker" --blender "$blender" "$scoop" --out "$work/$mode" --levels 2 --lod-strategy "$mode" >"$logs/$mode.jsonl" || status=$?
    test "$status" = 2
done
python3 tests/staged_package.py "$cli" "$work/staged" >"$logs/lineage.log"
python3 tests/visual_regression.py --worker "$worker" --blender "$blender" --out "$work/webp" >"$logs/webp.log"
build/mac-arm64-cpu-release/assetopt_replay_tests out/v6/release/shell.glb >"$logs/shell.log"
python3 tools/test_extension.py "$blender" out/dist/assetopt-0.6.0-macos_arm64.zip >"$logs/blender-background.log"
python3 tools/test_extension.py "$blender" out/dist/assetopt-0.6.0-macos_arm64.zip --gui >"$logs/blender-gui.log"
for config in release debug sanitized; do
    cmake --build "build/mac-arm64-cpu-$config" >"$logs/$config-build.log"
    ctest --test-dir "build/mac-arm64-cpu-$config" --output-on-failure >"$logs/$config-ctest.log"
done
