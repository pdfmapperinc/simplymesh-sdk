#pragma once

#include "assetopt/scene.hpp"

#include <functional>
#include <map>
#include <nlohmann/json.hpp>

namespace assetopt {

// Face numbers are scoped to a mesh instance and a primitive.
using FaceAddress = std::array<std::size_t, 4>; // node, mesh, primitive, face
using FacePair = std::array<FaceAddress, 2>;
using FaceOrigins = std::vector<std::vector<std::vector<Index>>>;
inline constexpr Index no_origin = std::numeric_limits<Index>::max();

struct IntersectionLimits {
    std::size_t faces = 300000;
    std::size_t pairs = 8000000;
    std::size_t findings = 65536;
    std::size_t details = 48;
    double seconds = 30;
};

// Conservative occupancy of all exceptional reference-pair AABBs. An empty
// cell range proves spatial novelty. Occupied cells cannot prove inheritance.
struct FindingCoverage {
    Bounds bounds;
    std::array<std::uint32_t, 32 * 32> rows{};
    bool occupied(const Bounds &box) const;
    void insert(const Bounds &box);
};

struct IntersectionAnalysis {
    FindingCoverage coverage;
    nlohmann::json report;
    std::map<FacePair, std::string> findings; // bounded, includes semantic policy
    bool complete{};
    bool passed{};
};

// Mapping by unchanged source topology or, across independent files, unique geometry.
FaceOrigins intersection_origins(const SceneAsset &source, const SceneAsset &candidate, bool same_vertices);

IntersectionAnalysis intersections(const SceneAsset &scene, const SceneAsset *reference = nullptr,
                                   const IntersectionAnalysis *baseline = nullptr,
                                   const FaceOrigins *origins = nullptr,
                                   const std::function<void()> &checkpoint = {}, IntersectionLimits limits = {});
} // namespace assetopt
