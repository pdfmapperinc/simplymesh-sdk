#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace assetopt {

using Vec3 = std::array<float, 3>;
using Matrix = std::array<float, 16>;
using Index = std::uint32_t;

struct InputError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Corner {
    Index vertex;  // Geometry vertex. Seams can share this index.
    Index wedge;   // Per-corner render attributes. Seams use distinct wedges.
};

struct AttributeStream {
    std::string semantic;
    unsigned width;
    std::vector<std::array<float, 4>> values;
    double uv_error_scale{1.0};
};

struct Primitive {
    std::vector<Vec3> positions;
    std::vector<Corner> corners;
    std::vector<AttributeStream> attributes;
    std::size_t wedge_count{};
    int material{-1};

    const AttributeStream* attribute(const std::string& semantic) const;
};

struct Mesh {
    std::vector<Primitive> primitives;
};

struct Instance {
    std::size_t node;
    std::size_t mesh;
    Matrix local;
    Matrix world;
};

struct SceneAsset {
    // The initial adapter uses glTF coordinates: right-handed, Y up, meters.
    std::vector<Mesh> meshes;
    std::vector<Instance> instances;
    std::size_t material_count{};
    std::size_t texture_count{};
    std::size_t image_bytes{};
};

struct Bounds {
    std::array<double, 3> min{
        std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity(),
        std::numeric_limits<double>::infinity()};
    std::array<double, 3> max{
        -std::numeric_limits<double>::infinity(), -std::numeric_limits<double>::infinity(),
        -std::numeric_limits<double>::infinity()};

    void add(const std::array<double, 3>& point);
    double diagonal() const;
};

struct PrimitiveStats {
    Bounds bounds;
    std::size_t triangles{};
    std::size_t topology_vertices{};
    std::size_t render_vertices{};
    std::size_t components{};
    std::size_t boundary_edges{};
    std::size_t nonmanifold_edges{};
    std::size_t inconsistent_winding_edges{};
    std::size_t degenerate_triangles{};
    std::size_t degenerate_uv_triangles{};
};

struct SceneStats {
    Bounds world_bounds;
    PrimitiveStats geometry;
    std::size_t meshes{};
    std::size_t primitives{};
    std::size_t instances{};
    std::size_t materials{};
    std::size_t textures{};
    std::size_t image_bytes{};
};

struct Edge {
    Index first;
    Index second;
    bool operator==(const Edge&) const = default;
};

struct EdgeHash {
    std::size_t operator()(const Edge& edge) const;
};

struct EdgeUse {
    unsigned count{};
    int orientation{};
};

using Edges = std::unordered_map<Edge, EdgeUse, EdgeHash>;
Edges edge_incidence(const Primitive& primitive);
double triangle_double_area(const Primitive& primitive, std::size_t corner_offset);
PrimitiveStats measure(const Primitive& primitive);
SceneStats measure(const SceneAsset& scene);
bool equivalent_geometry(const SceneAsset& left, const SceneAsset& right);

}
