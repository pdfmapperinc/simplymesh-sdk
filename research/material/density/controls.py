"""Independent analytic fixtures for the density branch, its borders, isolation and resource guards."""

import sys, subprocess, time
from pathlib import Path
import numpy as np
from trial import cast
from analyze import effective
from oracle import Raw, read, save, digest
from check import DT
from fixtures import fixture, decode_glb, view, png_bytes, accessor, save as write
from pbr.qa import evaluate as linear_qa


def authored(path, kind):
    fixture(path, "islands", False)
    d, b = decode_glb(path)
    b = bytearray(b)
    p = d["meshes"][0]["primitives"][0]
    d["meshes"][0]["primitives"] = [p]
    points = [[-1, 0, 0], [-0.1, 0, 0], [-0.1, 1, 0], [0.1, 0, 0], [1, 0, 0], [1, 1, 0]]
    coords = np.array([[3, 3], [30, 3], [30, 47], [33, 7], [58, 7], [58, 53]], float) / 64
    if kind == "tiny":
        coords[3:] = np.array([[51.10, 32.12], [51.30, 32.12], [51.30, 32.34]]) / 64
    if kind == "uneven":
        coords[3:] = np.array([[38, 8], [41, 8], [41, 12]]) / 64
    if kind in ("near-edge", "scale16"):
        coords[1] = [0.491, 0.08]
        coords[2] = [0.491, 0.84]
        coords[3:] = [[0.506, 0.08], [0.75, 0.08], [0.506, 0.84]]
    p["attributes"] = {
        "POSITION": accessor(d, b, points, position=True),
        "TEXCOORD_0": accessor(d, b, coords / (16 if kind == "scale16" else 1)),
    }
    p["indices"] = accessor(d, b, range(6), indices=True)
    d["samplers"][0] = dict(minFilter=9729, magFilter=9729, wrapS=33071, wrapT=33071)
    if kind == "scale16":
        d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["extensions"] = {
            "KHR_texture_transform": {"scale": [16, 16]}
        }
        d["extensionsUsed"] = ["KHR_texture_transform"]
    y, x = np.indices((64, 64))
    pic = np.stack(
        (np.where(x < 32, 246, 7), np.where(y < 32, 22, 230), 2 * x + y, np.full_like(x, 255)), axis=2
    ).astype(np.uint8)
    d["images"][0]["bufferView"] = view(d, b, png_bytes(pic))
    write(path, d, b)
    return pic


def sheet(path, kind):
    authored(path, "base")
    d, b = decode_glb(path)
    b = bytearray(b)
    p = d["meshes"][0]["primitives"][0]

    def quad(x0, x1, z):
        return [[x0, 0, z], [x1, 0, z], [x1, 1, z], [x0, 1, z]]

    coords = quad(0, 0.8 if kind == "short" else 1, 0)
    uv = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    ix = [0, 1, 2, 0, 2, 3]
    if kind == "sheet":
        coords += quad(0.55, 0.9, 0.002)
        uv += uv[:]
        ix += [4, 5, 6, 4, 6, 7]
    p["attributes"] = {"POSITION": accessor(d, b, coords, position=True), "TEXCOORD_0": accessor(d, b, uv)}
    p["indices"] = accessor(d, b, ix, indices=True)
    write(path, d, b)


