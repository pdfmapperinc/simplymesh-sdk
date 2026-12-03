#!/bin/sh
# Run from the repository root. Keep the accepted v13 LOD0, its manifest and source snapshot together.
set -eu
original=${1:?path to the rock-3 source GLB}
lod=${2:?path to the previously verified rock-3 LOD0.glb}
result=${3:?new output directory}
mkdir "$result"
lab="$PWD/research/material"
py=${ASSETOPT_PYTHON:-"$PWD/.deps/research-py/bin/python"}
export PYTHONPATH="$lab:$lab/real:$lab/reliability"
export ASSETOPT_MATERIAL=${ASSETOPT_MATERIAL:-"$PWD/out/v14/build/material"}
export ASSETOPT_CLI=${ASSETOPT_CLI:-"$PWD/build/mac-arm64-cpu-release/assetopt"}
export ASSETOPT_BLENDER=${ASSETOPT_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}
"$py" - "$original" "$lod" <<'PY'
import hashlib,sys
from pathlib import Path
for path,expected in zip(sys.argv[1:],["3cbe5b5b97b3772b8696453ee1fcebe7f78551c518a42692fe4ea9fc2f0f6e4f","dcec7fc3b73a93232295bd71df0654acfa57bb5604b5a548ad3649c5fc015645"]):
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected,path
PY
for n in 512 1024 2048; do
  "$py" "$lab/density/measure.py" "$result/E-$n.json" "$py" "$lab/density/replay_job.py" "$original" "$lod" "$result/E-$n" "$n" new
done
mkdir "$result/reports" "$result/comparisons"
"$py" "$lab/density/diagnostics.py" "$original" "$lod" "$result/E-512/stage" "$result" "$result" "$ASSETOPT_MATERIAL"
for model in "$original" "$lod"; do
  name=LOD0
  if [ "$model" = "$original" ]; then name=original; fi
  "$py" "$lab/density/measure.py" "$result/repack-$name.json" "$py" "$lab/density/replay_job.py" "$original" "$model" "$result/repack-$name" 2048 lattice
done
"$py" "$lab/density/downsample.py" "$lod" "$original" "$result/repack-LOD0/cleanup" "$result/downsample"
