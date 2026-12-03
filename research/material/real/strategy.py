"""Diagnostic material decisions. The production Blender worker never imports this module."""

import math
from dataclasses import dataclass
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Option:
    strategy: str
    target_sha: str
    all_channels: bool
    geometry_ok: bool
    mapping_ok: bool
    material_ok: bool
    visual_ok: bool
    # file bytes, active image bytes, uncompressed RGBA8 estimate and render vertices
    cost: tuple

    def eligible(self):
        return all((self.all_channels, self.geometry_ok, self.mapping_ok, self.material_ok, self.visual_ok))


def choose(reference, options, reparameterize=False):
    """Compare only validated candidates on the same target; a cost regression needs a real UV requirement."""
    good = [o for o in options if o.target_sha == reference.target_sha and o.eligible()]
    if reference.eligible() and not reparameterize:
        benefits = [
            o
            for o in good
            if all(a <= b for a, b in zip(o.cost, reference.cost)) and o.cost != reference.cost
        ]
        if not benefits:
            return reference.strategy
        return min(benefits, key=lambda o: o.cost).strategy
    if good:
        return min(good, key=lambda o: o.cost).strategy
    return "RETAIN_ORIGINAL" if reference.eligible() else "REJECT"


def resolution_plan(raw):
    """Single Base Color pilot. Estimate texel footprint before wrapping; retain bounded two-step trials."""
    from inventory import material_slots

    _, attrs, mid = raw.primitive(0, 0)
    slot = material_slots(raw.d)[mid]["bindings"]["baseColorTexture"]
    img = raw.image(slot["image"])[0]
    preview = np.asarray(Image.fromarray(img).resize((128, 128), Image.Resampling.BOX), dtype=float)[:, :, :3]
    contrast = float(np.max(np.ptp(preview, axis=(0, 1))))
    uv = attrs["TEXCOORD_" + str(slot["texcoord"])] * slot["transform"].get("scale", [1, 1])
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    area = float(abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2)
    # Packing, distortion and discontinuities are measured again at each proposed size.
    footprint = math.sqrt(area * img.shape[0] * img.shape[1])
    if contrast <= 1 and float(np.ptp(img[:, :, :3], axis=(0, 1)).max()) <= 1:
        tiers = [64]
    elif footprint <= 128:
        tiers = [64, 128]
    elif footprint <= 256:
        tiers = [128, 256]
    else:
        tiers = [256, 512]
    return dict(
        tiers=tiers,
        source_texel_area=area * img.shape[0] * img.shape[1],
        equivalent_square_before_padding=footprint,
        preview_range_rgb8=contrast,
        linear_dimensions=list(img.shape[1::-1]),
    )
