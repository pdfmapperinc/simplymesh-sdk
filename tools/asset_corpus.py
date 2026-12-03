"""Read-only paths for owner-provided assets. Synthetic tests have no corpus dependency."""

import hashlib
import json
import os
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("TEST_ASSET_ROOT", PROJECT / "3D Models For Tests")).expanduser().resolve()
LEVELS = ROOT / "AI Models by Levels"
TEXTURES = ROOT / "AI Tetures models"
MODELS = ROOT / "Models"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def historical(name):
    old = json.loads((PROJECT / "progress/v15/reports/source-identities.json").read_text())
    sealed = json.loads((PROJECT / "progress/v7/reports/regression-sha.json").read_text())
    if name in ("Scoop", "fish"):
        directory = LEVELS / ("Low level/Scoop" if name == "Scoop" else "Medium level/fish-drying rack")
        expected = sealed[name.lower()]
    else:
        folder = {"rock-3": "rock - 3", "bottle-3": "bottle - 3"}[name]
        expected = next(r["before"] for r in old if Path(r["path"]).parent.name == folder)
        directory = TEXTURES / folder
    files = sorted(f for f in directory.glob("*") if f.suffix.casefold() == ".glb")
    for f in files:
        if sha256(f) == expected:
            return f
    for f in sorted(directory.parent.rglob("*")):
        if f not in files and f.is_file() and f.suffix.casefold() == ".glb" and sha256(f) == expected:
            return f
    raise ValueError(f"{'INPUT_CHANGED' if files else 'BLOCKED'}: {directory}, expected {expected}")


if __name__ == "__main__":
    print(historical(sys.argv[1]))
