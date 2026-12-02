#include "assetopt/protection.hpp"
#include <algorithm>
#include <chrono>
#include <numeric>

namespace assetopt {
namespace {
// Diagnostic subset of thin surfaces: exactly matching triangular projections
// on a coordinate plane and opposite winding, with ordered nearby layers.
// Ambiguous stacks are skipped. Proximity is never used for inheritance.
nlohmann::json thin_pairs(const Primitive &p, const std::vector<Index> &sources, double clearance) {
    using Projection = std::array<std::array<float, 2>, 3>;
    struct Layer {
        Index face;
        std::array<float, 3> height;
        bool positive;
    };
    struct Stack {
        std::array<Layer, 2> layers{};
        unsigned count{};
    };
    auto pairs = nlohmann::json::array();
    for (int axis = 0; axis < 3; ++axis) {
        std::map<Projection, Stack> stacks;
        for (Index f = 0; f < sources.size(); ++f) {
            std::array<Vec3, 3> projected;
            for (int k = 0; k < 3; ++k) {
                const auto &v = p.positions[p.corners[3 * f + k].vertex];
                projected[k] = {v[(axis + 1) % 3], v[(axis + 2) % 3], v[axis]};
            }
            const auto &a = projected[0];
            const auto &b = projected[1];
            const auto &c = projected[2];
            const double signed_area =
                (double(b[0]) - a[0]) * (double(c[1]) - a[1]) - (double(b[1]) - a[1]) * (double(c[0]) - a[0]);
            if (signed_area == 0)
                continue;
            std::ranges::sort(projected);
            Projection key;
            Layer layer{f, {}, signed_area > 0};
            for (int k = 0; k < 3; ++k) {
                key[k] = {projected[k][0], projected[k][1]};
                layer.height[k] = projected[k][2];
            }
            auto &stack = stacks[key];
            if (stack.count < 2)
                stack.layers[stack.count] = layer;
            ++stack.count;
        }
        for (const auto &item : stacks) {
            auto &stack = item.second;
            const auto &[a, b] = stack.layers;
            if (stack.count != 2 || a.positive == b.positive)
                continue;
            std::array<double, 3> gap;
            for (int k = 0; k < 3; ++k)
                gap[k] = double(b.height[k]) - a.height[k];
            if (std::ranges::min(gap) <= 0 && std::ranges::max(gap) >= 0)
                continue;
            const auto separation = std::max(std::abs(std::ranges::min(gap)), std::abs(std::ranges::max(gap)));
            if (separation <= clearance)
                pairs.push_back({a.face, b.face, sources[a.face], sources[b.face], axis, separation});
        }
    }
    return pairs;
}
} // namespace

DefectProtection protect_defects(const Primitive &p, const MeshAnalysis &topology,
                                 const IntersectionAnalysis &inventory, std::size_t mesh, std::size_t prim,
                                 const std::vector<Index> &sources, bool halo) {
    using Json = nlohmann::json;
    const auto start = std::chrono::steady_clock::now();
    if (!inventory.complete)
        throw InputError("incomplete protection inventory");
    const auto count = p.corners.size() / 3;
    if (sources.size() != count)
        throw InputError("protection provenance size mismatch");
    enum Reason : unsigned { forbidden = 1, uncertain = 2, ambiguous = 4, ring = 8 };
    std::vector<unsigned> reason(count);
    for (const auto &[pair, policy] : inventory.findings) {
        for (const auto &id : pair) {
            if (id[1] != mesh || id[2] != prim)
                continue;
            reason.at(id[3]) |= policy.starts_with("forbidden/")          ? forbidden
                                : policy.starts_with("semantic_unknown/") ? uncertain
                                                                          : ambiguous;
        }
    }
    DefectProtection out;
    out.locked.resize(p.positions.size());
    auto mark_vertices = [&] {
        for (std::size_t f = 0; f < count; ++f)
            if (reason[f])
                for (std::size_t k = 0; k < 3; ++k)
                    out.locked[p.corners[3 * f + k].vertex] = 1;
    };
    mark_vertices();
    out.provenance_vertices = out.locked;
    if (halo) {
        for (std::size_t f = 0; f < count; ++f)
            for (int k = 0; !reason[f] && k < 3; ++k)
                if (out.locked[p.corners[3 * f + k].vertex])
                    reason[f] = ring;
        mark_vertices();
    }
    auto topo_locks = Json::array();
    std::vector<unsigned> features(p.positions.size());
    for (const auto &[edge, uses] : topology.edges) {
        unsigned mask = 0;
        if (uses.size() == 1)
            mask |= 1;
        if (uses.size() > 2)
            mask |= 2;
        if (uses.size() == 2) {
            const auto &a = uses[0];
            const auto &b = uses[1];
            if (a.from == b.from)
                mask |= 16;
            const auto corner = [&](const HalfEdge &h, Index v) {
                return p.corners[h.face * 3 + (h.from == v ? h.corner : (h.corner + 1) % 3)].wedge;
            };
            for (const auto &attr : p.attributes)
                if (attr.values[corner(a, edge.first)] != attr.values[corner(b, edge.first)] ||
                    attr.values[corner(a, edge.second)] != attr.values[corner(b, edge.second)])
                    mask |= attr.semantic.starts_with("TEXCOORD") ? 4 : 8;
        }
        features[edge.first] |= mask;
        features[edge.second] |= mask;
    }
    for (auto v : topology.bow_ties)
        features[v] |= 32;
    for (std::size_t v = 0; v < features.size(); ++v) {
        if (topology.protected_vertices[v] && !features[v])
            features[v] |= 64;
        if (features[v]) {
            out.locked[v] = 1;
            topo_locks.push_back({v, features[v]});
        }
    }
    auto faces = Json::array();
    std::vector<Index> parent(count);
    std::iota(parent.begin(), parent.end(), Index{});
    auto root = [&](Index f) {
        while (parent[f] != f) {
            parent[f] = parent[parent[f]];
            f = parent[f];
        }
        return f;
    };
    std::size_t free_edges = 0;
    for (const auto &[edge, uses] : topology.edges) {
        if (uses.size() == 2 && (!out.locked[edge.first] || !out.locked[edge.second]))
            ++free_edges;
        Index seed = no_origin;
        for (const auto &u : uses)
            if (reason[u.face]) {
                if (seed == no_origin)
                    seed = u.face;
                else
                    parent[root(u.face)] = root(seed);
            }
    }
    std::map<Index, std::size_t> sizes;
    double area = 0, protected_area = 0;
    std::size_t fixed_faces = 0;
    for (Index f = 0; f < count; ++f) {
        const auto a = triangle_double_area(p, 3 * f);
        area += a;
        if (reason[f]) {
            faces.push_back({f, sources[f] == no_origin ? Json(nullptr) : Json(sources[f]), reason[f]});
            ++sizes[root(f)];
            protected_area += a;
        }
        bool fixed = true;
        for (int k = 0; k < 3; ++k)
            fixed &= bool(out.locked[p.corners[3 * f + k].vertex]);
        fixed_faces += fixed;
    }
    std::vector<std::size_t> regions;
    for (const auto &[id, n] : sizes)
        regions.push_back(n);
    out.report = {
        {"mesh", mesh},
        {"primitive", prim},
        {"material", p.material},
        {"halo", halo},
        {"protected_faces", faces.size()},
        {"protected_vertices", std::ranges::count(out.locked, 1)},
        {"protected_area_fraction", area ? protected_area / area : 0},
        {"region_face_counts", regions},
        {"fully_locked_faces", fixed_faces},
        {"upper_bound_removed_faces", count - fixed_faces},
        {"eligible_edges_before_link_and_cost", free_edges},
        {"repaired_original_face_reason", std::move(faces)},
        {"vertex_feature_mask", std::move(topo_locks)},
        {"finding_bits", {{"forbidden", 1}, {"semantic_unknown", 2}, {"ambiguous", 4}, {"halo", 8}}},
        {"feature_bits",
         {{"primitive_boundary", 1},
          {"nonmanifold", 2},
          {"uv_seam", 4},
          {"other_seam", 8},
          {"winding", 16},
          {"fan", 32},
          {"other_topology", 64}}},
        {"material_boundary_policy", "primitive isolation and locked boundaries"},
        {"thin_surface_policy", "opposing unique matching projected triangles; checked locally for new contacts"},
        {"thin_axis_clearance_limit", 0.001 * topology.geometry.bounds.diagonal()},
        {"thin_pairs_repaired_original_axis_gap",
         thin_pairs(p, sources, 0.001 * topology.geometry.bounds.diagonal())},
        {"build_ms", std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count()}};
    return out;
}
} // namespace assetopt
