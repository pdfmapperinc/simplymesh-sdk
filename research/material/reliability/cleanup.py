"""Conservative graph compaction for a single-buffer static GLB. All materials are roots."""

import copy, hashlib, json, sys, time, subprocess, shutil
from pathlib import Path
from ab import decode_glb, Raw, digest, save
from fixtures import encode_glb
from check import evaluate
from study import CLI, geometry, cycles, publish


def require(ok, why):
    if not ok:
        raise ValueError(why)


def material_bindings(mat):
    p = mat.get("pbrMetallicRoughness", {})
    return [
        parent[k]
        for parent, keys in (
            (p, ("baseColorTexture", "metallicRoughnessTexture")),
            (mat, ("normalTexture", "occlusionTexture", "emissiveTexture")),
        )
        for k in keys
        if k in parent
    ]


def compact(source, dest):
    d, b = decode_glb(source)
    require(
        len(d["buffers"]) == 1 and "uri" not in d["buffers"][0] and not set(d) & {"animations", "skins"},
        "static embedded buffers only",
    )
    allowed = {"EXT_texture_webp", "KHR_texture_transform", "KHR_mesh_quantization"}
    require(
        set(d.get("extensionsUsed", [])) <= allowed and set(d.get("extensionsRequired", [])) <= allowed,
        "unknown declared extension",
    )
    require(
        set(d)
        <= set(
            "asset scene scenes nodes meshes accessors bufferViews buffers materials textures images samplers extensionsUsed extensionsRequired".split()
        ),
        "unsupported document member",
    )
    textures = d.get("textures", [])
    materials = d.get("materials", [])

    bindings = [v for m in materials for v in material_bindings(m)]
    seen = {}

    def walk(o):
        if isinstance(o, list):
            for v in o:
                walk(v)
        if isinstance(o, dict):
            require("extras" not in o, "opaque extras")
            for k in o.get("extensions", {}):
                require(k in seen.get(id(o), set()), "unknown resource consumer")
                fields = (
                    {"source"} if k == "EXT_texture_webp" else {"offset", "rotation", "scale", "texCoord"}
                )
                require(set(o["extensions"][k]) <= fields, "unknown extension field")
            for v in o.values():
                walk(v)

    for v in textures:
        seen[id(v)] = {"EXT_texture_webp"}
    for v in bindings:
        seen[id(v)] = {"KHR_texture_transform"}
    walk(d)

    def ref(obj, key, table):
        i = obj[key]
        require(type(i) is int and 0 <= i < len(d.get(table, [])), "invalid " + table + " index")
        return i

    def indexmap(ids):
        return {old: new for new, old in enumerate(sorted(set(ids)))}

    tex = indexmap(ref(v, "index", "textures") for v in bindings)

    def sources(t):
        out = [(t, "source")] if "source" in t else []
        if "EXT_texture_webp" in t.get("extensions", {}):
            out.append((t["extensions"]["EXT_texture_webp"], "source"))
        require(out, "missing image source")
        return out

    for t in textures:
        for o, k in sources(t):
            ref(o, k, "images")
        if "sampler" in t:
            ref(t, "sampler", "samplers")
    ims = indexmap(ref(o, k, "images") for i in tex for o, k in sources(textures[i]))
    sam = indexmap(ref(textures[i], "sampler", "samplers") for i in tex if "sampler" in textures[i])
    accessors = d.get("accessors", [])
    for a in accessors:
        require("sparse" not in a and "bufferView" in a, "non-dense accessor")
    for im in d.get("images", []):
        require("uri" not in im and "bufferView" in im, "external image")
    used_views = [ref(a, "bufferView", "bufferViews") for a in accessors] + [
        ref(d["images"][i], "bufferView", "bufferViews") for i in ims
    ]
    vs = indexmap(used_views)
    payload = bytearray()
    proof = dict(
        textures=tex,
        images=ims,
        samplers=sam,
        bufferViews=vs,
        material_binding_targets=[v["index"] for v in bindings],
        image_digests={},
    )
    for i in ims:
        v = d["bufferViews"][d["images"][i]["bufferView"]]
        off = v.get("byteOffset", 0)
        proof["image_digests"][ims[i]] = hashlib.sha256(b[off : off + v["byteLength"]]).hexdigest()
    for v in bindings:
        v["index"] = tex[v["index"]]
    for i in tex:
        t = textures[i]
        for o, k in sources(t):
            o[k] = ims[o[k]]
        if "sampler" in t:
            t["sampler"] = sam[t["sampler"]]
    for a in accessors:
        a["bufferView"] = vs[a["bufferView"]]
    for i in ims:
        d["images"][i]["bufferView"] = vs[d["images"][i]["bufferView"]]
    for i in vs:
        v = d["bufferViews"][i]
        start = v.get("byteOffset", 0)
        n = v["byteLength"]
        require(
            v["buffer"] == 0 and 0 <= start <= start + n <= d["buffers"][0]["byteLength"] <= len(b),
            "invalid buffer span",
        )
        payload.extend(bytes(-len(payload) % 4))
        v["byteOffset"] = len(payload)
        payload += b[start : start + n]
    for key, m in (("textures", tex), ("images", ims), ("samplers", sam), ("bufferViews", vs)):
        if m:
            d[key] = [d[key][i] for i in m]
        else:
            d.pop(key, None)
    actual_usage = {e for t in d.get("textures", []) for e in t.get("extensions", {})} | {
        e for v in bindings for e in v.get("extensions", {})
    }
    # Quantization declares interpretation of existing geometry accessors, without an extensions object.
    actual_usage |= {"KHR_mesh_quantization"} & set(d.get("extensionsUsed", []))
    for k in ("extensionsUsed", "extensionsRequired"):
        active = [v for v in d.get(k, []) if v in actual_usage]
        if active:
            d[k] = active
        else:
            d.pop(k, None)
    d["buffers"][0]["byteLength"] = len(payload)
    with dest.open("xb") as f:
        f.write(encode_glb(d, payload))
    obj = Raw(dest)
    for i, h in proof["image_digests"].items():
        require(hashlib.sha256(obj.image(i)[1]).hexdigest() == h, "decoded image mismatch")
    return proof


