"""Run three negative checks against a built v12 lab executable. No model is modified."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile


def run(binary, source, target):
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, target)]
    plan = dict(source_sha=hashes[0], target_sha=hashes[1], strategy="new", project=True, size=512)
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        for label, change, error in (
            ("memory", {"memory_mib": 1}, "process_memory_budget"),
            ("timeout", {"timeout_ms": 1}, "time_budget"),
            ("oversize", {"memory_mib": 513}, "invalid_resource_budget"),
        ):
            packet = root / (label + ".json")
            packet.write_text(json.dumps({**plan, **change}))
            stage = root / label
            result = subprocess.run([binary, "cast", source, target, packet, stage],
                                    capture_output=True, text=True, timeout=75)
            assert result.returncode == 2 and error in result.stderr
            assert not (stage / "candidate.glb").exists()
            print(label, error)
    assert hashes == [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, target)]


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
