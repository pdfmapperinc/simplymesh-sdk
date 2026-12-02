#!/bin/sh
# Run from the repository root on the native macOS ARM64 test host.
set -eu
dest=${1:-out/v6/release}
logs=${2:-progress/v6/logs}
blender=/Applications/Blender.app/Contents/MacOS/Blender
cli=build/mac-arm64-cpu-release/assetopt
worker=build/mac-arm64-cpu-release/assetopt_worker
scoop='Test AI glb models/Low level/Scoop/meshy-2026-11-30T16-09-31-033Z.glb'
fish='Test AI glb models/Medium level/fish-drying rack/meshy-2026-11-30T16-07-50-775Z.glb'
mkdir -p "$dest" "$logs"
render() {
    model=$1
    label=$2
    expected=$3
    shift 3
    code=0
    python3 tools/run_visual_job.py --worker "$worker" --blender "$blender" "$model" --out "$dest/$label" "$@" > "$logs/release-$label.jsonl" || code=$?
    test "$code" = "$expected"
}
render "$scoop" independent 2 --levels 2
render "$scoop" staged 2 --levels 2 --lod-strategy staged
python3 tests/staged_package.py "$cli" "$dest/staged" >"$logs/release-staged-validation.log"
for policy in map-only guard-only; do
    render "$scoop" "$policy" 4 --levels 1 --collapse-policy "$policy"
done
render "$scoop" halo 2 --levels 1 --collapse-policy halo
python3 - "$dest/shell.glb" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'tests')
from intersections_test import folded
folded(Path(sys.argv[1]),20,.00025)
PY
"$cli"_replay_tests "$dest/shell.glb" >"$logs/release-shell-paired.log"
render "$dest/shell.glb" shell 2 --levels 1
python3 tests/visual_regression.py --worker "$worker" --blender "$blender" --out "$dest/webp" >"$logs/release-webp.log"
render "$fish" fish 4 --levels 1
