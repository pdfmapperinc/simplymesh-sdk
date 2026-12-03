"""Portable fresh-path, boundary, payload and immutable-input smoke for the native research target."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from fixture import grid


def run(exe):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "\u041f\u0443\u0442\u044c with spaces"
        root.mkdir()
        source = root / "\u0441\u0435\u0442\u043a\u0430.glb"
        grid(source, size=16)
        h = hashlib.sha256(source.read_bytes()).hexdigest()

        def call(*args):
            p = subprocess.run(
                [exe, *args], check=True, capture_output=True, timeout=90
            )
            return json.loads(p.stdout)

        result = call("inspect", source)
        assert result["scan"]["complete"] and result["parts"][0]["boundary_edges"] > 0
        out = root / "new copy.glb"
        q = call("passthrough", source, out)
        assert q["global"]["passed"] and q["exact_assembled_readback"]
        assert (
            subprocess.run(
                [exe, "passthrough", source, source], capture_output=True
            ).returncode
            != 0
        )
        assert (
            hashlib.sha256(source.read_bytes()).hexdigest()
            == h
            == hashlib.sha256(out.read_bytes()).hexdigest()
        )
        print(
            "Component smoke passed: Unicode paths, boundary inventory, readback, original identity, overwrite refusal."
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
