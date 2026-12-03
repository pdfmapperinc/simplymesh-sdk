"""Record the external Decimate result even when the material or interchange profile changes."""

import json, os
from pathlib import Path
import subprocess, sys
from run import ROOT, digest, views, cost, save

sys.path.insert(0, str(ROOT / "tools"))
from asset_corpus import MODELS


def main(dest, binary, name):
    dest.mkdir(parents=True, exist_ok=False)
    src = MODELS / (name + ".glb")
    original = digest(src)
    assert (
        original
        == json.loads((ROOT / "progress/v17/reports/source-before.json").read_text())[
            "Models/" + src.name
        ]
    )
    gen = dest / "blender"
    with (dest / "blender.log").open("w") as stream:
        subprocess.run(
            [
                os.environ.get(
                    "ASSETOPT_BLENDER",
                    "/Applications/Blender.app/Contents/MacOS/Blender",
                ),
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                Path(__file__).with_name("decimate_external.py"),
                "--",
                src,
                gen,
            ],
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=180,
        )
    candidate = gen / "candidate.glb"
    before = cost(src)
    after = cost(candidate)
    qa = subprocess.run(
        [binary, "verify", src, candidate], capture_output=True, timeout=180
    )
    visual, secs = views(src, candidate, dest / "visual")
    result = dict(
        source_sha=original,
        sha=digest(candidate),
        before=before,
        after=after,
        blender=json.loads((gen / "blender.json").read_text()),
        global_qa=json.loads(qa.stdout) if not qa.returncode else None,
        decoder_reason=qa.stderr.decode().strip(),
        views=visual,
        visual_seconds=secs,
        bindings_equal=all(
            before[k] == after[k]
            for k in ("active_image_sha", "materials", "textures", "samplers")
        ),
    )
    assert digest(src) == original
    save(dest / "result.json", result)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
