#pragma once

#include "assetopt/scene.hpp"

namespace assetopt {

struct HalfEdge {
    Index face;
    Index corner;
    Index from;
    Index to;
};

using Adjacency = std::unordered_map<Edge, std::vector<HalfEdge>, EdgeHash>;

struct BoundaryRegion {
    std::vector<Index> vertices;
    std::size_t edge_count{};
    double perimeter{};
    bool loop{};
    bool branched{};
};

struct MeshAnalysis {
    PrimitiveStats geometry;
    Adjacency edges;
    std::vector<Index> corner_fan;
    std::vector<Index> wedge_representative;
    std::vector<Index> face_component;
    std::vector<Index> equivalent_faces;
    std::vector<Index> zero_area_faces;
    std::vector<Index> bow_ties;
    std::vector<BoundaryRegion> boundaries;
    std::vector<bool> protected_vertices;
    std::size_t edge_components{};
    std::size_t suspicious_islands{};
    std::size_t coincident_faces{};
    std::size_t equivalent_render_wedges{};
    std::size_t seam_edges{};
    std::size_t uv_seam_edges{};
    std::size_t normal_seam_edges{};
    std::size_t close_vertex_pairs{};
    bool spatial_budget_hit{};
    std::size_t sliver_faces{};
    std::size_t short_edges{};
    double spatial_tolerance{};
    double minimum_shape{1.0};
};

MeshAnalysis analyze(const Primitive& primitive);
void infer_exact_seams(Primitive& primitive);

}