def run(work, native, real):
    w = work / "density-controls"
    w.mkdir()
    rows = {}
    for kind in ("tiny", "uneven", "near-edge", "scale16"):
        src = w / (kind + ".glb")
        pic = authored(src, kind)
        d = w / kind
        cast(src, src, d, 64, 64, strategy="lattice")
        pr = read(d / "stage/cast.json")["primitives"][0]
        g = np.fromfile(d / "stage/p0.map", DT).reshape(64, 64)
        obj = Raw(next((d / "stage").glob("*.glb")))
        _, uv, im = effective(obj)
        out = obj.image(im)[0]
        charts = np.array(read(d / "stage/p0.charts.json"))
        offset = np.array(pr["island_shifts"])
        sa = Raw(src)
        np.testing.assert_allclose(
            uv * 64 - effective(sa)[1] * 64, np.broadcast_to(offset[charts, None, :], uv.shape), atol=1e-5
        )
        for i, dxdy in enumerate(offset):
            yy, xx = np.where((g["chart"] == i) & np.isin(g["state"], [1, 5]))
            sx, sy = (np.column_stack((xx, yy)) - dxdy).T
            np.testing.assert_array_equal(out[yy, xx], pic[np.clip(sy, 0, 63), np.clip(sx, 0, 63)])
        weights = np.array([[0.001, 0.499, 0.5], [0.499, 0.5, 0.001], [0.331, 0.333, 0.336]])
        faces = np.repeat([0, 1], 3)
        ww = np.tile(weights, (2, 1))
        err = abs(sa.color(0, 0, faces, ww) - obj.color(0, 0, faces, ww)).max()
        assert err < 1e-5
        if kind == "tiny":
            assert pr["subpixel_faces"] >= 1 and pr["subpixel_source_probes"][0]["known"] and not pr["ok"]
        if kind == "uneven":
            assert abs(np.linalg.det(uv[0, 1:] - uv[0, 0])) > 30 * abs(np.linalg.det(uv[1, 1:] - uv[1, 0]))
        rows[kind] = dict(
            accepted_mapping=pr["ok"],
            subpixel=pr["subpixel_faces"],
            centroid_checks=pr["subpixel_source_probes"],
            max_edge_error=float(err),
            source=digest(src),
        )
        if kind == "near-edge":
            from analyze import analyze
            from verify_lattice import certify

            analyze(src, src, d, d / "qa.json")
            cert = certify(src, d / "stage/candidate.glb", d)
            # Mutate the on-disk state consulted by the verifier, retaining the texture bytes.
            filename = d / "stage/p0.map"
            bad = np.memmap(filename, DT, mode="r+", shape=(64, 64))
            pos = np.argwhere(bad["state"] == 5)
            ys, xs = pos.T
            saved = bad["chart"][ys, xs].copy()
            bad["chart"][ys, xs] = 1 - saved
            bad.flush()
            try:
                certify(src, d / "stage/candidate.glb", d)
            except AssertionError:
                pass
            else:
                raise ValueError("foreign padding passed")
            finally:
                bad["chart"][ys, xs] = saved
                bad.flush()
            rows["foreign_padding_control"] = dict(
                modified=len(pos), verified_taps=cert["required_taps"], rejected=True
            )
    dst = w / "target.glb"
    sheet(dst, "target")
    for kind, state in (("short", 4), ("sheet", 3)):
        src = w / (kind + ".glb")
        sheet(src, kind)
        d = w / kind
        cast(src, dst, d, 64, 64, padding=6)
        grid = np.fromfile(d / "stage/p0.map", DT).reshape(64, 64)
        st = grid["state"]
        from scipy.ndimage import binary_dilation

        touching = (st == state) & binary_dilation(st == 2)
        count = int(touching.sum())
        assert count > 0
        obj = Raw(d / "stage/diagnostic-only.glb")
        pic = obj.image(effective(obj)[2])[0]
        assert np.all(pic[touching] == 0)
        rows[kind] = dict(
            valid_neighbors=count, empty_inside=int((st == state).sum()), state=state, published=False
        )
    src = work / "pbr-validation/packed.glb"
    plan = read(work / "pbr-validation/packed/plan.json")
    plan.update(density_study=True, padding_radius=6)
    q = w / "orm.json"
    save(q, plan)
    subprocess.run([native, "cast", src, src, q, w / "orm"], check=True)
    qa = linear_qa(src, src, w / "orm")
    assert qa["passed"]
    rows["linear_padding"] = qa
    plan.update(size=2048)
    save(q, plan)
    p = subprocess.run([native, "cast", src, src, q, w / "orm-limit"], capture_output=True, text=True)
    assert p.returncode == 2 and "linear_atlas_limit" in p.stderr

    def blocked(tag, **params):
        cfg = dict(
            size=2048,
            strategy="new",
            source_sha=digest(real),
            target_sha=digest(real),
            density_study=True,
            project=False,
            cancel_file=str(w / "stop"),
        )
        cfg.update(params)
        save(q, cfg)
        p = subprocess.Popen([native, "cast", real, real, q, w / tag], stderr=subprocess.PIPE, text=True)
        if tag == "cancel":
            timeout = time.monotonic() + 10
            while not (w / tag / "keys.json").exists():
                if p.poll() is not None or time.monotonic() > timeout:
                    raise RuntimeError("no live job")
                time.sleep(0.002)
            (w / "stop").touch()
        msg = p.communicate(timeout=15)[1].strip()
        assert (
            p.returncode == 2
            and not (w / tag / "candidate.glb").exists()
            and not (w / tag / "cast.json").exists()
        )
        return msg

    rows["memory"] = blocked("memory", memory_mib=256)
    assert "atlas_memory_preflight" in rows["memory"]
    rows["cancel"] = blocked("cancel")
    assert "cancelled" in rows["cancel"] or "xatlas_pages" in rows["cancel"]
    from study import publish

    src = w / "scale16.glb"
    f = w / "scale16/stage/candidate.glb"
    proof = [digest(src), digest(src), digest(f)]
    wrong = w / "changed.glb"
    wrong.write_bytes(f.read_bytes() + b"changed")
    try:
        publish(src, src, wrong, dict(passed=True, hashes=proof), w / "bad-published.glb", w / "no-cancel")
    except ValueError as exc:
        assert str(exc) == "identity_changed"
    else:
        raise ValueError("tamper published")
    rows["tamper"] = "identity_changed"
    rows["orm_limit"] = "linear_atlas_limit"
    # The actual streaming verifier uses 16-row blocks and a one-row halo. Independently
    # compute the four-neighbour interior on the whole raster and on strips crossing y=16/32/48.
    g = np.fromfile(w / "scale16/stage/p0.map", DT).reshape(64, 64)

    def interior(grid):
        c = grid["chart"]
        valid = np.isin(grid["state"], [1, 2])
        res = valid.copy()
        for axis, delta in ((0, 1), (0, -1), (1, 1), (1, -1)):
            res &= np.roll(valid, delta, axis) & (c == np.roll(c, delta, axis))
        res[[0, -1], :] = False
        res[:, [0, -1]] = False
        return res

    full = interior(g)
    parts = []
    for y in range(0, 64, 16):
        lo = max(0, y - 1)
        parts.append(interior(g[lo : y + 17])[y - lo : y - lo + 16])
    assert np.array_equal(np.vstack(parts), full) and full[16].any()
    rows["tile_halo"] = int(full.sum())
    save(w / "checks.json", rows)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
