#include "assetopt/scene.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>
#include <utility>

namespace assetopt {
namespace {

std::array<double, 3> delta(const Vec3& a, const Vec3& b) {
    return {double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]};
}

bool finite(const Vec3& a) {
    return std::ranges::all_of(a, [](float x) { return std::isfinite(x); });
}

class Components {
public:
    explicit Components(std::size_t size) : parent_(size) {
        std::iota(parent_.begin(), parent_.end(), Index{0});
    }
    Index root(Index i) {
        while (parent_[i] != i) {
            parent_[i] = parent_[parent_[i]];
            i = parent_[i];
        }
        return i;
    }
    void join(Index a, Index b) {
        a = root(a);
        b = root(b);
        if (a != b) parent_[std::max(a, b)] = std::min(a, b);
    }
private:
    std::vector<Index> parent_;
};

void add_stats(PrimitiveStats& total, const PrimitiveStats& part) {
    total.triangles += part.triangles;
    total.topology_vertices += part.topology_vertices;
    total.render_vertices += part.render_vertices;
    total.components += part.components;
    total.boundary_edges += part.boundary_edges;
    total.nonmanifold_edges += part.nonmanifold_edges;
    total.inconsistent_winding_edges += part.inconsistent_winding_edges;
    total.degenerate_triangles += part.degenerate_triangles;
    total.degenerate_uv_triangles += part.degenerate_uv_triangles;
}

bool equivalent(const Primitive& a, const Primitive& b) {
    if (a.material != b.material || a.attributes.size() != b.attributes.size() ||
        a.corners.size() != b.corners.size()) return false;
    for (std::size_t i = 0; i < a.attributes.size(); ++i) {
        if (a.attributes[i].semantic != b.attributes[i].semantic ||
            a.attributes[i].width != b.attributes[i].width ||
            a.attributes[i].uv_error_scale != b.attributes[i].uv_error_scale) return false;
    }
    const auto absent = std::numeric_limits<Index>::max();
    std::vector<Index> forward(a.positions.size(), absent), reverse(b.positions.size(), absent);
    for (std::size_t i = 0; i < a.corners.size(); ++i) {
        const auto ca = a.corners[i];
        const auto cb = b.corners[i];
        if (a.positions[ca.vertex] != b.positions[cb.vertex] ||
            (forward[ca.vertex] != absent && forward[ca.vertex] != cb.vertex) ||
            (reverse[cb.vertex] != absent && reverse[cb.vertex] != ca.vertex)) return false;
        forward[ca.vertex] = cb.vertex;
        reverse[cb.vertex] = ca.vertex;
        for (std::size_t j = 0; j < a.attributes.size(); ++j) {
            if (a.attributes[j].values[ca.wedge] != b.attributes[j].values[cb.wedge]) return false;
        }
    }
    return true;
}

}

const AttributeStream* Primitive::attribute(const std::string& semantic) const {
    const auto it = std::ranges::find(attributes, semantic, &AttributeStream::semantic);
    return it == attributes.end() ? nullptr : &*it;
}

void Bounds::add(const std::array<double, 3>& point) {
    for (std::size_t i = 0; i < 3; ++i) {
        min[i] = std::min(min[i], point[i]);
        max[i] = std::max(max[i], point[i]);
    }
}

double Bounds::diagonal() const {
    return std::hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]);
}

std::size_t EdgeHash::operator()(const Edge& edge) const {
    const auto packed = (std::uint64_t{edge.first} << 32) | edge.second;
    return std::hash<std::uint64_t>{}(packed);
}

Edges edge_incidence(const Primitive& primitive) {
    Edges edges;
    edges.reserve(primitive.corners.size() / 2);
    for (std::size_t i = 0; i < primitive.corners.size(); i += 3) {
        for (std::size_t j = 0; j < 3; ++j) {
            const Index from = primitive.corners[i + j].vertex;
            const Index to = primitive.corners[i + (j + 1) % 3].vertex;
            auto& use = edges[{std::min(from, to), std::max(from, to)}];
            ++use.count;
            use.orientation += from < to ? 1 : -1;
        }
    }
    return edges;
}

double triangle_double_area(const Primitive& primitive, std::size_t corner_offset) {
    const auto& a = primitive.positions[primitive.corners[corner_offset].vertex];
    const auto& b = primitive.positions[primitive.corners[corner_offset + 1].vertex];
    const auto& c = primitive.positions[primitive.corners[corner_offset + 2].vertex];
    const auto u = delta(b, a);
    const auto v = delta(c, a);
    return std::hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                      u[0] * v[1] - u[1] * v[0]);
}

