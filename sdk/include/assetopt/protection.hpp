#pragma once
#include "assetopt/intersections.hpp"
#include "assetopt/topology.hpp"

namespace assetopt {
struct DefectProtection {
    std::vector<unsigned char> locked;
    std::vector<unsigned char> provenance_vertices;
    nlohmann::json report;
};
// Face addresses refer to the repaired primitive. Vertex IDs survive all endpoint moves.
DefectProtection protect_defects(const Primitive& p, const MeshAnalysis& topology,
    const IntersectionAnalysis& inventory, std::size_t mesh, std::size_t primitive,
    const std::vector<Index>& source_faces, bool halo);
}
