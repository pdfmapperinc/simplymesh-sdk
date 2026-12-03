#pragma once
#include "material.hpp"
#include <optional>

namespace material {
// One instance per primitive, using exactly the surface hits and padding owners of its Base Color atlas.
class LinearMaps {
    std::optional<Paint> mr_, ao_;
    std::vector<Image> images_;
    size_t ao_image_ = 0;

  public:
    LinearMaps(const GlbAsset &source, int material, int size, bool enabled);
    void sample_at(size_t pixel, const GlbAsset &source, const Face &face, const V &weights);
    void copy_pixel(size_t dest, size_t source);
    void clear_pixel(size_t dest);
    void append(GlbAsset &asset, int material, int sampler) const;
};
} // namespace material