def cost(path):
    obj = Raw(path)
    d = obj.d
    live = set()
    for m in d["materials"]:
        for binding in material_bindings(m):
            texture = d["textures"][binding["index"]]
            if "source" in texture:
                live.add(texture["source"])
            if "EXT_texture_webp" in texture.get("extensions", {}):
                live.add(texture["extensions"]["EXT_texture_webp"]["source"])
    return dict(
        file=path.stat().st_size,
        sha=digest(path),
        materials=len(d["materials"]),
        textures=len(d["textures"]),
        active_image_bytes=sum(len(obj.image(i)[1]) for i in live),
        inactive_image_bytes=sum(len(obj.image(i)[1]) for i in range(len(d["images"])) if i not in live),
        rgba8_estimate=sum(obj.image(i)[0].size for i in live),
        render_vertices=sum(
            d["accessors"][p["attributes"]["POSITION"]]["count"]
            for m in d["meshes"]
            for p in m["primitives"]
        ),
    )


def validator(path):
    cli = Path(__file__).with_name("validate.cjs")
    result = json.loads(subprocess.check_output(["node", cli, path]))
    require(result["errors"] == 0, "Khronos GLB validation errors")
    return result


def run(work):
    src = work / "regress/webp/webp.glb"
    target = work / "regress/webp/result/LOD0.glb"
    job = work / "variants/projected512"
    d = work / "cleanup"
    d.mkdir()
    stage = d / "stage"
    stage.mkdir()
    candidate = stage / "candidate.glb"
    require(
        digest(job / "verified.glb") == json.loads((job / "result.json").read_text())["verified_sha"],
        "unverified parent",
    )
    tick = time.perf_counter()
    graph = compact(job / "verified.glb", candidate)
    compact_ms = (time.perf_counter() - tick) * 1000
    for p in (job / "stage").iterdir():
        if p.name not in ("candidate.glb", "cast.json") and not p.name.endswith("-surface.png"):
            shutil.copyfile(p, stage / p.name)
    native = json.loads((job / "stage/cast.json").read_text())
    native["candidate_sha"] = digest(candidate)
    save(stage / "cast.json", native)
    mat = evaluate(src, target, stage)
    assert mat["passed"]
    quality = geometry([CLI, "quality", target, candidate])
    inter = geometry([CLI, "intersections", target, candidate])
    assert (
        quality["same_pivots"]
        and quality["world_bounds_delta_over_diagonal"] == 0
        and inter["candidate"]["status"] == "passed"
        and inter["sha256"] == digest(candidate)
    )
    assert all(set(p["quality"]["violations"]) <= {"uv_p95_budget_exceeded"} for p in quality["primitives"])
    verifications = {
        k: validator(f) for k, f in [("A", target), ("B", job / "verified.glb"), ("C", candidate)]
    }
    vis, ms = cycles(src, target, candidate, d)
    assert all(row["passed"] for suite in vis.values() for row in suite.values())
    hashes = [digest(src), digest(target), digest(candidate)]
    publish(src, target, candidate, dict(passed=True, hashes=hashes), d / "verified.glb", d / "cancel")
    row = dict(
        graph=graph,
        material=mat,
        quality=quality,
        intersection=inter["candidate"]["status"],
        visual=vis,
        visual_ms=ms,
        cleanup_ms=compact_ms,
        validator=verifications,
        cost={
            k: cost(f) for k, f in (("A", target), ("B", job / "verified.glb"), ("C", d / "verified.glb"))
        },
    )
    # Preserve an image referenced only by a second material/normalTexture, and a WebP-only extension.
    doc, blob = decode_glb(job / "verified.glb")
    extra = copy.deepcopy(doc)
    extra["materials"].append({"normalTexture": {"index": 0}})
    control = d / "multibinding.glb"
    control.write_bytes(encode_glb(extra, blob))
    preserved = compact(control, d / "multibinding-compact.glb")
    assert len(preserved["textures"]) == len(preserved["images"]) == 2
    extra["textures"][0]["extensions"]["VENDOR_unknown"] = {"bufferView": 0}
    control = d / "unknown.glb"
    control.write_bytes(encode_glb(extra, blob))
    try:
        compact(control, d / "invalid.glb")
    except ValueError as e:
        row["unknown_veto"] = str(e)
    else:
        raise AssertionError("unknown extension admitted")
    assert not (d / "invalid.glb").exists()
    row["secondary_binding"] = preserved
    save(d / "result.json", row)
    print(row["cost"])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
