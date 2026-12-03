#include "lattice.hpp"
namespace material {
int lattice_index(int x, int n, int wrap) {
    if (wrap == 33071)
        return std::clamp(x, 0, n - 1);
    if (wrap == 10497)
        return (x % n + n) % n;
    need(wrap == 33648, "unknown_wrap");
    int t = (x % (2 * n) + 2 * n) % (2 * n);
    return t < n ? t : 2 * n - 1 - t;
}
LatticePlan place_lattice_islands(Primitive &p, const Paint &texture, int n, const std::vector<int> &charts,
                                  const std::function<void()> &checkpoint) {
    need(texture.set == 0 && !texture.nearest && texture.image.w == n && texture.image.h == n &&
             texture.factor == RGBA::Ones() && !p.attribute("COLOR_0"),
         "lattice_requires_linear_unit_basecolor");
    const auto *uv = p.attribute("TEXCOORD_0");
    LatticePlan result;
    result.islands.resize(*std::max_element(charts.begin(), charts.end()) + 1);
    std::vector<std::vector<int>> faces(result.islands.size());
    for (size_t f = 0; f < charts.size(); ++f)
        faces[charts[f]].push_back(int(f));
    std::vector<UV> points;
    for (auto c : p.corners) {
        auto a = uv->values.at(c.wedge);
        UV v = image_uv(texture, {a[0], a[1]}) * n;
        need(v.allFinite() && v.minCoeff() >= 0 && v.maxCoeff() <= n, "lattice_requires_single_page_uv");
        points.push_back(v);
    }
    // Every possibly weighted bilinear tap: triangle vs square around the pixel centre.
    // A small guard encloses the final float32 UV rounding in a 2048-page.
    constexpr double radius = 1.001;
    size_t total_runs = 0;
    for (size_t id = 0; id < faces.size(); ++id) {
        checkpoint();
        auto &island = result.islands[id];
        int x0 = n, y0 = n, x1 = -1, y1 = -1;
        for (int f : faces[id])
            for (int k = 0; k < 3; ++k) {
                const UV &u = points[3 * f + k];
                x0 = std::min(x0, int(std::ceil(u.x() - .5 - radius)));
                y0 = std::min(y0, int(std::ceil(u.y() - .5 - radius)));
                x1 = std::max(x1, int(std::floor(u.x() - .5 + radius)));
                y1 = std::max(y1, int(std::floor(u.y() - .5 + radius)));
            }
        island.min_x = x0;
        island.min_y = y0;
        island.width = x1 - x0 + 1;
        island.height = y1 - y0 + 1;
        need(island.width <= n && island.height <= n, "lattice_chart_larger_than_page");
        std::vector<unsigned char> mask(size_t(island.width) * island.height);
        int step = 0;
        for (int f : faces[id]) {
            if (++step % 32 == 0)
                checkpoint();
            auto t = &points[3 * f];
            UV lo = t[0].cwiseMin(t[1]).cwiseMin(t[2]), hi = t[0].cwiseMax(t[1]).cwiseMax(t[2]);
            Eigen::Matrix<double, 3, 2> axes;
            Eigen::Vector3d amin, amax;
            for (int k = 0; k < 3; ++k) {
                UV e = t[(k + 1) % 3] - t[k];
                UV axis(-e.y(), e.x());
                axes.row(k) = axis.transpose();
                const auto a = axis.dot(t[0]), b = axis.dot(t[1]), c = axis.dot(t[2]),
                           halo = radius * axis.cwiseAbs().sum();
                amin[k] = std::min({a, b, c}) - halo;
                amax[k] = std::max({a, b, c}) + halo;
            }
            for (int y = int(std::ceil(lo.y() - .5 - radius)); y <= int(std::floor(hi.y() - .5 + radius));
                 ++y)
                for (int x = int(std::ceil(lo.x() - .5 - radius)); x <= int(std::floor(hi.x() - .5 + radius));
                     ++x) {
                    Eigen::Vector3d value = axes * UV(x + .5, y + .5);
                    if ((value.array() >= amin.array()).all() && (value.array() <= amax.array()).all())
                        mask[(y - y0) * island.width + x - x0] = 1;
                }
        }
        for (int y = 0; y < island.height; ++y)
            for (int x = 0; x < island.width;) {
                if (!mask[y * island.width + x]) {
                    ++x;
                    continue;
                }
                int begin = x++;
                while (x < island.width && mask[y * island.width + x])
                    ++x;
                need(++total_runs <= 1000000, "lattice_span_budget");
                island.runs.push_back({y + y0, begin + x0, x - 1 + x0});
            }
    }
    // Keep the original placement where possible, search bounded translations for clashes,
    // and collect smaller islands into free regions.
    std::vector<int> order(faces.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&](int a, int b) {
        const auto &i = result.islands[a], &j = result.islands[b];
        return i.width * i.height > j.width * j.height;
    });
    std::vector<unsigned char> occupied(n * n);
    bool moved = false;
    for (int id : order) {
        checkpoint();
        auto &island = result.islands[id];
        bool placed = false;
        auto try_at = [&](int x, int y) {
            if (placed || x < 0 || y < 0 || x + island.width > n || y + island.height > n)
                return;
            int dx = x - island.min_x, dy = y - island.min_y;
            for (auto r : island.runs) {
                auto first = occupied.begin() + (r.y + dy) * n + r.x0 + dx;
                if (std::find(first, first + r.x1 - r.x0 + 1, 1) != first + r.x1 - r.x0 + 1)
                    return;
            }
            placed = true;
            island.dx = dx;
            island.dy = dy;
            moved |= dx != 0 || dy != 0;
            for (auto r : island.runs)
                std::fill_n(occupied.begin() + (r.y + dy) * n + r.x0 + dx, r.x1 - r.x0 + 1, 1);
        };
        auto near_source = [&] {
            try_at(std::clamp(island.min_x, 0, n - island.width),
                   std::clamp(island.min_y, 0, n - island.height));
            for (int distance = 1; !placed && distance <= 8; ++distance)
                for (int a = -distance; a <= distance && !placed; ++a)
                    for (auto [dx, dy] :
                         {std::pair{a, distance}, {a, -distance}, {distance, a}, {-distance, a}})
                        try_at(island.min_x + dx, island.min_y + dy);
        };
        // Large islands anchor the old allocation. Collect smaller ones into free regions
        // in row order, moving whole footprints including their filtering halos.
        if (std::max(island.width, island.height) > n / 4)
            near_source();
        for (int y = 0; !placed && y + island.height <= n; y += std::max(1, n / 128)) {
            checkpoint();
            for (int x = 0; !placed && x + island.width <= n; x += std::max(1, n / 128))
                try_at(x, y);
        }
        if (!placed)
            near_source();
        need(placed, "lattice_no_collision_free_placement");
    }
    need(moved && faces.size() > 1, "lattice_no_distinct_chart_placement");
    auto attrs = p.attributes;
    for (auto &a : attrs)
        a.values.clear();
    std::map<std::pair<Index, int>, Index> wedges;
    for (size_t i = 0; i < p.corners.size(); ++i) {
        int chart = charts[i / 3];
        auto &island = result.islands[chart];
        UV q = ((points[i] + UV(island.dx, island.dy)) / n).cast<float>().cast<double>();
        result.target_uv.push_back(q);
        auto old = p.corners[i].wedge;
        auto [w, fresh] = wedges.emplace(std::pair{old, chart}, Index(wedges.size()));
        if (fresh)
            for (size_t j = 0; j < attrs.size(); ++j) {
                auto value = p.attributes[j].values[old];
                if (attrs[j].semantic == "TEXCOORD_0") {
                    value[0] = q.x();
                    value[1] = q.y();
                }
                attrs[j].values.push_back(value);
            }
        p.corners[i].wedge = w->second;
    }
    p.wedge_count = wedges.size();
    p.attributes = std::move(attrs);
    return result;
}
} // namespace material
