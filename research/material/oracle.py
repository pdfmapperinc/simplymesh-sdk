"""Independent decoded-glTF oracle. No SDK or xatlas calls."""

from functools import lru_cache
from pathlib import Path
import hashlib
import io
import json
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
from fixtures import decode_glb


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def save(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1, allow_nan=False) + "\n")


def linear(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def encode(x):
    return np.uint8(
        np.rint(
            255
            * np.clip(
                np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 0) ** (1 / 2.4) - 0.055), 0, 1
            )
        )
    )


def cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


class Raw:
    def __init__(self, path):
        self.d, self.b = decode_glb(path)
        self.sha = digest(path)
        self.world = {}

        def visit(i, base):
            node = self.d["nodes"][i]
            local = np.eye(4)
            if "matrix" in node:
                local = np.array(node["matrix"]).reshape(4, 4).T
            else:
                local[:3, 3] = node.get("translation", [0, 0, 0])
                local[:3, :3] = Rotation.from_quat(
                    node.get("rotation", [0, 0, 0, 1])
                ).as_matrix() @ np.diag(node.get("scale", [1, 1, 1]))
            self.world[i] = base @ local
            for child in node.get("children", []):
                visit(child, self.world[i])

        for i in self.d["scenes"][self.d.get("scene", 0)]["nodes"]:
            visit(i, np.eye(4))

    @lru_cache(None)
    def acc(self, i):
        a = self.d["accessors"][i]
        v = self.d["bufferViews"][a["bufferView"]]
        dt = np.dtype(
            {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        )
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        arr = np.ndarray(
            (a["count"], width),
            dt,
            self.b,
            v.get("byteOffset", 0) + a.get("byteOffset", 0),
            (v.get("byteStride", width * dt.itemsize), dt.itemsize),
        )
        return np.maximum(-1, arr / np.iinfo(dt).max) if a.get("normalized") else arr

    @lru_cache(None)
    def primitive(self, mesh, prim):
        p = self.d["meshes"][mesh]["primitives"][prim]
        attrs = {k: self.acc(i).astype(float) for k, i in p["attributes"].items()}
        ix = (self.acc(p["indices"]) if "indices" in p else np.arange(len(attrs["POSITION"]))).reshape(
            -1, 3
        )
        return ix, {k: v[ix] for k, v in attrs.items()}, p["material"]

    @lru_cache(None)
    def image(self, i):
        v = self.d["bufferViews"][self.d["images"][i]["bufferView"]]
        start = v.get("byteOffset", 0)
        data = self.b[start : start + v["byteLength"]]
        return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA")), data

    def faces(self, keys):
        pos = []
        normals = []
        meta = []
        for k in keys:
            ix, attrs, mat = self.primitive(k["mesh"], k["primitive"])
            tri = k["triangle"]
            assert k["snapshot"] == self.sha and list(ix[tri]) == k["ordered_wedges"]
            transform = self.world[k["node"]]
            p = attrs["POSITION"][tri] @ transform[:3, :3].T + transform[:3, 3]
            normal = np.cross(p[1] - p[0], p[2] - p[0]) * np.sign(np.linalg.det(transform[:3, :3]))
            pos.append(p)
            normals.append(normal / np.linalg.norm(normal))
            meta.append([k["node"], k["mesh"], k["primitive"], mat, tri])
        return np.array(pos), np.array(normals), np.array(meta)

    def color(self, m, p, tri, w):
        _, a, mat = self.primitive(m, p)
        material = self.d["materials"][mat]
        pbr = material.get("pbrMetallicRoughness", {})
        bind = pbr.get("baseColorTexture")
        color = np.ones((len(w), 4))
        if "COLOR_0" in a:
            tint = np.einsum("ij,ijk->ik", w, a["COLOR_0"][tri])
            color[:, : tint.shape[1]] *= tint
        color *= pbr.get("baseColorFactor", [1] * 4)
        if not bind:
            return color
        tex = self.d["textures"][bind["index"]]
        tf = bind.get("extensions", {}).get("KHR_texture_transform", {})
        uv = np.einsum(
            "ij,ijk->ik", w, a["TEXCOORD_" + str(tf.get("texCoord", bind.get("texCoord", 0)))][tri]
        )
        t = tf.get("rotation", 0)
        scaled = uv * tf.get("scale", [1, 1])
        # Express rotation in Cartesian Y-up coordinates, then convert back to image T-down.
        cartesian = (scaled[:, 0] - 1j * scaled[:, 1]) * np.exp(1j * t)
        uv = np.column_stack((cartesian.real, -cartesian.imag)) + tf.get("offset", [0, 0])
        img = self.image(
            tex.get("extensions", {}).get("EXT_texture_webp", {}).get("source", tex.get("source"))
        )[0]
        sampler = self.d["samplers"][tex["sampler"]] if "sampler" in tex else {}
        xy = uv * np.array([img.shape[1], img.shape[0]])

        def pixel(q):
            xy = q.copy()
            for axis, (dim, mode) in enumerate(
                zip(img.shape[1::-1], (sampler.get("wrapS", 10497), sampler.get("wrapT", 10497)))
            ):
                u = xy[:, axis]
                if mode == 10497:
                    xy[:, axis] = u % dim
                elif mode == 33071:
                    xy[:, axis] = np.clip(u, 0, dim - 1)
                elif mode == 33648:
                    phase = u % (2 * dim)
                    xy[:, axis] = np.minimum(phase, 2 * dim - 1 - phase)
                else:
                    raise ValueError("unsupported glTF wrap mode")
            c = img[xy[:, 1], xy[:, 0]].astype(float) / 255
            c[:, :3] = linear(c[:, :3])
            return c

        if sampler.get("magFilter", 9729) == 9728:
            return pixel(np.floor(xy).astype(int)) * color
        xy -= 0.5
        base = np.floor(xy).astype(int)
        frac = xy - base
        c = np.zeros_like(color)
        for i, j in [(0, 0), (0, 1), (1, 0), (1, 1)]:
            weight = (frac[:, 0] if i else 1 - frac[:, 0]) * (frac[:, 1] if j else 1 - frac[:, 1])
            c += weight[:, None] * pixel(base + [i, j])
        return c * color


def overlap_pairs(uv):
    """Positive-area intersection by strict separating axes, independent of sample grid."""
    low = uv.min(1)
    high = uv.max(1)
    pairs = []
    order = np.argsort(low[:, 0])
    for k, i in enumerate(order):
        cand = order[k + 1 : np.searchsorted(low[order, 0], high[i, 0] - 1e-12)]
        cand = cand[(high[cand, 1] > low[i, 1] + 1e-12) & (low[cand, 1] < high[i, 1] - 1e-12)]
        if len(cand):
            pairs.extend((int(i), int(j)) for j in cand)
    count = 0
    for chunk in range(0, len(pairs), 8192):
        a, b = uv[np.array(pairs[chunk : chunk + 8192]).T]
        dirs = np.concatenate((np.roll(a, 1, axis=1) - a, np.roll(b, 1, axis=1) - b), axis=1)
        axes = np.stack((-dirs[:, :, 1], dirs[:, :, 0]), axis=2)
        u = np.einsum("nac,nbc->nab", axes, a)
        v = np.einsum("nac,nbc->nab", axes, b)
        count += int(
            np.all(np.minimum(u.max(2), v.max(2)) - np.maximum(u.min(2), v.min(2)) > 1e-12, axis=1).sum()
        )
    return count
