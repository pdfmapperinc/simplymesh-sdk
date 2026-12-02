"""Drive the actual worker with deterministic visual responses at the IPC boundary."""
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fixture import decode_glb, encode_glb, grid, position_mesh

SELECTION = ["front", "rear", "left", "right", "above", "below"]
FINAL = ["diagonal", "lower-diagonal"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def response(request, accepted):
    final = request["phase"] == "final"
    rows = [{"view": name, "holdout": final, "reference_pixels": 8000,
             "lost_pixels": 0 if accepted else 1000, "gained_pixels": 0,
             "iou": 1 if accepted else .875, "masked_rgb_mae_linear": 0,
             "new_enclosed_background_pixels": 0} for name in (FINAL if final else SELECTION)]
    result = {key: request[key] for key in ("id", "candidate_id", "sha256", "protocol", "phase", "lod", "size")}
    result["comparisons"] = {key: {"views": rows} for key in
                             ("original_repaired", "repaired_candidate", "original_candidate")}
    result["renderer"] = "test double"
    return result


def run_job(root, worker, source, mode, exit_code, levels=1):
    out = root/mode
    channel = root/(mode+"-channel")
    channel.mkdir()
    requests = []
    original_digest = digest(source)
    with subprocess.Popen([worker, "optimize", source, "--out", out, "--levels", str(levels),
                           "--visual-channel", channel, "--visual-timeout", "10"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
        try:
            deadline = time.monotonic() + 35
            while p.poll() is None and time.monotonic() < deadline:
                sequence = len(requests)+1
                path = channel/f"request-{sequence}.json"
                if not path.exists():
                    time.sleep(.015)
                    continue
                req = json.loads(path.read_text())
                requests.append(req)
                candidate = Path(req["candidate"])
                assert digest(candidate) == req["sha256"]
                assert req["protocol"] == 2
                fallback = "plan-" not in req["candidate_id"]
                first = req["candidate_id"] == requests[0]["candidate_id"]
                result = response(req, not (mode == "all-rejected" or (mode.startswith("fallback") and not fallback)
                    or (mode == "alternative" and first and req["phase"] == "final")))
                if mode in {"swap-evidence", "during-final"} and req["phase"] == "final":
                    # Change a coordinate in place. The second GLB has the same indices,
                    # byte count, and triangle count as the verified candidate.
                    doc, binary = decode_glb(candidate)
                    accessor = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
                    offset = doc["bufferViews"][accessor["bufferView"]].get("byteOffset", 0)
                    binary = bytearray(binary)
                    binary[offset] ^= 1
                    alternate = root/"equal-size.glb"
                    alternate.write_bytes(encode_glb(doc, binary))
                    assert candidate.stat().st_size == alternate.stat().st_size
                    assert digest(alternate) != req["sha256"]
                    if mode == "swap-evidence":
                        result["sha256"] = digest(alternate)
                    else:
                        candidate.write_bytes(alternate.read_bytes())
                if mode == "unavailable":
                    (channel/"unavailable").touch()
                    (channel/"stopped").touch()
                    continue
                staged = channel/"response.tmp"
                staged.write_text(json.dumps(result))
                staged.replace(channel/f"response-{sequence}.json")
            stdout, stderr = p.communicate(timeout=3)
        finally:
            if p.poll() is None:
                p.kill()
        assert p.returncode == exit_code, (mode, p.returncode, stdout, stderr)
    assert digest(source) == original_digest
    return out, json.loads((out/"report.json").read_text()), requests


def main(root, cli, worker):
    source = root/"checker.glb"
    grid(source, size=32, curvature=.025)
    out, report, requests = run_job(root, worker, source, "alternative", 2)
    attempts = report["lod_candidates"][0]["visual_attempts"]
    assert [v["check"]["status"] for v in attempts] == ["passed","rejected","passed","passed"]
    ranked = report["lod_candidates"][0]["ranked_candidates"]
    assert [req["candidate_id"] for req in requests[::2]] == [v["candidate_id"] for v in ranked[:2]]
    assert report["accepted_lods"][0]["sha256"] == requests[-1]["sha256"] == digest(out/"LOD0.glb")
    assert set(p.name for p in out.glob("LOD*.glb")) == {"LOD0.glb"}
    assert subprocess.run([cli,"validate",out/"manifest.json"], capture_output=True).returncode == 0
    published = out/"LOD0.glb"
    data = bytearray(published.read_bytes())
    data[-1] ^= 1
    published.write_bytes(data)
    assert subprocess.run([cli,"validate",out/"manifest.json"], capture_output=True).returncode == 3

    for mode, kind in [("fallback", "original_compatible"), ("fallback-repaired","repaired_reference")]:
        fixture = source
        if kind == "repaired_reference":
            fixture = root/"repair.glb"
            grid(fixture, size=32, curvature=.025, defective=True)
        out, report, requests = run_job(root, worker, fixture, mode, 2, levels=4)
        lod, = report["accepted_lods"]
        assert lod["fallback"] and lod["verification"] == "sampled_visual" and lod["kind"] == kind
        assert bool(lod["triangle_reduction_fraction"]) == (kind == "repaired_reference")
        assert len(report["lod_candidates"]) == 1
        assert subprocess.run([cli,"validate",out/"manifest.json"], capture_output=True).returncode == 0

    for mode in ("all-rejected", "unavailable", "swap-evidence", "during-final"):
        out, report, requests = run_job(root, worker, source, mode, 4)
        assert report["accepted_lods"] == [] and not list(out.glob("LOD*.glb"))
        if mode == "unavailable":
            assert len(requests) == 1
            assert report["lod_candidates"][0]["visual_attempts"][0]["check"]["reason"] == "renderer_unavailable"
        if mode != "all-rejected":
            assert len(requests) in (1,2)
            assert report["lod_candidates"][0]["reason"] == "VISUAL_PROVIDER_ERROR"

    dirty = root/"nonmanifold.glb"
    position_mesh(dirty, [(0,0,0),(1,0,0),(0,1,0),(0,-1,0),(0,0,1)], [(0,1,2),(1,0,3),(0,1,4)])
    out, report, requests = run_job(root, worker, dirty, "residual-defects", 4)
    assert not requests and not report["accepted_lods"]
    assert all(c["status"] == "residual_topology_defects" for c in report["lod_candidates"][0]["fallback_checks"])

    # Same count and close ratios on discrete topology cannot create additional package entries.
    tiny = root/"tiny.glb"
    grid(tiny,size=1)
    out, report, requests = run_job(root, worker, tiny, "tiny-only", 2, levels=4)
    assert len(report["accepted_lods"]) == 1 and len(requests) == 2
    print("bounded alternative, fallback kinds, fault and identity checks, source integrity")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="assetopt-v4-") as temporary:
        main(Path(temporary), *(Path(arg).resolve() for arg in sys.argv[1:]))
