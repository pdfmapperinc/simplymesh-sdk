#pragma once
#include "material.hpp"
#include <functional>

namespace material {
// Pixel coordinates here refer to the source image before an integer chart translation.
struct ImageRun {
    int y, x0, x1;
};
struct IslandFootprint {
    int min_x = 0, min_y = 0, width = 0, height = 0, dx = 0, dy = 0;
    std::vector<ImageRun> runs;
};
struct LatticePlan {
    std::vector<IslandFootprint> islands;
    std::vector<UV> target_uv;
};
LatticePlan place_lattice_islands(Primitive &primitive, const Paint &texture, int n,
                                  const std::vector<int> &charts, const std::function<void()> &checkpoint);
int lattice_index(int x, int n, int wrap);
} // namespace material