PrimitiveStats measure(const Primitive& primitive) {
    if (primitive.positions.empty() || primitive.corners.empty() || primitive.corners.size() % 3 ||
        !primitive.wedge_count || primitive.positions.size() > std::numeric_limits<Index>::max() ||
        primitive.wedge_count > std::numeric_limits<Index>::max()) {
        throw InputError("invalid or empty triangle primitive");
    }
    std::vector<bool> used_vertices(primitive.positions.size());
    std::vector<bool> used_wedges(primitive.wedge_count);
    std::vector<Index> wedge_vertex(primitive.wedge_count, std::numeric_limits<Index>::max());
    PrimitiveStats stats;
    stats.triangles = primitive.corners.size() / 3;
    for (const auto& position : primitive.positions) {
        if (!finite(position)) throw InputError("non-finite position");
    }
    for (const auto& stream : primitive.attributes) {
        if (stream.width < 2 || stream.width > 4 || stream.values.size() != primitive.wedge_count) {
            throw InputError("invalid attribute layout");
        }
        for (const auto& value : stream.values) {
            if (!std::all_of(value.begin(), value.end(), [](float x) { return std::isfinite(x); })) {
                throw InputError("non-finite vertex attribute");
            }
            if (stream.semantic == "NORMAL" || stream.semantic == "TANGENT") {
                const double length = std::hypot(double(value[0]), double(value[1]), double(value[2]));
                if (std::abs(length - 1.0) > 0.02 ||
                    (stream.semantic == "TANGENT" && std::abs(value[3]) != 1.0f)) {
                    throw InputError("invalid normal or tangent");
                }
            }
        }
    }
    for (const auto corner : primitive.corners) {
        if (corner.vertex >= primitive.positions.size() || corner.wedge >= primitive.wedge_count) {
            throw InputError("corner index out of range");
        }
        if (used_wedges[corner.wedge] && wedge_vertex[corner.wedge] != corner.vertex) {
            throw InputError("render wedge references multiple geometry vertices");
        }
        wedge_vertex[corner.wedge] = corner.vertex;
        if (!used_vertices[corner.vertex]) {
            used_vertices[corner.vertex] = true;
            const auto& p = primitive.positions[corner.vertex];
            stats.bounds.add({p[0], p[1], p[2]});
            ++stats.topology_vertices;
        }
        if (!used_wedges[corner.wedge]) {
            used_wedges[corner.wedge] = true;
            ++stats.render_vertices;
        }
    }
    const double diagonal = stats.bounds.diagonal();
    const double area_floor = diagonal * diagonal * 1e-14;
    for (std::size_t i = 0; i < primitive.corners.size(); i += 3) {
        const auto a = primitive.corners[i];
        const auto b = primitive.corners[i + 1];
        const auto c = primitive.corners[i + 2];
        stats.degenerate_triangles += triangle_double_area(primitive, i) <= area_floor;
        for (const auto& stream : primitive.attributes) {
            if (stream.semantic.starts_with("TEXCOORD_")) {
                const auto& ua = stream.values[a.wedge];
                const auto& ub = stream.values[b.wedge];
                const auto& uc = stream.values[c.wedge];
                const double signed_area = (double(ub[0]) - ua[0]) * (double(uc[1]) - ua[1]) -
                    (double(ub[1]) - ua[1]) * (double(uc[0]) - ua[0]);
                stats.degenerate_uv_triangles += std::abs(signed_area) <= 1e-12;
            }
        }
    }
    Components components(primitive.positions.size());
    for (const auto& [edge, use] : edge_incidence(primitive)) {
        components.join(edge.first, edge.second);
        stats.boundary_edges += use.count == 1;
        stats.nonmanifold_edges += use.count > 2;
        stats.inconsistent_winding_edges += use.count == 2 && use.orientation != 0;
    }
    for (std::size_t i = 0; i < used_vertices.size(); ++i) {
        stats.components += used_vertices[i] && components.root(static_cast<Index>(i)) == i;
    }
    return stats;
}

SceneStats measure(const SceneAsset& scene) {
    SceneStats result;
    result.meshes = scene.meshes.size();
    result.instances = scene.instances.size();
    result.materials = scene.material_count;
    result.textures = scene.texture_count;
    result.image_bytes = scene.image_bytes;
    if (scene.meshes.empty() || scene.instances.empty()) throw InputError("no mesh instances");
    for (const auto& mesh : scene.meshes) {
        if (mesh.primitives.empty()) throw InputError("empty mesh");
        for (const auto& primitive : mesh.primitives) {
            if (primitive.material < -1 || (primitive.material >= 0 &&
                static_cast<std::size_t>(primitive.material) >= scene.material_count)) {
                throw InputError("invalid material index");
            }
            ++result.primitives;
            add_stats(result.geometry, measure(primitive));
        }
    }
    for (const auto& instance : scene.instances) {
        if (instance.mesh >= scene.meshes.size() ||
            !std::ranges::all_of(instance.world, [](float x) { return std::isfinite(x); })) {
            throw InputError("invalid instance transform or mesh index");
        }
        for (const auto& primitive : scene.meshes[instance.mesh].primitives) {
            std::vector<bool> visited(primitive.positions.size());
            for (const auto corner : primitive.corners) {
                if (visited[corner.vertex]) continue;
                visited[corner.vertex] = true;
                const auto& v = primitive.positions[corner.vertex];
                const auto& m = instance.world;
                std::array<double, 3> p{};
                for (std::size_t j = 0; j < 3; ++j) {
                    p[j] = double(m[j]) * v[0] + double(m[j + 4]) * v[1] +
                        double(m[j + 8]) * v[2] + m[j + 12];
                }
                result.world_bounds.add(p);
            }
        }
    }
    return result;
}

bool equivalent_geometry(const SceneAsset& left, const SceneAsset& right) {
    if (left.meshes.size() != right.meshes.size() || left.instances.size() != right.instances.size()) {
        return false;
    }
    for (std::size_t i = 0; i < left.instances.size(); ++i) {
        const auto& a = left.instances[i];
        const auto& b = right.instances[i];
        if (a.node != b.node || a.mesh != b.mesh || a.local != b.local || a.world != b.world) return false;
    }
    for (std::size_t i = 0; i < left.meshes.size(); ++i) {
        const auto& a = left.meshes[i].primitives;
        const auto& b = right.meshes[i].primitives;
        if (a.size() != b.size() || !std::ranges::equal(a, b, equivalent)) return false;
    }
    return true;
}

}
