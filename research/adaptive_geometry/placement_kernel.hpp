#pragma once
#include "assetopt/scene.hpp"
#include <nlohmann/json.hpp>
namespace assetopt {
struct MeshAnalysis;
void check_placement_topology(const MeshAnalysis &analysis);
// The caller checks the material, scene profile and global contacts before and
// after placement.
Primitive place_component(const Primitive &input, const std::string &method,
                          double ratio, nlohmann::json &metrics);
} // namespace assetopt
