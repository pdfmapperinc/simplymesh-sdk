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

enum class TopologyView { canonical, raw_indices };
GlbAsset read_glb(const std::filesystem::path& path, TopologyView view = TopologyView::canonical);
enum class PositionEncoding { float32, preserve_exact_u16 };
void write_glb(const GlbAsset& envelope, const SceneAsset& scene, const std::filesystem::path& path,
               PositionEncoding encoding = PositionEncoding::float32);
bool equivalent_payload(const GlbAsset& left, const GlbAsset& right);

}
