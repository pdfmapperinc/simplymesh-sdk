#!/bin/sh
set -eu
: "${V17_WORK:?Set V17_WORK to a fresh absolute output directory}"
export ASSETOPT_STUDY="$V17_WORK"
export ASSETOPT_BLENDER="${ASSETOPT_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
export ASSETOPT_CLI="${ASSETOPT_CLI:-$PWD/build/mac-arm64-cpu-release/assetopt}"
export ASSETOPT_MATERIAL="${ASSETOPT_MATERIAL:-$PWD/out/v14/build/material}"
py="${RESEARCH_PYTHON:-$PWD/.deps/research-py/bin/python}"
mkdir -p "$V17_WORK"
export PYTHONPATH="$PWD/research/material:$PWD/research/material/real:$PWD/research/material/reliability"
"$py" research/geometry_benchmark/sdk_jobs.py ai
"$py" tests/staged_package.py "$ASSETOPT_CLI" "$V17_WORK/ai/Scoop/staged"
build/mac-arm64-cpu-release/assetopt_replay_tests out/v6/release/shell.glb
"$py" tests/visual_regression.py --worker build/mac-arm64-cpu-release/assetopt_worker \
    --blender "$ASSETOPT_BLENDER" --out "$V17_WORK/regress/webp"
"$py" - "$V17_WORK" <<'PY'
from pathlib import Path
import sys
from study import one
w = Path(sys.argv[1])
q = w / "regress/webp/result"
d = w / "variants/projected512"
d.parent.mkdir(exist_ok=True)
one(w/"regress/webp/webp.glb", q/"LOD0.glb", d, "new", 512, True, q)
PY
"$py" research/material/reliability/cleanup.py "$V17_WORK"
src="$V17_WORK/ai/rock-3/independent/source_original.glb"
for target in source_original LOD0; do
  "$py" research/material/density/replay_job.py "$src" "$V17_WORK/ai/rock-3/independent/$target.glb" \
    "$V17_WORK/repack-$target" 2048 lattice || exit 1
done
"$py" research/material/pbr/controls.py "$V17_WORK/pbr-dev"
"$py" research/material/pbr/controls.py "$V17_WORK/pbr-validation" --holdout
"$py" research/material/pbr/cleanup_test.py "$V17_WORK"
"$py" research/material/reliability/walls.py "$V17_WORK"
"$py" tools/test_extension.py "$ASSETOPT_BLENDER" out/dist/assetopt-0.6.0-macos_arm64.zip
"$py" tools/test_extension.py "$ASSETOPT_BLENDER" out/dist/assetopt-0.6.0-macos_arm64.zip --gui
