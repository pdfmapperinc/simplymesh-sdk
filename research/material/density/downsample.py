"""After lattice acceptance, test one cheaper Base Color size on the same normalized UVs."""

from pathlib import Path
import sys
import numpy as np
from analyze import effective
from oracle import Raw, read, save, digest, linear, encode
from fixtures import decode_glb, save as write, view, png_bytes
from check import metrics
from real.assessment import PROBES, reviewed_render
from reliability.cleanup import cost


def run(source, reference, parent, folder):
    folder.mkdir()
    entry = read(parent / "accepted.json")
    f = parent / "verified.glb"
    assert entry["sha"] == digest(f)
    a = Raw(f)
    _, _, im = effective(a)
    pic = a.image(im)[0]
    n = len(pic) // 2
    out = np.empty((n, n, 4), np.uint8)
    lut = linear(np.arange(256) / 255)
    for y in range(0, n, 16):
        band = pic[2 * y : 2 * y + 32].reshape(16, 2, n, 2, 4)
        out[y : y + 16, :, :3] = encode(lut[band[:, :, :, :, :3]].mean((1, 3)))
        out[y : y + 16, :, 3] = np.rint(band[:, :, :, :, 3].mean((1, 3)))
    d, b = decode_glb(f)
    b = bytearray(b)
    d["images"][im]["bufferView"] = view(d, b, png_bytes(out))
    temp = folder / "diagnostic-1024.glb"
    write(temp, d, b)
    from reliability.cleanup import compact

    final = folder / "compact-1024.glb"
    compact(temp, final)
    model = Raw(source)
    small = Raw(final)
    faces = len(model.primitive(0, 0)[0])
    ids = np.repeat(np.arange(faces), 7)
    weights = np.tile(PROBES, (faces, 1))
    err = metrics(abs(small.color(0, 0, ids, weights)[:, :3] - model.color(0, 0, ids, weights)[:, :3]))
    save(
        folder / "result.json",
        dict(
            rgb=err,
            cost=cost(final),
            visual=reviewed_render(reference, final, folder / "render"),
            parent=entry["sha"],
            numeric_pass=err["max"] <= 0.08 and err["p95"] <= 0.028,
            published=False,
        ),
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
