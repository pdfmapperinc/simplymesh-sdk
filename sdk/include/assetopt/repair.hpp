#pragma once

#include "assetopt/topology.hpp"

#include <span>

namespace assetopt {

struct RepairAction {
    std::string operation;
    std::vector<Index> source_faces;
    std::size_t count{};
    bool applied{};
    std::string reason;
};

struct MeshRepair {
    Primitive reference;
    std::vector<Index> face_sources;
    std::vector<Index> corner_sources;
    std::vector<RepairAction> actions;
};

// Confirmed by provenance outside the mesh, in input topology vertex IDs.
// Without this evidence, an open loop remains a protected boundary.
struct VerifiedTriangleGap {
    std::array<Index, 3> vertices;
};

inline constexpr Index generated_face = std::numeric_limits<Index>::max();

MeshRepair repair_conservatively(const Primitive& source, const MeshAnalysis& diagnosed,
                                std::span<const VerifiedTriangleGap> verified_gaps = {});

}
