#pragma once

#include "assetopt/scene.hpp"

#include <filesystem>
#include <nlohmann/json.hpp>

namespace assetopt {

struct GlbAsset {
    SceneAsset scene;
    nlohmann::json document;
    std::vector<std::vector<std::byte>> images;
};

GlbAsset read_glb(const std::filesystem::path& path);
void write_glb(const GlbAsset& envelope, const SceneAsset& scene, const std::filesystem::path& path);
bool equivalent_payload(const GlbAsset& left, const GlbAsset& right);

}
